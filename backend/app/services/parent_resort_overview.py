"""Source-only aggregate read model. No route, enrollment, or live source calls.

Only trusted private adapters may call this projection after their own exact
property/date/category/custody checks. Never pass a browser request as a source.
"""
from datetime import datetime, timedelta
import os
import re
from zoneinfo import ZoneInfo

from .. import models

PROPERTY = "253718"
ZONE = ZoneInfo("Asia/Manila")
MAX_AGE = timedelta(minutes=2)
ROLE = "resort_viewer"


def parent_overview_allowed(user, *, env=None):
    """An additional gate, not a substitute for isolated role/API authorization."""
    env = os.environ if env is None else env
    if env.get("PARENT_RESORT_OVERVIEW_ENABLED") != "true":
        return False
    ids = env.get("PARENT_RESORT_OVERVIEW_USER_IDS", "").split(",")
    if not ids or any(not re.fullmatch(r"[1-9][0-9]{0,9}", item.strip()) for item in ids):
        return False
    approved = {int(item.strip()) for item in ids}
    return (getattr(user, "role", None) == ROLE
            and getattr(user, "is_active", False) is True
            and type(getattr(user, "id", None)) is int and user.id in approved)




def parent_viewer_is_isolated(db, user):
    """Exact grant and no staff department membership are both required."""
    return (parent_overview_allowed(user) and user.department_id is None
            and db.query(models.UserDepartment.id).filter(
                models.UserDepartment.user_id == user.id).first() is None)


def _empty(state="unavailable", observed=None):
    return {"state": state, "value": None, "observed_at": observed}


def _stamp(value, now):
    if not isinstance(value, str) or len(value) > 48:
        return None
    try:
        stamp = datetime.fromisoformat(value)
        return stamp if stamp.tzinfo is not None and stamp <= now else None
    except (ValueError, TypeError, OverflowError):
        return None


def _measure(source, field, coverage, now, *, maximum=100_000):
    """A zero is valid only in an explicitly complete, verified source."""
    if (not isinstance(source, dict)
            or source.get("property_id") != PROPERTY
            or source.get("business_date") != now.astimezone(ZONE).date().isoformat()
            or source.get("coverage") != coverage):
        return _empty()
    stamp = _stamp(source.get("observed_at"), now)
    if stamp is None:
        return _empty()
    if stamp.astimezone(ZONE).date() != now.astimezone(ZONE).date() or now - stamp > MAX_AGE:
        return _empty("stale", stamp.isoformat())
    value = source.get(field)
    if type(value) is not int or not 0 <= value <= maximum:
        return _empty()
    return {"state": "verified", "value": value, "observed_at": stamp.isoformat()}


def _money(source, field, coverage, now):
    if not isinstance(source, dict) or source.get("currency") != "PHP":
        return _empty()
    # Integer centavos, not float rounding or a balance/account/reference.
    return _measure(source, field, coverage, now, maximum=100_000_000_000)


def _reported(source, schedule, now):
    """Existing validated Reception partial mirror: report only returned rows."""
    if (not isinstance(source, dict) or source.get("coverage") != "partial_booking_mirror"
            or source.get("complete_manifest_verified") is not False
            or source.get("business_date") != now.astimezone(ZONE).date().isoformat()):
        return _empty()
    # fetched_at confirms receipt of the projection, not full inventory coverage.
    stamp = _stamp(source.get("fetched_at"), now)
    if stamp is None:
        return _empty()
    if now - stamp > MAX_AGE or stamp.astimezone(ZONE).date() != now.astimezone(ZONE).date():
        return _empty("stale", stamp.isoformat())
    rows = source.get("rows")
    if not isinstance(rows, list) or len(rows) > 100 or any(
            not isinstance(row, dict) or row.get("schedule") not in {"arrival", "checkout", "overnight"}
            for row in rows):
        return _empty()
    count = sum(row["schedule"] == schedule for row in rows)
    # A partial record set cannot establish a zero for the property.
    return {"state": "reported" if count else "unavailable",
            "value": count or None, "observed_at": stamp.isoformat()}


def overview_projection(*, now, mirror=None, room_units=None, actual_rooms=None,
                        pool_count=None, pool_payment=None, chiller=None, ice_cream=None):
    """Project approved source envelopes into an allowlisted, no-PII shape.

    mirror is the already-validated scoped Reception projection (property 253718);
    callers must never grant parents Reception access just to read it.
    Every other envelope requires a separately certified private adapter. Until
    then pass None, not an inferred count, money value, drawer balance or zero.
    """
    if now.tzinfo is None:
        raise ValueError("Timezone-aware current time required")
    pool_methods = {}
    # Submitted includes verified; the two columns are not additive.
    # Keep optional bank/other distinct; no inferred payment-method mapping.
    for method in ("cash", "gcash", "bank", "other"):
        submitted = _money(pool_payment, f"{method}_submitted_centavos",
                           "complete_pool_receipt_evidence", now)
        verified = _money(pool_payment, f"{method}_verified_centavos",
                          "complete_pool_receipt_evidence", now)
        if (verified["value"] is not None and (submitted["value"] is None
                or verified["value"] > submitted["value"])):
            submitted, verified = _empty(), _empty()
        pool_methods[method] = {"submitted": submitted, "verified": verified}
    return {
        "business_date": now.astimezone(ZONE).date().isoformat(),
        "rooms": {
            "total": _measure(room_units, "physical_room_count", "verified_physical_room_registry", now),
            "occupied": _measure(actual_rooms, "occupied_room_count", "verified_actual_room_state", now),
            "arrivals": _measure(actual_rooms, "confirmed_arrivals", "verified_actual_room_state", now),
            "departures": _measure(actual_rooms, "confirmed_departures", "verified_actual_room_state", now),
            "reported_arrivals": _reported(mirror, "arrival", now),
            "reported_departures": _reported(mirror, "checkout", now),
        },
        "pool": {
            "admissions": _measure(pool_count, "security_admissions", "complete_security_admissions", now),
            "payments": pool_methods,
            "pending": _measure(pool_payment, "pending_receipt_count", "complete_pool_receipt_evidence", now),
        },
        "chiller": {
            "sales": _money(chiller, "confirmed_sales_centavos", "complete_chiller_sales", now),
            "pending": _measure(chiller, "pending_sale_count", "complete_chiller_sales", now),
        },
        "ice_cream": {
            "sales": _money(ice_cream, "confirmed_sales_centavos", "complete_ice_cream_sales", now),
            "pending": _measure(ice_cream, "pending_sale_count", "complete_ice_cream_sales", now),
        },
    }
