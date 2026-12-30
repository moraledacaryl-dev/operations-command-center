"""Read a bounded, named-user-only list of existing Accounting mirror records."""
import json
import os
import re
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

import httpx

from ..clock import utc_now
from ..models import User
from .reception_source_identity import canonical_staff_id
from .reception_room_state_coverage import project_room_state

PATH = "/api/integrations/reception/booking-mirror-list"
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")


def _unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('Duplicate source field')
    return data


def _fetch(url: str, key: str):
    deadline = time.monotonic() + 2
    with httpx.Client(timeout=2.0, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", url, headers={"X-Reception-Booking-Key": key}) as response:
            response.raise_for_status()
            if (response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json"
                    or "no-store" not in response.headers.get("Cache-Control", "").lower()):
                raise ValueError("Wrong private source response")
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 131072 or time.monotonic() > deadline:
                    raise ValueError("Response too large")
            return json.loads(body, object_pairs_hook=_unique_fields)


def _time(value, now):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("Invalid evidence timestamp")
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp > now:
        raise ValueError("Invalid or future evidence timestamp")
    return stamp.astimezone(timezone.utc)


def _canonical_staff_link(db, user_id: int):
    return canonical_staff_id(db, user_id) is not None


def booking_mirror_list(db, user_id: int):
    if os.getenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_ENABLED") != "true":
        return None
    if os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED") != "true":
        return None
    ids = os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "").split(",")
    if any(not re.fullmatch(r"[1-9][0-9]{0,9}", item.strip()) for item in ids):
        return None
    staff_allowed = user_id in {int(item.strip()) for item in ids} and _canonical_staff_link(db, user_id)
    owner_id = os.getenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_OWNER_USER_ID", "").strip()
    owner_allowed = False
    if (os.getenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_OWNER_ENABLED") == "true"
            and re.fullmatch(r"[1-9][0-9]{0,9}", owner_id) and user_id == int(owner_id)):
        owner_allowed = db.query(User.id).filter(User.id == user_id, User.role == "owner",
                                                 User.is_active.is_(True)).scalar() == user_id
    if not (staff_allowed or owner_allowed):
        return None
    return _read_booking_mirror(include_room_state=True)


def _read_booking_mirror(*, include_room_state=False):
    """Server-internal, caller must establish its own named viewer grant."""
    property_id = os.getenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID", "").strip()
    if not re.fullmatch(r"[1-9][0-9]{0,19}", property_id):
        return None

    url = os.getenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_URL", "").strip()
    allowed_host = os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_HOST", "accounting.hiddenoasis.app").strip().lower()
    key = os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", "").strip()
    other_keys = {os.getenv(name, "").strip() for name in ("RECEPTION_ACCOUNTING_CASH_KEY",
                  "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY", "RECEPTION_POS_SUMMARY_KEY", "RECEPTION_STAFFING_KEY", "PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY")}
    if (not HOST.fullmatch(allowed_host) or len(key) < 32 or
            len(set(key)) < 12 or not re.fullmatch(r"[!-~]+", key) or key.casefold().startswith(("changeme", "replace", "placeholder")) or
            key in other_keys):
        return None
    try:
        parts = urlsplit(url)
        loopback = (parts.scheme == "http" and parts.hostname == "127.0.0.1" and parts.port == 8000)
        if (not loopback or parts.username is not None or
                parts.password is not None or parts.query or parts.fragment or parts.path != PATH):
            return None
        data = _fetch(url, key)
        now = utc_now()

        today = now.astimezone(ZoneInfo("Asia/Manila")).date().isoformat()
        if (not isinstance(data, dict) or data.get("coverage") != "partial_booking_mirror"
                or data.get("complete_manifest_verified") is not False or data.get("business_date") != today
                or data.get("property_id") != property_id):
            return None
        retrieved = _time(data["retrieved_at"], now)
        if (now - retrieved).total_seconds() > 60 or not isinstance(data["rows"], list) or len(data["rows"]) > 100:
            return None
        result = []
        for row in data["rows"]:
            if not isinstance(row, dict):
                return None
            sanitized = {}
            for field, limit in (("guest_name", 255), ("room_name", 100), ("unit_name", 100)):
                value = row[field]
                if value is not None and (not isinstance(value, str) or not value.isprintable() or len(value) > limit):
                    return None
                sanitized[field] = value
            for field in ("arrival", "departure"):
                value = row[field]
                if not isinstance(value, str) or datetime.strptime(value, "%Y-%m-%d").date().isoformat() != value:
                    return None
                sanitized[field] = value
            if not sanitized["arrival"] <= today <= sanitized["departure"] or sanitized["arrival"] >= sanitized["departure"]:
                return None
            expected = "arrival" if sanitized["arrival"] == today else "checkout" if sanitized["departure"] == today else "overnight"
            if row["schedule"] != expected:
                return None
            count = row["guest_count"]
            if count is not None and (type(count) is not int or not 0 <= count <= 200):
                return None
            balance = row["mirrored_balance_php"]
            if balance is not None and (not isinstance(balance, str) or not re.fullmatch(r"-?[0-9]{1,7}\.[0-9]{2}", balance)):
                return None
            sanitized.update(schedule=expected, guest_count=count, mirrored_balance_php=balance,
                             mirrored_at=_time(row["mirrored_at"], now).isoformat())
            if os.getenv("RECEPTION_ACCOUNTING_FOLIO_DETAILS_ENABLED") == "true":
                detail_fields = ("accounting_booking_ref", "accounting_status", "accounting_folio_balance_php")
                # Optional accounting details fail closed independently: an
                # invalid extension must never hide the verified booking list.
                if all(field in row for field in detail_fields):
                    ref, status, folio_balance = (row[field] for field in detail_fields)
                    if (isinstance(ref, str) and re.fullmatch(r"BOOK-[1-9][0-9]{0,15}", ref)
                            and status in (None, "confirmed", "checked_in", "checked_out")
                            and (folio_balance is None or (isinstance(folio_balance, str)
                                 and re.fullmatch(r"-?[0-9]{1,7}\.[0-9]{2}", folio_balance)))):
                        sanitized.update(accounting_booking_ref=ref, accounting_status=status,
                                         accounting_folio_balance_php=folio_balance)
                        # Only a canonical numeric provider ID may cross this
                        # already authorized private detail boundary. Never accept
                        # a remotely supplied URL or token.
                        booking_id = row.get('beds24_booking_id')
                        if isinstance(booking_id, str) and re.fullmatch(r'[1-9][0-9]{0,19}', booking_id):
                            sanitized['beds24_booking_id'] = booking_id
            result.append(sanitized)
        output = {"coverage": "partial_booking_mirror", "complete_manifest_verified": False, "business_date": today,
                  "fetched_at": now.isoformat(), "rows": result}
        if include_room_state:
            # Optional, strictly partial. Invalid/missing extension never hides
            # otherwise usable Reception bookings. Parent readers omit it.
            output["room_state_coverage"] = project_room_state(data.get("room_state_coverage"),
                property_id=property_id, business_date=today, retrieved_at=retrieved, now=now)
        return output
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, UnicodeError, OverflowError):
        return None
