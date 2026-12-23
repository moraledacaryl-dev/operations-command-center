#!/usr/bin/env python3
"""Provision only scoped pair credentials and exact loopback origins.

Run from the exact authorized Operations source on the production host, as
root, following certified release authorization. Default check does not write
anything; apply only adds absent settings to canonical private env files.
No service, database, network intake, or release activation commands here.
Output is a set of booleans and never credential values or exception strings.
"""
from __future__ import annotations
import argparse
import contextlib
from dataclasses import dataclass
import fcntl
import hmac
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import tempfile

PAIRS = {
    "delivery_commands": ("OPERATIONS_DELIVERY_COMMAND_KEY", ("operations", "inventory")),
    "delivery_roster": ("INVENTORY_DELIVERY_ROSTER_KEY", ("operations", "inventory")),
    "room_usage": ("ROOM_USAGE_COMMAND_KEY", ("operations", "inventory")),
    "staff_purchase_review": ("INVENTORY_STAFF_PURCHASE_REVIEW_KEY", ("operations", "inventory")),
    "staff_purchase_accounting": ("ACCOUNTING_STAFF_PURCHASE_KEY", ("operations", "accounting")),
}
URLS = {
    ("operations", "INVENTORY_EXPECTED_DELIVERY_URL"): "http://127.0.0.1:8300",
    ("operations", "ROOM_USAGE_INVENTORY_URL"): "http://127.0.0.1:8300",
    ("inventory", "OPERATIONS_DELIVERY_URL"): "http://127.0.0.1:8200",
    ("operations", "ACCOUNTING_STAFF_PURCHASE_URL"): "http://127.0.0.1:8000",
}
SERVICES = ("operations", "inventory", "accounting")
TARGET_NAMES={name for name,_ in PAIRS.values()}|{name for _,name in URLS}
SHA=re.compile(r"[0-9a-f]{40}\Z")
ASSIGN=re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
SAFE_KEY=re.compile(r"[A-Za-z0-9._~+/=-]{32,128}\Z")

@dataclass(frozen=True)
class Paths:
    envs: dict[str,Path]
    sources: dict[str,Path]
    backup: Path
    locks: tuple[Path,...]
    owner_uid: int=0
    accounting_releases: Path|None=None

PRODUCTION=Paths(
    envs={"operations":Path("/etc/hiddenoasis/operations.env"),"inventory":Path("/etc/hiddenoasis/inventory-backend.env"),"accounting":Path("/etc/hiddenoasis/accounting-backend.env")},
    sources={"operations":Path("/root/repos/operations-command-center"),"inventory":Path("/opt/inventory-procurement-online"),"accounting":Path("/opt/accounting-program-online")},
    backup=Path("/var/backups/hiddenoasis/scoped-integrations"),
    accounting_releases=Path("/opt/accounting-releases"),
    locks=(Path("/run/operations-command-center.deploy.lock"),Path("/run/lock/hiddenoasis-inventory-deploy.lock"),Path("/run/hiddenoasis-accounting-release/deployment.lock"),Path("/run/lock/hiddenoasis-scoped-integrations.lock")),
)
CONTRACTS={
 "operations": {
  "deployment/systemd/operations-backend.service": ("EnvironmentFile=/etc/hiddenoasis/operations.env","--host 127.0.0.1 --port 8200"),
  "backend/app/routers/delivery_receiver_grants.py": ("INVENTORY_DELIVERY_ROSTER_KEY","INVENTORY_STAFF_PURCHASE_REVIEW_KEY","OPERATIONS_DELIVERY_COMMAND_KEY","INVENTORY_EXPECTED_DELIVERY_URL"),
  "backend/app/routers/room_usage.py": ("ROOM_USAGE_COMMAND_KEY","ROOM_USAGE_INVENTORY_URL"),
  "backend/scripts/publish_staff_purchase_reviews.py": ("ACCOUNTING_STAFF_PURCHASE_KEY","ACCOUNTING_STAFF_PURCHASE_URL","/api/integration-review/service-intake/staff-purchases","X-Staff-Purchase-Api-Key"),
 },
 "inventory": {
  "deploy/systemd/hiddenoasis-inventory-backend.service": ("EnvironmentFile=/etc/hiddenoasis/inventory-backend.env","--host 127.0.0.1 --port 8300"),
  "backend/app/api/routes/expected_delivery.py": ("OPERATIONS_DELIVERY_COMMAND_KEY","INVENTORY_DELIVERY_ROSTER_KEY","OPERATIONS_DELIVERY_URL"),
  "backend/app/api/routes/room_usage.py": ("ROOM_USAGE_COMMAND_KEY",),
  "backend/app/api/routes/purchase_review_controls.py": ("INVENTORY_STAFF_PURCHASE_REVIEW_KEY","OPERATIONS_DELIVERY_URL"),
 },
 "accounting": {
  "deploy/systemd/accounting-backend.service": ("EnvironmentFile=/etc/hiddenoasis/accounting-backend.env","--host 127.0.0.1 --port 8000"),
  "backend/app/core/settings.py": ("accounting_staff_purchase_key",),
  "backend/app/api/integration_review.py": ("accounting_staff_purchase_key","/service-intake/staff-purchases","X-Staff-Purchase-Api-Key"),
 },
}

class Blocked(Exception): pass

def git(repo,*args):
    result=subprocess.run(["git","-C",str(repo),*args],check=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20,env={**os.environ,"GIT_TERMINAL_PROMPT":"0"})
    return result.stdout

def source_guard(paths,expected,self_file):
    if set(expected)!=set(SERVICES) or any(not SHA.fullmatch(s) for s in expected.values()):return False
    try:
        for app in SERVICES:
            sha=expected[app];repo=paths.sources[app]
            # Contact only the source repository's configured origin; compare
            # exact remote main, not a potentially stale local-tracking ref.
            remote=git(repo,"ls-remote","--exit-code","origin","refs/heads/main").splitlines()
            if len(remote)!=1 or remote[0].split()!=[sha.encode(),b"refs/heads/main"]:return False
            if git(repo,"rev-parse","--verify",sha+"^{commit}").strip()!=sha.encode():return False
            for file,required in CONTRACTS[app].items():
                contents=git(repo,"show",sha+":"+file)
                if not all(value.encode() in contents for value in required):return False
        return hmac.compare_digest(git(paths.sources["operations"],"show",expected["operations"]+":scripts/provision_scoped_integrations.py"),self_file.read_bytes())
    except (OSError,ValueError,subprocess.SubprocessError):
        return False

def secure_dir(path,uid,private=False,sticky_lock_parent=False):
    if path.is_symlink():raise Blocked()
    st=path.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=uid or (st.st_mode&0o022 and not (sticky_lock_parent and st.st_mode&stat.S_ISVTX)) or (private and st.st_mode&0o077):raise Blocked()

def read_env(path,uid):
    secure_dir(path.parent,uid)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as handle:
        st=os.fstat(handle.fileno())
        mode=stat.S_IMODE(st.st_mode)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=uid or st.st_nlink!=1 or mode not in (0o600,0o640):raise Blocked()
        raw=handle.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:raise Blocked()
        return raw,st

def unquote(value):
    # EnvironmentFile supports multiline values; deliberately refuse ambiguous
    # input rather than appending into a preceding quoted/continued assignment.
    if value.endswith("\\"):raise Blocked()
    if value.startswith(("'",'"')):
        q=value[0]
        if len(value)<2 or value[-1]!=q or "\\" in value or q in value[1:-1]:raise Blocked()
        return value[1:-1]
    return value

def parse_env(raw):
    values={}
    try:text=raw.decode("utf-8")
    except UnicodeError:raise Blocked()
    if "\x00" in text:raise Blocked()
    for line in text.splitlines():
        line=line.strip()
        if not line or line.startswith(("#",";")):continue
        match=ASSIGN.fullmatch(line)
        if not match:raise Blocked()
        key,value=match.groups()
        if key in values:raise Blocked()
        values[key]=unquote(value)
    return values

def valid_key(value):
    return bool(SAFE_KEY.fullmatch(value) and len(set(value))>=12 and not any(x in value.lower() for x in ("placeholder","changeme","change-me","change_me","replace-with","synthetic","example-key")))

def equal(a,b):return hmac.compare_digest(a.encode(),b.encode())

def plan(paths,create=False):
    snapshots={app:read_env(paths.envs[app],paths.owner_uid) for app in SERVICES}
    values={app:parse_env(raw) for app,(raw,_) in snapshots.items()}
    additions={app:{} for app in SERVICES}
    state={}
    keys={}
    # Reject scoped keys accidentally written into the wrong service file.
    for name,apps in PAIRS.values():
        if any(name in values[app] for app in SERVICES if app not in apps):raise Blocked()
    for label,(name,apps) in PAIRS.items():
        present=[values[app][name] for app in apps if name in values[app]]
        if any(not valid_key(k) for k in present) or len(present)==2 and not equal(present[0],present[1]):raise Blocked()
        if present:
            key=present[0]
            # Distinct from every other existing secret, including generic
            # integration keys. Matching copies of this exact pair are allowed.
            if any(equal(key,v) for app in SERVICES for k,v in values[app].items() if k!=name and len(v)>=32):raise Blocked()
        elif create:
            key=secrets.token_urlsafe(48)
        else:
            key=None
        if key and any(equal(key,prior) for prior in keys.values()):raise Blocked()
        if key:keys[label]=key
        state[label]=len(present)==2
        if create:
            for app in apps:
                if name not in values[app]:additions[app][name]=key
    for (app,name),url in URLS.items():
        if any(name in values[other] for other in SERVICES if other!=app):raise Blocked()
        if name in values[app] and values[app][name]!=url:raise Blocked()
        state[name.lower()]=name in values[app]
        if create and name not in values[app]:additions[app][name]=url
    return snapshots,additions,state

def accounting_release_safe(paths,expected,snapshots):
    """Do not invalidate a prepared target release's immutable backend-env hash."""
    if paths.accounting_releases is None:return True
    target=paths.accounting_releases/expected["accounting"]
    if not target.exists() and not target.is_symlink():return True
    if target.is_symlink() or not target.is_dir():return False
    manifest=target/".release-manifest"
    if manifest.is_symlink() or not manifest.is_file():return False
    raw=snapshots["accounting"][0]
    # A missing scoped key necessarily changes the current backend env hash.
    if "ACCOUNTING_STAFF_PURCHASE_KEY" not in parse_env(raw):return False
    entries=[line.partition("=")[2] for line in manifest.read_text().splitlines() if line.startswith("backend_env_sha256=")]
    return len(entries)==1 and hmac.compare_digest(entries[0].encode(),hashlib.sha256(raw).hexdigest().encode())

def ensure_private_dir(path,uid):
    secure_dir(path.parent,uid)
    try:path.mkdir(mode=0o700)
    except FileExistsError:pass
    secure_dir(path,uid,private=True)

def lock_all(paths):
    stack=contextlib.ExitStack()
    try:
        for path in paths.locks:
            if not path.parent.exists():
                ensure_private_dir(path.parent,paths.owner_uid)
            secure_dir(path.parent,paths.owner_uid,sticky_lock_parent=True)
            fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
            stack.callback(os.close,fd)
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=paths.owner_uid or st.st_mode&0o022:raise Blocked()
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return stack
    except BaseException:
        stack.close();raise

def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def snapshot_same(path,snapshot,uid):
    raw,st=read_env(path,uid);old,oldst=snapshot
    return raw==old and (st.st_dev,st.st_ino,st.st_mtime_ns,stat.S_IMODE(st.st_mode),st.st_uid,st.st_gid)==(oldst.st_dev,oldst.st_ino,oldst.st_mtime_ns,stat.S_IMODE(oldst.st_mode),oldst.st_uid,oldst.st_gid)

def private_backup(paths,snapshots,additions):
    ensure_private_dir(paths.backup,paths.owner_uid)
    folder=Path(tempfile.mkdtemp(prefix="provision-",dir=paths.backup))
    secure_dir(folder,paths.owner_uid,private=True)
    for app in SERVICES:
        if not additions[app]:continue
        fd=os.open(folder/(app+".env"),os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as handle:
            handle.write(snapshots[app][0]);handle.flush();os.fsync(handle.fileno())
    fsync_dir(folder);fsync_dir(paths.backup)

def replace_env(path,snapshot,additions,uid):
    old,st=snapshot
    if not snapshot_same(path,snapshot,uid):raise Blocked()
    new=old+(b"" if not old or old.endswith(b"\n") else b"\n")+b"\n# Scoped internal integrations (provisioned; no credentials logged)\n"+b"".join(f"{k}={v}\n".encode() for k,v in additions.items())
    fd,name=tempfile.mkstemp(prefix=".scoped-env-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as handle:
            if os.geteuid()==0:os.fchown(handle.fileno(),st.st_uid,st.st_gid)
            os.fchmod(handle.fileno(),stat.S_IMODE(st.st_mode))
            handle.write(new);handle.flush();os.fsync(handle.fileno())
        if not snapshot_same(path,snapshot,uid):raise Blocked()
        os.replace(name,path)
        fsync_dir(path.parent)
    finally:
        try:os.unlink(name)
        except FileNotFoundError:pass

def run(paths,expected,self_file,apply=False,guard=source_guard):
    status={"source_guard":False,"accounting_release_safe":False,"secure_and_nonconflicting":False,"configured":False,"applied":False,"partial_retry_required":False}
    try:
        status["source_guard"]=guard(paths,expected,self_file)
        if not status["source_guard"]:return status
        snapshots,_,state=plan(paths)
        status["accounting_release_safe"]=accounting_release_safe(paths,expected,snapshots)
        if not status["accounting_release_safe"]:return status
        status.update(state);status["secure_and_nonconflicting"]=True
        status["configured"]=all(state.values())
        if not apply or status["configured"]:return status
        with lock_all(paths):
            # Verify authority and re-read all scopes under the lock before any writes.
            status["source_guard"]=guard(paths,expected,self_file)
            if not status["source_guard"]:return status
            snapshots,additions,state=plan(paths,create=True)
            status["accounting_release_safe"]=accounting_release_safe(paths,expected,snapshots)
            if not status["accounting_release_safe"]:return status
            if all(state.values()):
                status.update(state);status["configured"]=True;return status
            if not all(snapshot_same(paths.envs[a],snapshots[a],paths.owner_uid) for a in SERVICES):raise Blocked()
            private_backup(paths,snapshots,additions)
            # Cross-file replacements cannot be one filesystem transaction.
            # A durable partial application is safe because no service restarts;
            # a retry copies the still-present exact key to a missing peer.
            status["partial_retry_required"]=True
            for app in SERVICES:
                if additions[app]:replace_env(paths.envs[app],snapshots[app],additions[app],paths.owner_uid)
            _,_,verified=plan(paths)
            status.update(verified);status["configured"]=all(verified.values())
            status["applied"]=status["configured"]
            status["partial_retry_required"]=not status["configured"]
    except Exception:
        status["secure_and_nonconflicting"]=False
        status["configured"]=False
    return status

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operations-sha",required=True)
    parser.add_argument("--inventory-sha",required=True)
    parser.add_argument("--accounting-sha",required=True)
    parser.add_argument("--apply",action="store_true",help="Only append absent matching credentials and loopback settings; no restart")
    args=parser.parse_args()
    expected={"operations":args.operations_sha,"inventory":args.inventory_sha,"accounting":args.accounting_sha}
    if os.geteuid()!=0:
        print(json.dumps({"source_guard":False,"accounting_release_safe":False,"secure_and_nonconflicting":False,"configured":False,"applied":False}))
        return 1
    status=run(PRODUCTION,expected,Path(__file__),args.apply)
    print(json.dumps(status,sort_keys=True))
    return 0 if status["source_guard"] and status["configured"] else 1

if __name__=="__main__":
    raise SystemExit(main())
