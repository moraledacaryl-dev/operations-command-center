"""Read-only navigation for individually reviewed Staff ID mappings."""

import json
import os

from fastapi import APIRouter, Depends, HTTPException

from ..models import User
from ..services.reception_source_identity import verified_employee_scope
from .api import require_user

router = APIRouter(prefix="/api/auth")

# Configuration can select shortcuts, never URLs or destination permissions.
WORKFLOWS = {
    "my_work": ("Operations", "My work", "/my-work"),
    "reception": ("Operations", "Reception dashboard", "/reception"),
    "housekeeping": ("Operations", "Housekeeping", "/housekeeping"),
    "kitchen": ("POS", "Kitchen tickets", "https://pos.hiddenoasis.app/kitchen-board"),
    "recipes": ("POS", "Recipes", "https://pos.hiddenoasis.app/recipes"),
    "cafe": ("POS", "Café tickets", "https://pos.hiddenoasis.app/kitchen?station=cafe"),
    "bar": ("POS", "Bar tickets", "https://pos.hiddenoasis.app/bar"),
    "cashier": ("POS", "Cashier", "https://pos.hiddenoasis.app/pos"),
    "stock": ("Inventory", "Stock requests", "https://inventory.hiddenoasis.app/stock-requests"),
    "schedule": ("Staff & Payroll", "My schedule", "https://staff.hiddenoasis.app/me#my-schedule"),
    "attendance": ("Staff & Payroll", "My approved hours", "https://staff.hiddenoasis.app/me#my-attendance"),
    "staff_requests": ("Staff & Payroll", "My leave requests", "https://staff.hiddenoasis.app/me#my-leave"),
    "staff_schedule_review": ("Staff & Payroll", "Team schedule", "https://staff.hiddenoasis.app/schedule"),
    "staff_request_review": ("Staff & Payroll", "Review staff requests", "https://staff.hiddenoasis.app/schedule/requests"),
    "bookings": ("Accounting", "Bookings", "https://accounting.hiddenoasis.app/bookings"),
}


def reviewed_workflows(raw: str, staff_ids: set[str]) -> dict[str, set[str]]:
    if len(raw) > 32768:
        return {}
    try:
        rows = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(rows, list) or len(rows) > len(staff_ids):
        return {}
    result = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 2:
            return {}
        staff_id, keys = row
        if not isinstance(staff_id, str) or staff_id not in staff_ids or staff_id in result:
            return {}
        if not isinstance(keys, list) or len(keys) > len(WORKFLOWS):
            return {}
        if any(not isinstance(key, str) or key not in WORKFLOWS for key in keys) or len(set(keys)) != len(keys):
            return {}
        result[staff_id] = set(keys)
    return result


@router.get("/app-switcher")
def app_switcher(user: User = Depends(require_user)):
    if os.getenv("OPERATIONS_APP_SWITCHER_ENABLED") != "true":
        raise HTTPException(status_code=404, detail="Apps are unavailable")
    if user.must_change_password or not user.email or not user.password_hash:
        raise HTTPException(status_code=403, detail="Apps are unavailable")
    links = verified_employee_scope(os.getenv("APP_SWITCHER_STAFF_LINKS_JSON"))
    staff_id = links.get(str(user.id))
    grants = reviewed_workflows(os.getenv("APP_SWITCHER_WORKFLOWS_JSON", "[]"), set(links.values()))
    keys = grants.get(staff_id)
    if not keys:
        raise HTTPException(status_code=403, detail="Apps are unavailable")
    return [
        {"app": app, "label": label, "href": href}
        for key, (app, label, href) in WORKFLOWS.items() if key in keys
    ]
