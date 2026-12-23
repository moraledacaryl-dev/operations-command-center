"""Gated bounded scheduler for the dedicated reference-only outbox publisher."""
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys

MARKER=Path("/etc/hiddenoasis/operations-staff-purchase-publisher.enabled")
OPERATIONS_ACTIVE=Path("/opt/operations-command-center/current")
ACCOUNTING_ACTIVE=Path("/opt/accounting-current")
SHA=re.compile(r"[0-9a-f]{40}\Z")
OTHER_KEYS=("INTEGRATION_API_KEY","OPERATIONS_DELIVERY_COMMAND_KEY","ROOM_USAGE_COMMAND_KEY","INVENTORY_DELIVERY_ROSTER_KEY","INVENTORY_STAFF_PURCHASE_REVIEW_KEY")

def authorized(marker=MARKER,operations_active=OPERATIONS_ACTIVE,accounting_active=ACCOUNTING_ACTIVE,
               operations_releases=Path("/opt/operations-command-center/releases"),accounting_releases=Path("/opt/accounting-releases"),owner_uid=0):
    try:
        key=os.getenv("ACCOUNTING_STAFF_PURCHASE_KEY","")
        if os.getenv("ACCOUNTING_STAFF_PURCHASE_URL")!="http://127.0.0.1:8000" or len(key)<32:return False
        if any(hmac.compare_digest(key.encode(),os.environ.get(n,"").encode()) for n in OTHER_KEYS):return False
        fd=os.open(marker,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,"rb") as handle:
            st=os.fstat(handle.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=owner_uid or st.st_nlink!=1 or stat.S_IMODE(st.st_mode)!=0o644:return False
            raw=handle.read(1025)
        if len(raw)>1024:return False
        stamp=json.loads(raw)
        if set(stamp)!={"operations_sha","accounting_sha"} or any(not isinstance(v,str) or not SHA.fullmatch(v) for v in stamp.values()):return False
        return (operations_active.resolve(strict=True)==operations_releases/stamp["operations_sha"] and
                accounting_active.resolve(strict=True)==accounting_releases/stamp["accounting_sha"])
    except (OSError,ValueError,TypeError):return False

def main():
    if not authorized():
        print(json.dumps({"publisher_authorized":False}))
        return 1
    if sys.argv[1:]==["--check-only"]:
        print(json.dumps({"publisher_authorized":True}));return 0
    if sys.argv[1:]:return 1
    # Import the database/publisher only after release and credential checks.
    from scripts.publish_staff_purchase_reviews import publish_once
    for _ in range(8):
        if not publish_once():break
    print(json.dumps({"publisher_authorized":True}))
    return 0

if __name__=="__main__":raise SystemExit(main())
