"""Named Reception scopes use verified Staff employee IDs, not legacy login IDs."""

import json
import os
import re

from ..integration_models import ExternalUserIdentity
from ..models import Department, User, UserDepartment

# An explicit, reviewed server-only crosswalk is the authority for live panels.
# Legacy source-account links remain untouched for historical integrations.
SCOPE_ENV = "RECEPTION_STAFF_EMPLOYEE_LINKS_JSON"


def _canonical_decimal(value, maximum):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", value):
        return False
    return int(value) <= maximum


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate account")
        result[key] = value
    return result


def verified_employee_scope(raw):
    """Strict unique numeric mapping. Malformed configuration grants nothing."""
    if not isinstance(raw, str) or not raw.strip() or len(raw) > 16384:
        return {}
    try:
        rows = json.loads(raw, object_pairs_hook=_unique_object)
        if not isinstance(rows, dict) or len(rows) > 200:
            return {}
        if any(not _canonical_decimal(key, 2**31 - 1) or
               not _canonical_decimal(value, 2**63 - 1) for key, value in rows.items()):
            return {}
        if len(set(rows.values())) != len(rows):
            return {}
        return rows
    except (ValueError, TypeError, RecursionError):
        return {}


def _current_named_front_desk(db, user_id):
    user = db.get(User, user_id)
    if not user or not user.is_active or not user.email or not user.password_hash:
        return False
    if user.department_id:
        department = db.get(Department, user.department_id)
        if department and department.name == "Front Desk":
            return True
    return db.query(UserDepartment.id).join(
        Department, UserDepartment.department_id == Department.id,
    ).filter(UserDepartment.user_id == user_id, Department.name == "Front Desk").first() is not None


def canonical_staff_id(db, user_id: int) -> str | None:
    if type(user_id) is not int or not 0 < user_id <= 2**31 - 1:
        return None
    environment = os.getenv("ENVIRONMENT", "development").strip().lower()
    raw = os.getenv(SCOPE_ENV)
    if raw is not None or environment not in {"local", "test", "development"}:
        staff_id = verified_employee_scope(raw).get(str(user_id))
        if staff_id is None or not _current_named_front_desk(db, user_id):
            return None
        return staff_id

    # Legacy source-link fixtures remain supported only in local/test training.
    # Real deployment must configure the verified employee crosswalk explicitly.
    links = db.query(ExternalUserIdentity.external_user_id).filter_by(
        user_id=user_id, source_app="hidden_oasis_staff_payroll", status="active",
    ).limit(2).all()
    if len(links) != 1 or not _canonical_decimal(links[0][0], 2**63 - 1):
        return None
    return links[0][0]
