"""Dormant, connection-only stock-request bridge provisioning library.

No executable/CLI entry point or production paths. A future independently
approved, protected release must provide exact release/health/restart guards and
secure canonical Paths. Default inspection never creates keys, locks or files.
This module has no grant, user, purchase, stock or finance API/DB client.

The existing canonical secure environment/locking primitives are reused.
All external status is boolean/error-class only; no secret value, file content,
exception text, or private backup contents is logged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import tempfile
from pathlib import Path

from provision_scoped_integrations import (
    Blocked,
    Paths,
    ensure_private_dir,
    fsync_dir,
    lock_all,
    parse_env,
    read_env,
    secure_dir,
    snapshot_same,
    valid_key,
)

APPS = ("operations", "inventory")
KEY_NAMES = (
    "INVENTORY_STOCK_REQUEST_ROSTER_KEY",
    "OPERATIONS_STOCK_REQUEST_COMMAND_KEY",
)
URLS = {
    "operations": ("INVENTORY_STOCK_REQUEST_URL", "http://127.0.0.1:8300"),
    "inventory": ("OPERATIONS_STOCK_REQUEST_URL", "http://127.0.0.1:8200"),
}
TARGETS = frozenset(KEY_NAMES) | frozenset(name for name, _ in URLS.values())
MARKER = b"\n# Stock request bridge (connection only; no values logged)\n"


def _equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _read(paths: Paths):
    if set(paths.envs) != set(APPS) or len(paths.locks) < 1:
        raise Blocked()
    if paths.envs["operations"] == paths.envs["inventory"]:
        raise Blocked()
    snapshots = {app: read_env(paths.envs[app], paths.owner_uid) for app in APPS}
    values = {app: parse_env(snap[0]) for app, snap in snapshots.items()}
    # Distinct paths must also be distinct real files.
    stats = [snap[1] for snap in snapshots.values()]
    if (stats[0].st_dev, stats[0].st_ino) == (stats[1].st_dev, stats[1].st_ino):
        raise Blocked()
    return snapshots, values


def _state(values):
    expected = {app: set(KEY_NAMES) | {URLS[app][0]} for app in APPS}
    found = {app: set(values[app]) & TARGETS for app in APPS}
    if all(not found[app] for app in APPS):
        return False
    # Refuse partial, mismatched, empty, swapped, or wrong-origin configuration.
    # Do not complete or rotate a partly installed pair automatically.
    if any(found[app] != expected[app] for app in APPS):
        raise Blocked()
    keys = []
    for name in KEY_NAMES:
        a, b = (values[app][name] for app in APPS)
        if not valid_key(a) or not valid_key(b) or not _equal(a, b):
            raise Blocked()
        keys.append(a)
        if any(
            _equal(a, v)
            for app in APPS
            for k, v in values[app].items()
            if k != name and len(v) >= 32
        ):
            raise Blocked()
    if _equal(*keys):
        raise Blocked()
    for app in APPS:
        name, url = URLS[app]
        if values[app][name] != url:
            raise Blocked()
    return True


def _new_contents(snapshots, values, key_factory):
    # Generate only during approved apply. No existing credentials are reused.
    keys = [key_factory(48), key_factory(48)]
    if not all(isinstance(k, str) and valid_key(k) for k in keys):
        raise Blocked()
    if _equal(*keys) or any(
        _equal(k, v)
        for k in keys
        for app in APPS
        for v in values[app].values()
        if len(v) >= 32
    ):
        raise Blocked()
    result = {}
    for app in APPS:
        old = snapshots[app][0]
        url_name, url = URLS[app]
        additions = dict(zip(KEY_NAMES, keys, strict=True)) | {url_name: url}
        new = old + (b"" if not old or old.endswith(b"\n") else b"\n")
        new += MARKER + b"".join(
            f"{name}={value}\n".encode() for name, value in additions.items()
        )
        parsed = parse_env(new)
        if any(parsed.get(k) != v for k, v in values[app].items()):
            raise Blocked()
        if set(parsed) - set(values[app]) != set(additions):
            raise Blocked()
        result[app] = new
    if not _state({a: parse_env(raw) for a, raw in result.items()}):
        raise Blocked()
    return result


def _replace(path, snapshot, new, uid):
    # Same-directory atomic rename; preserve exact uid/gid/mode and fsync.
    if not snapshot_same(path, snapshot, uid):
        raise Blocked()
    _, oldst = snapshot
    fd, tmp = tempfile.mkstemp(prefix=".stock-request-bridge-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            if os.geteuid() == 0:
                os.fchown(handle.fileno(), oldst.st_uid, oldst.st_gid)
            os.fchmod(handle.fileno(), stat.S_IMODE(oldst.st_mode))
            actual = os.fstat(handle.fileno())
            if (actual.st_uid, actual.st_gid, stat.S_IMODE(actual.st_mode)) != (
                oldst.st_uid,
                oldst.st_gid,
                stat.S_IMODE(oldst.st_mode),
            ):
                raise Blocked()
            handle.write(new)
            handle.flush()
            os.fsync(handle.fileno())
        if not snapshot_same(path, snapshot, uid):
            raise Blocked()
        os.replace(tmp, path)
        fsync_dir(path.parent)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def _private_file(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())


def _backup(paths, snapshots, new):
    """Durable private originals and hash-only journal, before either rename."""
    ensure_private_dir(paths.backup, paths.owner_uid)
    folder = Path(
        tempfile.mkdtemp(prefix="stock-request-connection-", dir=paths.backup)
    )
    secure_dir(folder, paths.owner_uid, private=True)
    manifest = {}
    for app in APPS:
        raw, st = snapshots[app]
        _private_file(folder / f"{app}.env", raw)
        manifest[app] = {
            "original_sha256": _hash(raw),
            "candidate_sha256": _hash(new[app]),
            "mode": stat.S_IMODE(st.st_mode),
            "uid": st.st_uid,
            "gid": st.st_gid,
        }
    _private_file(
        folder / "journal.json", json.dumps(manifest, sort_keys=True).encode()
    )
    fsync_dir(folder)
    fsync_dir(paths.backup)
    return folder


def _restore(paths, snapshots, candidate):
    """Only restore these exact two candidate files; never clobber other edits."""
    current = {app: read_env(paths.envs[app], paths.owner_uid) for app in APPS}
    # Preflight both before replacing either.
    for app in APPS:
        raw, st = current[app]
        previous, oldst = snapshots[app]
        if raw not in (previous, candidate[app]):
            raise Blocked()
        if (st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)) != (
            oldst.st_uid,
            oldst.st_gid,
            stat.S_IMODE(oldst.st_mode),
        ):
            raise Blocked()
    for app in APPS:
        if current[app][0] != snapshots[app][0]:
            _replace(paths.envs[app], current[app], snapshots[app][0], paths.owner_uid)
    if any(
        read_env(paths.envs[a], paths.owner_uid)[0] != snapshots[a][0] for a in APPS
    ):
        raise Blocked()


def validate_health_snapshot(snapshot, *, expected_ops_sha: str, stage: str) -> bool:
    """Pure, non-logging health policy for a future approved wrapper.

    The wrapper gathers fresh local/public read-only responses from the
    approved service origins with verified read-only bridge projection and
    zero-grant evidence. It must also attest other exact release bindings
    using exact_guard(). No HTTP requests or owner session access here.
    """
    if stage not in {"before", "existing", "after", "rollback"} or not isinstance(
        expected_ops_sha, str
    ):
        return False
    if not re.fullmatch(r"[0-9a-f]{40}", expected_ops_sha):
        return False
    try:
        live = snapshot["operations_live"]
        ready = snapshot["operations_ready"]
        checks = ready["checks"]
        grant_view = snapshot["bridge_readonly_status"]
        configured = stage in {"after", "existing"}
        return (
            live.get("status") == "ok"
            and live.get("release_sha") == expected_ops_sha
            and ready.get("release_sha") == expected_ops_sha
            and ready.get("ready") is True
            and all(
                checks[k]["ok"] is True
                for k in ("database", "migrations", "storage", "security")
            )
            and snapshot["inventory_ready"].get("status") == "ready"
            and snapshot["inventory_ready"].get("database") == "ok"
            and snapshot["accounting_health"].get("ok") is True
            and snapshot["pos_ready"].get("sales_ready") is True
            and snapshot["pos_integrations"].get("integrations_ready") is True
            and snapshot["publisher_active"] is False
            and grant_view.get("configured") is configured
            and grant_view.get("grants") == []
            and isinstance(grant_view.get("roster"), list)
            and isinstance(grant_view.get("locations"), list)
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def inspect_connection(paths: Paths, *, exact_guard):
    """Read-only validation; no lock creation, no generated keys, no writes."""
    status = dict(
        guard=False, configuration_valid=False, configured=False, changed=False
    )
    try:
        if exact_guard() is not True:
            return status
        status["guard"] = True
        _, values = _read(paths)
        status["configured"] = _state(values)
        status["configuration_valid"] = True
    except Exception:
        # An unexpected state is indistinguishable from a blocked state externally.
        pass
    return status


def apply_connection(
    paths: Paths,
    *,
    approved_connection_only: bool = False,
    exact_guard,
    health,
    restart_backends,
    key_factory=secrets.token_urlsafe,
):
    """Dormant library; callable only from a future separately approved wrapper.

    The wrapper must verify exact app releases, same-host loopback topology,
    all release gates, no existing bridge grants or active publisher, and
    independent user authorization. It must not require config absence inside
    exact_guard(), because the same guard runs after both files are prepared.
    The library enforces the original config state itself. It must hold the appropriate canonical
    release/service locks in Paths. The two callbacks may ONLY restart the two
    backend services and perform read-only health/access checks. The library
    cannot authenticate owner approval itself. No process is started by default.

    Health stages: before, existing, after, rollback. After validates the
    authenticated owner connection status + zero grants without a stock request.
    The callback must never print credentials. Restarts are invoked only when
    both env files are fully updated, or after exact restoration.
    """
    status = dict(
        approved=False,
        guard=False,
        configured=False,
        changed=False,
        healthy=False,
        rolled_back=False,
        rollback_required=False,
    )
    if approved_connection_only is not True:
        return status
    status["approved"] = True
    snapshots = None
    candidate = None
    backup_complete = False
    restart_attempted = False
    try:
        with lock_all(paths):
            if exact_guard() is not True:
                return status
            status["guard"] = True
            snapshots, values = _read(paths)
            if _state(values):
                status["configured"] = True
                status["healthy"] = health("existing") is True
                return status
            if health("before") is not True:
                return status
            candidate = _new_contents(snapshots, values, key_factory)
            # Creating keys is not a config write; original snapshots backed up
            # before any candidate can become visible to either service.
            _backup(paths, snapshots, candidate)
            backup_complete = True
            try:
                for app in APPS:
                    _replace(
                        paths.envs[app], snapshots[app], candidate[app], paths.owner_uid
                    )
                if any(
                    read_env(paths.envs[a], paths.owner_uid)[0] != candidate[a]
                    for a in APPS
                ):
                    raise Blocked()
                # Refuse even an exact update if the live release guard moved.
                if exact_guard() is not True:
                    raise Blocked()
                restart_attempted = True
                if restart_backends() is not True or health("after") is not True:
                    raise Blocked()
                status.update(configured=True, changed=True, healthy=True)
            except Exception:
                # Roll both files back under the same lock. If service restart
                # was attempted, restore the runtime as well, then test health.
                if backup_complete:
                    try:
                        _restore(paths, snapshots, candidate)
                        if restart_attempted and restart_backends() is not True:
                            raise Blocked()
                        if health("rollback") is not True:
                            raise Blocked()
                        status.update(rolled_back=True, healthy=True)
                    except Exception:
                        status["rollback_required"] = True
                return status
    except Exception:
        # No writes occur before both originals are safely journaled.
        if backup_complete:
            status["rollback_required"] = True
    return status


def recover_connection(
    paths: Paths,
    folder: Path,
    *,
    approved_recovery: bool = False,
    exact_guard,
    health,
    restart_backends,
):
    """Explicit recovery after a crash or approved connection rollback.

    Never called automatically to rotate live keys. Future wrapper must confirm
    grants revoked (or none), publisher inactive, and exact releases. Accept
    only our private journal directly inside the approved backup directory;
    refuse unrelated edits rather than restoring a broad old snapshot.
    """
    status = dict(
        approved=False,
        guard=False,
        restored=False,
        healthy=False,
        rollback_required=False,
    )
    if approved_recovery is not True:
        return status
    status["approved"] = True
    try:
        with lock_all(paths):
            if exact_guard() is not True:
                return status
            status["guard"] = True
            if folder.parent != paths.backup or not folder.name.startswith(
                "stock-request-connection-"
            ):
                raise Blocked()
            secure_dir(paths.backup, paths.owner_uid, private=True)
            secure_dir(folder, paths.owner_uid, private=True)
            journal_raw, _ = read_env(folder / "journal.json", paths.owner_uid)
            manifest = json.loads(journal_raw)
            if set(manifest) != set(APPS):
                raise Blocked()
            original: dict[str, bytes] = {}
            current = {app: read_env(paths.envs[app], paths.owner_uid) for app in APPS}
            for app in APPS:
                row = manifest[app]
                if set(row) != {
                    "original_sha256",
                    "candidate_sha256",
                    "mode",
                    "uid",
                    "gid",
                }:
                    raise Blocked()
                raw, _ = read_env(folder / f"{app}.env", paths.owner_uid)
                old_hash, new_hash = row["original_sha256"], row["candidate_sha256"]
                now, st = current[app]
                if _hash(raw) != old_hash or _hash(now) not in (old_hash, new_hash):
                    raise Blocked()
                if any(name in parse_env(raw) for name in TARGETS):
                    raise Blocked()
                if (st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)) != (
                    row["uid"],
                    row["gid"],
                    row["mode"],
                ):
                    raise Blocked()
                original[app] = raw
            # Both cases preflighted; restore only exact candidate bytes.
            for app in APPS:
                if current[app][0] != original[app]:
                    _replace(
                        paths.envs[app], current[app], original[app], paths.owner_uid
                    )
            if any(
                read_env(paths.envs[a], paths.owner_uid)[0] != original[a] for a in APPS
            ):
                raise Blocked()
            status["restored"] = True
            # A previous process may have died after service restart. Even if
            # bytes already match the originals, restore known runtime state.
            if restart_backends() is not True or health("rollback") is not True:
                raise Blocked()
            status["healthy"] = True
    except Exception:
        status["rollback_required"] = True
    return status
