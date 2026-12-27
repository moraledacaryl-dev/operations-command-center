"""Default-off immutable content reuse for newly generated scheduled upload archives.

The original snapshot pathname and checksum remain unchanged. Keep two distinct
local inodes per content digest; never modify an existing archive or old snapshot.
Call under the existing exclusive backup deployment lock. Local copies share a
failure domain; independently verified offsite recovery is still required.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import tempfile


class ContentStoreFailure(RuntimeError):
    pass


def _need(value: bool, label: str) -> None:
    if not value:
        raise ContentStoreFailure(label)


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _private_dir(path: Path, dev: int) -> None:
    info = path.lstat()
    _need(stat.S_ISDIR(info.st_mode) and not path.is_symlink()
          and path.resolve(strict=True) == path and info.st_dev == dev
          and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700,
          "Untrusted content store directory")


def _private_file(path: Path, dev: int) -> os.stat_result:
    info = path.lstat()
    _need(stat.S_ISREG(info.st_mode) and not path.is_symlink()
          and path.resolve(strict=True) == path and info.st_dev == dev
          and info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o600
          and info.st_size > 0, "Untrusted content archive")
    return info


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _validated_pair(group: Path, digest: str, size: int, dev: int) -> tuple[Path, Path]:
    _private_dir(group, dev)
    a, b = group / "a.tar.gz", group / "b.tar.gz"
    _need({p.name for p in group.iterdir()} == {a.name, b.name}, "Unexpected content group")
    ia, ib = _private_file(a, dev), _private_file(b, dev)
    _need(ia.st_ino != ib.st_ino and ia.st_size == ib.st_size == size,
          "Two independent local replicas required")
    _need(_digest(a) == _digest(b) == digest, "Replica digest mismatch")
    return a, b


def reuse_new_upload_archive(base: Path, archive: Path) -> bool:
    """Return True only after exact bytes and two independent replicas are verified.

    A rejected/failed optimization leaves the newly generated recovery archive
    independent and unchanged. No historical manifest or archive path is edited.
    """
    original = alias = None
    replaced = False
    failed_rollback = False
    seeded = False
    try:
        dev = base.stat().st_dev
        _private_dir(base, dev)
        _need(archive.parent.name == "backups" and archive.parent.parent.parent == base
              and archive.parent.parent.name.startswith(".incomplete-")
              and archive.name.startswith("uploads-") and archive.name.endswith(".tar.gz"),
              "Only a new scheduled uploads archive is eligible")
        _private_dir(archive.parent.parent, dev)
        _private_dir(archive.parent, dev)
        initial = _private_file(archive, dev)
        _need(initial.st_nlink == 1, "New archive is not independent")
        digest = _digest(archive)
        _need(bool(re.fullmatch(r"[a-f0-9]{64}", digest)), "Invalid digest")
        store = base / ".uploads-content"
        if not store.exists():
            store.mkdir(mode=0o700)
        _private_dir(store, dev)
        group = store / digest
        if not group.exists():
            _need(not group.is_symlink(), "Content group symlink")
            # Seed two complete copies atomically. The first is a link to the
            # new validated archive, the second is a distinct physical inode.
            with tempfile.TemporaryDirectory(prefix=".seed-", dir=store) as raw:
                staging = Path(raw)
                a, b = staging / "a.tar.gz", staging / "b.tar.gz"
                os.link(archive, a, follow_symlinks=False)
                fd = os.open(b, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "wb") as dest, archive.open("rb") as stream:
                    shutil.copyfileobj(stream, dest)
                    dest.flush()
                    os.fsync(dest.fileno())
                _validated_pair(staging, digest, initial.st_size, dev)
                _fsync_dir(staging)
                _need(not group.exists() and not group.is_symlink(), "Content group appeared")
                os.rename(staging, group)
                seeded = True
                _fsync_dir(store)
            _validated_pair(group, digest, initial.st_size, dev)
            return True
        a, b = _validated_pair(group, digest, initial.st_size, dev)
        # Keep the full original until the replacement has been read back and
        # verified. All names are within this unpublished snapshot directory.
        token = secrets.token_hex(8)
        original = archive.parent / (".dedup-original-" + token)
        alias = archive.parent / (".dedup-alias-" + token)
        os.link(archive, original, follow_symlinks=False)
        os.link(a, alias, follow_symlinks=False)
        _need(_digest(alias) == digest, "Candidate link digest changed")
        os.replace(alias, archive)
        replaced = True
        _need(_private_file(archive, dev).st_ino == a.stat().st_ino
              and _digest(archive) == digest, "Published alias mismatch")
        _validated_pair(group, digest, initial.st_size, dev)
        _fsync_dir(archive.parent)
        original.unlink()
        original = None
        return True
    except (OSError, ContentStoreFailure):
        # Restore the original inode before returning to the ordinary snapshot
        # verification path. A failed rollback must fail the backup closed.
        if replaced and original is not None:
            try:
                os.replace(original, archive)
                original = None
                _fsync_dir(archive.parent)
            except OSError:
                failed_rollback = True
                raise
        if seeded:
            # Newly published store failed verification. Never silently
            # continue with an uncertain shared inode or modify that group.
            raise
        return False
    finally:
        if alias is not None:
            alias.unlink(missing_ok=True)
        if original is not None and not failed_rollback:
            original.unlink(missing_ok=True)
