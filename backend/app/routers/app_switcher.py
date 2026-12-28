"""Read-only navigation for individually reviewed Staff ID mappings."""

import json
import os

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..services.reception_source_identity import SCOPE_ENV, canonical_staff_id, verified_employee_scope
from .api import can_view_all, require_user, user_departments

router = APIRouter(prefix="/api/auth")

# Configuration can select shortcuts, never URLs or destination permissions.
WORKFLOWS = {
    "my_work": ("Operations", "My work", "/my-work"),
    "reception": ("Operations", "Reception dashboard", "/reception"),
    "housekeeping": ("Operations", "Housekeeping", "/housekeeping"),
    "breakfast_plan": ("Accounting", "Plan breakfast", "https://accounting.hiddenoasis.app/breakfast-planning"),
    "breakfast_send": ("POS", "Send included meals", "https://pos.hiddenoasis.app/reception-breakfast"),
    "night_sales": ("POS", "After-hours sales", "https://pos.hiddenoasis.app/after-hours"),
    "cashier_breakfast": ("POS", "Breakfast and extras", "https://pos.hiddenoasis.app/breakfast"),
    "reception_drawer": ("Accounting", "View drawer", "https://accounting.hiddenoasis.app/reception-transactions"),
    "active_tickets": ("POS", "View tickets", "https://pos.hiddenoasis.app/kitchen?view=active"),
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


def named_workflows(db: Session, user: User) -> set[str]:
    """Intersect explicit navigation grants with current department and identity evidence."""
    links = verified_employee_scope(os.getenv("APP_SWITCHER_STAFF_LINKS_JSON"))
    account = str(user.id)
    staff_id = links.get(account)
    if not staff_id:
        return set()
    raw = os.getenv(SCOPE_ENV)
    desk = verified_employee_scope(raw)
    # Never accept one account mapped to two employees, or the reverse.
    if raw is not None and (not desk or desk.get(account, staff_id) != staff_id or
                            (staff_id in desk.values() and account not in desk)):
        return set()
    keys = reviewed_workflows(os.getenv("APP_SWITCHER_WORKFLOWS_JSON", "[]"), set(links.values())).get(staff_id, set())
    departments = {dept["name"] for dept in user_departments(db, user)}
    front_desk = "Front Desk" in departments
    # A removed Front Desk membership must invalidate that employee's old routing.
    if account in desk and not front_desk:
        return set()
    if not front_desk and not can_view_all(user):
        keys.discard("reception")
    named_desk = front_desk and account in desk and canonical_staff_id(db, user.id) == staff_id
    security = "Security" in departments
    if not named_desk:
        keys -= {"breakfast_send", "reception_drawer"}
    if not security:
        keys.discard("night_sales")
    if not (named_desk or security):
        keys.discard("breakfast_plan")
    return keys


@router.get("/app-switcher")
def app_switcher(user: User = Depends(require_user), db: Session = Depends(get_db),
                 x_operations_user: str | None = Header(default=None)):
    if os.getenv("OPERATIONS_APP_SWITCHER_ENABLED") != "true":
        raise HTTPException(status_code=404, detail="Apps are unavailable")
    if user.must_change_password or not user.email or not user.password_hash:
        raise HTTPException(status_code=403, detail="Apps are unavailable")
    if x_operations_user is not None and x_operations_user != str(user.id):
        raise HTTPException(status_code=409, detail="Account changed. Reopen Apps.")
    keys = named_workflows(db, user)
    if not keys:
        raise HTTPException(status_code=403, detail="Apps are unavailable")
    return [
        {"app": app, "label": label, "href": href}
        for key, (app, label, href) in WORKFLOWS.items() if key in keys
    ]
