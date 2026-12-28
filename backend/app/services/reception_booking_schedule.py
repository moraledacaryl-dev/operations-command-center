"""Default-off receiver of validated, scheduled Beds24 booking-group counts."""
import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from ..clock import utc_now
from ..routers.my_work import PROPERTY_TIMEZONE
from .reception_booking_source import HOST, _canonical_staff_link

PATH = "/api/integrations/reception/booking-schedule"
COUNT_FIELDS = ("scheduled_arrival_booking_groups", "scheduled_checkout_booking_groups",
                "scheduled_overnight_booking_groups")
ACTUAL_FIELDS = ("actual_arrival_booking_groups", "actual_checkout_booking_groups", "actual_in_house_guest_count")


def _fetch(url: str, key: str):
    # Keep this optional panel from stalling all Reception functions. A slow
    # source remains unavailable; live rollout needs measured latency/throttling.
    deadline = time.monotonic() + 3.0
    with httpx.Client(timeout=3.0, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", url, headers={"X-Reception-Schedule-Key": key}) as response:
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 4096 or time.monotonic() > deadline:
                    raise ValueError("Response too large or late")
            if time.monotonic() > deadline:
                raise ValueError("Response too late")
            return json.loads(body)


def _time(value, now):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("Invalid source read timestamp")
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp > now:
        raise ValueError("Invalid or future source read timestamp")
    return stamp.astimezone(timezone.utc)


def booking_schedule_snapshot(db, user_id: int):
    if os.getenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_ENABLED") != "true":
        return None
    ids = os.getenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_USER_IDS", "").split(",")
    if any(not re.fullmatch(r"[1-9][0-9]{0,9}", item.strip()) for item in ids):
        return None
    if user_id not in {int(item.strip()) for item in ids} or not _canonical_staff_link(db, user_id):
        return None
    property_id = os.getenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_PROPERTY_ID", "").strip()
    url = os.getenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_URL", "").strip()
    host = os.getenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_HOST", "accounting.hiddenoasis.app").strip().lower()
    key = os.getenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY", "").strip()
    other_keys = {os.getenv(name, "").strip() for name in (
        "RECEPTION_ACCOUNTING_CASH_KEY", "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY",
        "RECEPTION_POS_SUMMARY_KEY", "RECEPTION_STAFFING_KEY", "PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY")}
    if (not re.fullmatch(r"[1-9][0-9]{0,18}", property_id) or int(property_id) > 2**63-1
            or not HOST.fullmatch(host) or len(key) < 32 or not re.fullmatch(r"[!-~]+", key)
            or key.casefold().startswith(("changeme", "replace", "placeholder")) or key in other_keys):
        return None
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.hostname != host or parts.username is not None
                or parts.password is not None or parts.port not in (None, 443)
                or parts.query or parts.fragment or parts.path != PATH):
            return None
        data = _fetch(url, key)
        now = utc_now()
        day = now.astimezone(PROPERTY_TIMEZONE).date().isoformat()
        if (not isinstance(data, dict) or data.get("coverage") != "validated_paginated_scheduled_booking_groups"
                or data.get("business_date") != day or data.get("timezone") != "Asia/Manila"
                or type(data.get("property_scope_id")) is not int or data["property_scope_id"] != int(property_id)
                or any(type(data.get(name)) is not int or not 0 <= data[name] <= 1200 for name in COUNT_FIELDS)
                or any(name not in data or data[name] is not None for name in ACTUAL_FIELDS)):
            return None
        started = _time(data["source_read_started_at"], now)
        finished = _time(data["source_read_finished_at"], now)
        if (started > finished or (finished - started).total_seconds() > 30
                or (now - finished).total_seconds() > 60
                or started.astimezone(PROPERTY_TIMEZONE).date().isoformat() != day
                or finished.astimezone(PROPERTY_TIMEZONE).date().isoformat() != day):
            return None
        # Strip property ID, credentials, and any unrecognized upstream fields
        # before the authenticated Reception snapshot reaches the staff browser.
        return {
            "coverage": "validated_paginated_scheduled_booking_groups",
            "business_date": day, "timezone": "Asia/Manila",
            "source_read_started_at": started.isoformat(), "source_read_finished_at": finished.isoformat(),
            "fetched_at": now.isoformat(), **{name: data[name] for name in COUNT_FIELDS},
            **{name: None for name in ACTUAL_FIELDS},
        }
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
        return None
