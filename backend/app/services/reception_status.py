"""Default-off, named-user Reception POS/Staff read-only projections."""
import json
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx

from ..clock import utc_now
from ..integration_models import ExternalUserIdentity
from ..routers.my_work import PROPERTY_TIMEZONE

STATIONS = ("kitchen", "cafe", "bar", "unclassified")
LINES = ("queued", "acknowledged", "in_progress", "ready")
DRINKS = ("queued", "in_progress", "ready")
MAX_RESPONSE_BYTES = 65536


def _mapped(db, user):
    if not getattr(user, "is_active", False):
        return False
    links = db.query(ExternalUserIdentity.external_user_id).filter_by(
        user_id=user.id, source_app="hidden_oasis_staff_payroll", status="active"
    ).limit(2).all()
    if len(links) != 1:
        return False
    # Staff canonical identity is a positive integer ID, not an email/name or
    # a guessed employee code. A linked account still needs explicit approval.
    source_id = str(links[0][0])
    return source_id.isascii() and source_id.isdecimal() and 0 < int(source_id) < 2**63


def _configured(prefix, user_id, path):
    if os.getenv(prefix + "_ENABLED") != "true":
        return None
    ids = [s.strip() for s in os.getenv(prefix + "_USER_IDS", "").split(",")]
    if any(not i.isascii() or not i.isdecimal() or len(i) > 10 or int(i) < 1 for i in ids):
        return None
    if user_id not in {int(i) for i in ids}:
        return None
    url, key = (os.getenv(prefix + "_" + part, "").strip() for part in ("URL", "KEY"))
    parts = urlsplit(url)
    # Exact local path; no arbitrary remote host, redirects, embedded creds,
    # query strings, or provisioned public URL in a client bundle.
    if (
        parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "::1"}
        or not parts.port or parts.path != path or parts.username or parts.password
        or parts.query or parts.fragment or len(key) < 32 or not key.isascii()
        or len(set(key)) < 12
    ):
        return None
    other_keys = {os.getenv(s, "").strip() for s in (
        "RECEPTION_POS_SUMMARY_KEY", "RECEPTION_STAFFING_KEY", "RECEPTION_ACCOUNTING_CASH_KEY",
    ) if s != prefix + "_KEY"}
    if key in other_keys:
        return None
    return url, key


def _fetch(url, key, header):
    with httpx.Client(timeout=3.0, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", url, headers={header: key}) as response:
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise ValueError("Response too large")
            return json.loads(body)


def _date_time(value):
    if not isinstance(value, str) or len(value) > 48:
        raise ValueError("Timestamp missing")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Timestamp has no timezone")
    return parsed.astimezone(timezone.utc)


def _source_time(data):
    if not isinstance(data, dict):
        raise ValueError("Unexpected response")
    now = utc_now()
    observed = _date_time(data["observed_at"])
    if not now - timedelta(seconds=60) <= observed <= now:
        raise ValueError("Source observation is stale or future-dated")
    day = now.astimezone(PROPERTY_TIMEZONE).date()
    if data.get("business_date") != day.isoformat() or observed.astimezone(PROPERTY_TIMEZONE).date() != day:
        raise ValueError("Wrong business date")
    return observed, day


def _count(value):
    if type(value) is not int or not 0 <= value <= 100_000:
        raise ValueError("Invalid count")
    return value


def _counts(data, status_names):
    if not isinstance(data, dict) or set(data) != set(status_names):
        raise ValueError("Invalid status rows")
    return {name: _count(data[name]) for name in status_names}


def _pos_projection(data):
    observed, day = _source_time(data)
    if data.get("ticket_scope") != "all_active_kds_lines" or set(data["stations"]) != set(STATIONS):
        raise ValueError("Unexpected POS station scope")
    stations = {}
    for station in STATIONS:
        row = data["stations"][station]
        lines, orders = _count(row["active_lines"]), _count(row["active_orders"])
        states = _counts(row["line_statuses"], LINES)
        if lines != sum(states.values()) or orders > lines or bool(orders) != bool(lines):
            raise ValueError("Inconsistent POS counts")
        stations[station] = {"active_lines": lines, "active_orders": orders, "line_statuses": states}
    drink_data = data["breakfast_drinks"]
    drink_state = drink_data.get("state")
    drinks = {"state": drink_state}
    if drink_state == "available":
        if drink_data.get("station") not in {"cafe", "bar"}:
            raise ValueError("Unknown drink station")
        counts = _counts(drink_data["task_statuses"], DRINKS)
        tasks = _count(drink_data["active_tasks"])
        if tasks != sum(counts.values()):
            raise ValueError("Inconsistent drink counts")
        drinks.update(station=drink_data["station"], active_tasks=tasks, task_statuses=counts)
    elif drink_state not in {"disabled", "unavailable"}:
        raise ValueError("Unexpected drink state")
    return {"business_date": day.isoformat(), "observed_at": observed.isoformat(),
            "stations": stations, "breakfast_drinks": drinks}


def _short_text(value, *, optional=False):
    if value is None and optional:
        return ""
    if not isinstance(value, str) or len(value) > 180 or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid display text")
    value = value.strip()
    if not value and not optional:
        raise ValueError("Missing display text")
    return value


def _staff_identity(row, identities):
    staff_id = row["source_staff_id"]
    if type(staff_id) is not int or staff_id < 1 or staff_id >= 2**63:
        raise ValueError("Invalid staff ID")
    name, code = _short_text(row["display_name"]), _short_text(row["employee_code"])
    if staff_id in identities and identities[staff_id] != (name, code):
        raise ValueError("Ambiguous staff ID")
    identities[staff_id] = (name, code)
    return staff_id, {"display_name": name, "department": _short_text(row.get("department"), optional=True),
                      "position": _short_text(row.get("position"), optional=True)}


def _bounded_rows(rows):
    if not isinstance(rows, list) or len(rows) > 250:
        raise ValueError("Invalid staff record list")
    return rows


def _staff_projection(data):
    observed, day = _source_time(data)
    start_day = datetime.combine(day, datetime.min.time(), PROPERTY_TIMEZONE).astimezone(timezone.utc)
    identities, scheduled = {}, set()
    schedule, attendance = data["schedule"], data["attendance"]
    schedule_state = schedule.get("state")
    shifts = None
    if schedule_state in {"published", "partial"}:
        shifts = []
        seen = set()
        for row in _bounded_rows(schedule["shifts_today"]):
            ident, safe = _staff_identity(row, identities)
            start, end = (_date_time(row[field]) for field in ("scheduled_start", "scheduled_end"))
            if not (start < end <= start + timedelta(days=1) and start < start_day + timedelta(days=1) and end > start_day):
                raise ValueError("Shift outside business day")
            active = start <= observed < end
            if row.get("scheduled_now") is not active:
                raise ValueError("Inconsistent schedule state")
            occurrence = (ident, start, end)
            if occurrence in seen:
                raise ValueError("Duplicate published shift")
            seen.add(occurrence)
            if active:
                scheduled.add(ident)
            shifts.append({**safe, "scheduled_start": start.isoformat(), "scheduled_end": end.isoformat(), "scheduled_now": active})
    elif schedule_state != "unavailable" or schedule.get("shifts_today") is not None:
        raise ValueError("Unexpected schedule state")

    attendance_state = attendance.get("state")
    if attendance.get("scope") != "current_business_date_only" or attendance.get("physical_presence_verified") is not False:
        raise ValueError("Unsafe attendance scope")
    records = None
    recorded_people = set()
    if attendance_state == "records_available":
        records, open_ids, seen = [], set(), set()
        for row in _bounded_rows(attendance["records"]):
            ident, safe = _staff_identity(row, identities)
            start = _date_time(row["recorded_in"])
            end = _date_time(row["recorded_out"]) if row.get("recorded_out") is not None else None
            state = "closed_record" if end is not None else "open_record"
            if row.get("record_state") != state or not start_day <= start <= observed:
                raise ValueError("Attendance timestamp invalid")
            if end is not None and not start < end <= observed:
                raise ValueError("Attendance end invalid")
            if end is None:
                if ident in open_ids:
                    raise ValueError("Ambiguous open attendance")
                open_ids.add(ident)
            occurrence = (ident, start, end)
            if occurrence in seen:
                raise ValueError("Duplicate attendance record")
            seen.add(occurrence)
            recorded_people.add(ident)
            records.append({**safe, "recorded_in": start.isoformat(), "recorded_out": end.isoformat() if end else None, "record_state": state})
        if not records:
            raise ValueError("Empty records marked available")
    elif attendance_state != "unverified" or attendance.get("records") is not None:
        raise ValueError("Unexpected attendance state")
    return {
        "business_date": day.isoformat(), "observed_at": observed.isoformat(),
        "schedule": {"state": schedule_state, "scheduled_now_count": len(scheduled) if shifts is not None else None, "shifts_today": shifts},
        "attendance": {"state": attendance_state, "recorded_people": len(recorded_people) if records is not None else None,
                       "physical_presence_verified": False, "records": records},
    }


def _read(db, user, prefix, path, header, projection):
    try:
        configuration = _configured(prefix, user.id, path)
        if not configuration or not _mapped(db, user):
            return None
        data = _fetch(*configuration, header)
        return projection(data)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, AttributeError, UnicodeError, OverflowError):
        return None


def pos_summary(db, user):
    return _read(db, user, "RECEPTION_POS_SUMMARY", "/api/kitchen/operations-summary", "X-POS-Reception-Key", _pos_projection)


def staffing(db, user):
    return _read(db, user, "RECEPTION_STAFFING", "/api/v1/integrations/reception/staffing", "X-Staff-Reception-Key", _staff_projection)
