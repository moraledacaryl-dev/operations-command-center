"""Separate, pending-only breakfast choice counts on the named Reception screen."""
import os
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit

import httpx

from .reception_status import _count, _counts, _fetch, _mapped, _source_time

POS_SUMMARY_PATH = "/api/kitchen/operations-summary"
BREAKFAST_PLANS_PATH = "/api/kitchen/operations-breakfast-plans"
DRINK_CHOICES = ("brewed_coffee", "sikwate")


def _configured(user_id):
    if os.getenv("RECEPTION_BREAKFAST_PLANS_ENABLED") != "true":
        return None
    ids = [s.strip() for s in os.getenv("RECEPTION_BREAKFAST_PLANS_USER_IDS", "").split(",")]
    if any(not i.isascii() or not i.isdecimal() or len(i) > 10 or int(i) < 1 for i in ids):
        return None
    if user_id not in {int(i) for i in ids}:
        return None
    # The POS endpoint explicitly shares the dedicated POS Reception read key.
    # Derive the breakfast path from the same exact, configured POS loopback
    # origin. Never let a different arbitrary URL receive the same credential.
    parts = urlsplit(os.getenv("RECEPTION_POS_SUMMARY_URL", "").strip())
    key = os.getenv("RECEPTION_POS_SUMMARY_KEY", "").strip()
    if (
        parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "::1"}
        or not parts.port or parts.path != POS_SUMMARY_PATH or parts.username or parts.password
        or parts.query or parts.fragment or len(key) < 32 or not key.isascii() or len(set(key)) < 12
    ):
        return None
    forbidden_keys = {
        os.getenv(name, "").strip() for name in (
            "RECEPTION_STAFFING_KEY", "RECEPTION_ACCOUNTING_CASH_KEY", "RECEPTION_ACCOUNTING_DRAWER_KEY",
            "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY",
            "PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY",
        )
    }
    if key in forbidden_keys:
        return None
    return urlunsplit((parts.scheme, parts.netloc, BREAKFAST_PLANS_PATH, "", "")), key


def _day_projection(row, service_date):
    if row.get("state") == "disabled":
        return {"state": "disabled", "service_date": service_date}
    if row.get("state") != "available":
        return {"state": "unavailable", "service_date": service_date}
    try:
        count = _count(row["pending_planned_slots"])
        drinks = _counts(row["drink_choices"], DRINK_CHOICES)
        if count != sum(drinks.values()):
            raise ValueError("Inconsistent choice counts")
        return {"state": "available", "service_date": service_date,
                "pending_planned_slots": count, "drink_choices": drinks}
    except (ValueError, TypeError, KeyError, AttributeError):
        return {"state": "unavailable", "service_date": service_date}


def _projection(data):
    observed, day = _source_time(data)
    if data.get("scope") != "eligible_unreserved_planned_slots_only":
        raise ValueError("Not the pending-choice source")
    expected = (day.isoformat(), (day + timedelta(days=1)).isoformat())
    rows = data.get("days")
    if not isinstance(rows, list) or len(rows) != 2:
        raise ValueError("Unexpected service days")
    by_date = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("service_date") not in expected:
            raise ValueError("Unexpected service day")
        if row["service_date"] in by_date:
            raise ValueError("Duplicate service day")
        by_date[row["service_date"]] = row
    return {"business_date": day.isoformat(), "observed_at": observed.isoformat(),
            "scope": "eligible_unreserved_planned_slots_only",
            "days": [_day_projection(by_date[d], d) for d in expected]}


def pending_breakfast(db, user):
    try:
        configuration = _configured(user.id)
        if not configuration or not _mapped(db, user):
            return None
        return _projection(_fetch(*configuration, "X-POS-Reception-Key"))
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, AttributeError, UnicodeError, OverflowError):
        return None
