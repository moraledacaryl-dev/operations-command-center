#!/usr/bin/env python3
"""Separate protected release step. Does not start/enable/install services or write DB."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import stat
import tempfile
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request

from provision_scoped_integrations import PRODUCTION, SERVICES, SHA, git, lock_all, run, secure_dir, fsync_dir, Blocked

MARKER=Path("/etc/hiddenoasis/operations-staff-purchase-publisher.enabled")
UNITS=("operations-staff-purchase-publisher.service","operations-staff-purchase-publisher.timer")
TIMER=UNITS[1]

def active_releases(expected):
    try:
        return (Path("/opt/operations-command-center/current").resolve(strict=True)==Path("/opt/operations-command-center/releases")/expected["operations"] and
                Path("/opt/accounting-current").resolve(strict=True)==Path("/opt/accounting-releases")/expected["accounting"] and
                git(PRODUCTION.sources["inventory"],"rev-parse","HEAD").strip()==expected["inventory"].encode() and
                Path("/opt/operations-command-center/current/release.env").read_text().strip()=="RELEASE_SHA="+expected["operations"])
    except (OSError,subprocess.SubprocessError):return False

def unit_source(unit,expected):
    # Canonical release must already contain the exact source-controlled unit.
    contents=git(PRODUCTION.sources["operations"],"show",expected["operations"]+":deployment/systemd/"+unit)
    if (Path("/opt/operations-command-center/current/deployment/systemd")/unit).read_bytes()!=contents:raise Blocked()
    return contents

def units_match(expected):
    try:
        for unit in UNITS:
            path=Path("/etc/systemd/system")/unit
            if path.is_symlink() or path.stat().st_uid!=0 or stat.S_IMODE(path.stat().st_mode)!=0o644 or path.read_bytes()!=unit_source(unit,expected):return False
        return True
    except (Blocked,OSError,subprocess.SubprocessError):return False

def systemctl_status(command,unit=TIMER):
    return subprocess.run(["systemctl",command,unit],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10).stdout.decode().strip()

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def healthy(expected):
    try:
        if any(systemctl_status("is-active",name)!="active" for name in ("operations-backend.service","hiddenoasis-inventory-backend.service","accounting-backend.service")):return False
        opener=build_opener(ProxyHandler({}),NoRedirect())
        def read(url,host):
            with opener.open(Request(url,headers={"Host":host}),timeout=5) as r:
                raw=r.read(64*1024+1)
                if r.status!=200 or len(raw)>64*1024:raise Blocked()
                return json.loads(raw)
        ops=read("http://127.0.0.1:8200/api/readyz","operations.hiddenoasis.app")
        inv=read("http://127.0.0.1:8300/api/v1/ready","inventory.hiddenoasis.app")
        acct=read("http://127.0.0.1:8000/healthz","accounting.hiddenoasis.app")
        return bool(ops.get("ready") is True and ops.get("release_sha")==expected["operations"] and inv.get("status")=="ready" and inv.get("database")=="ok" and acct.get("ok") is True)
    except (Blocked,OSError,ValueError,subprocess.SubprocessError):return False

def install_units(expected):
    root=Path("/etc/systemd/system");secure_dir(root,0)
    sources={unit:unit_source(unit,expected) for unit in UNITS}
    # Validate every existing path first. Never overwrite an installed unit.
    for unit,contents in sources.items():
        path=root/unit
        if path.exists() or path.is_symlink():
            if path.is_symlink() or path.stat().st_uid!=0 or stat.S_IMODE(path.stat().st_mode)!=0o644 or path.read_bytes()!=contents:raise Blocked()
    for unit,contents in sources.items():
        path=root/unit
        if path.exists():continue
        fd,name=tempfile.mkstemp(prefix=".staff-purchase-unit-",dir=root)
        try:
            with os.fdopen(fd,"wb") as handle:
                os.fchmod(handle.fileno(),0o644);handle.write(contents);handle.flush();os.fsync(handle.fileno())
            os.link(name,path,follow_symlinks=False) # Atomic create, never overwrite
            fsync_dir(root)
        finally:os.unlink(name)

def authorize(expected,install=False):
    result={"source_config_verified":False,"active_releases_verified":False,"healthy":False,"unit_files_verified":False,"timer_disabled":False,"units_installed":False,"marker_created":False}
    if set(expected)!=set(SERVICES) or any(not SHA.fullmatch(s) for s in expected.values()):return result
    try:
        with lock_all(PRODUCTION):
            helper=Path(__file__).with_name("provision_scoped_integrations.py")
            if Path(__file__).read_bytes()!=git(PRODUCTION.sources["operations"],"show",expected["operations"]+":scripts/authorize_staff_purchase_publisher.py"):return result
            check=run(PRODUCTION,expected,helper,apply=False)
            result["source_config_verified"]=bool(check["source_guard"] and check["configured"])
            result["active_releases_verified"]=active_releases(expected)
            result["healthy"]=healthy(expected)
            result["unit_files_verified"]=units_match(expected)
            enabled=systemctl_status("is-enabled")
            result["timer_disabled"]=(systemctl_status("is-active") in ("inactive","failed","") and enabled in (("disabled","not-found","") if install else ("disabled",)))
            if not all(result[k] for k in ("source_config_verified","active_releases_verified","healthy","timer_disabled")):return result
            if install:
                install_units(expected)
                result["unit_files_verified"]=units_match(expected)
                result["units_installed"]=result["unit_files_verified"]
                return result
            if not result["unit_files_verified"]:return result
            secure_dir(MARKER.parent,0)
            # Marker is distinct explicit consent and cannot overwrite old authorization.
            fd=os.open(MARKER,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
            with os.fdopen(fd,"w") as handle:
                os.fchmod(handle.fileno(),0o644)
                json.dump({"operations_sha":expected["operations"],"accounting_sha":expected["accounting"]},handle)
                handle.write("\n");handle.flush();os.fsync(handle.fileno())
            fsync_dir(MARKER.parent);result["marker_created"]=True
    except Exception:pass # All failures stay closed; no exceptions or secret-bearing output.
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for app in SERVICES:parser.add_argument("--"+app+"-sha",required=True)
    stage=parser.add_mutually_exclusive_group(required=True)
    stage.add_argument("--install-units",action="store_true",help="Install only exact absent units from verified active canonical release; no daemon reload/start")
    stage.add_argument("--authorize",action="store_true",help="Explicit separate activation consent; does not start timer")
    args=parser.parse_args()
    result=authorize({app:getattr(args,app+"_sha") for app in SERVICES},install=args.install_units) if os.geteuid()==0 else {"marker_created":False,"units_installed":False}
    print(json.dumps(result,sort_keys=True))
    return 0 if result.get("units_installed") or result.get("marker_created") else 1

if __name__=="__main__":raise SystemExit(main())
