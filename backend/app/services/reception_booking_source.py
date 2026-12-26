"""Fail-closed, default-off receiver of Accounting's partial Beds24 evidence."""
import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from ..clock import utc_now
from ..integration_models import ExternalUserIdentity

PATH = "/api/integrations/reception/booking-source-evidence"
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
TIME_FIELDS = ("latest_linked_successful_mirror_at", "latest_mapped_error_attempt_at")


def _fetch(url: str, key: str):
    with httpx.Client(timeout=2.0, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", url, headers={"X-Reception-Booking-Key": key}) as response:
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 4096:
                    raise ValueError("Response too large")
            return json.loads(body)


def _time(value, now):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("Invalid evidence timestamp")
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp > now:
        raise ValueError("Invalid or future evidence timestamp")
    return stamp.astimezone(timezone.utc)


def _canonical_staff_link(db, user_id: int):
    links = db.query(ExternalUserIdentity.external_user_id).filter_by(
        user_id=user_id, source_app="hidden_oasis_staff_payroll", status="active",
    ).limit(2).all()
    if len(links) != 1:
        return False
    staff_id = links[0][0]
    return (isinstance(staff_id, str) and re.fullmatch(r"[1-9][0-9]{0,18}", staff_id) is not None
            and int(staff_id) <= 2**63-1)


def booking_source_evidence(db, user_id: int):
    if os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED") != "true":
        return None
    ids = os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "").split(",")
    if any(not re.fullmatch(r"[1-9][0-9]{0,9}", item.strip()) for item in ids):
        return None
    if user_id not in {int(item.strip()) for item in ids} or not _canonical_staff_link(db, user_id):
        return None

    url = os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL", "").strip()
    allowed_host = os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_HOST", "accounting.hiddenoasis.app").strip().lower()
    key = os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", "").strip()
    other_keys = {os.getenv(name, "").strip() for name in ("RECEPTION_ACCOUNTING_CASH_KEY",
                  "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY", "RECEPTION_POS_SUMMARY_KEY", "RECEPTION_STAFFING_KEY")}
    if (not HOST.fullmatch(allowed_host) or len(key) < 32 or
            not re.fullmatch(r"[!-~]+", key) or key.casefold().startswith(("changeme", "replace", "placeholder")) or
            key in other_keys):
        return None
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.hostname != allowed_host or parts.username is not None or
                parts.password is not None or parts.port not in (None, 443) or parts.query or parts.fragment or parts.path != PATH):
            return None
        data = _fetch(url, key)
        now = utc_now()
        if (not isinstance(data, dict) or data.get("coverage") != "partial_mirror_evidence"
                or data.get("complete_manifest_verified") is not False or "source_heartbeat_at" not in data
                or data["source_heartbeat_at"] is not None):
            return None
        retrieved = _time(data["retrieved_at"], now)
        if (now - retrieved).total_seconds() > 60:
            return None
        result = {
            "coverage": "partial_mirror_evidence", "complete_manifest_verified": False,
            "source_heartbeat_at": None, "fetched_at": now.isoformat(),
        }
        for name in TIME_FIELDS:
            value = data[name]
            result[name] = _time(value, now).isoformat() if value is not None else None
        return result
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, UnicodeError, OverflowError):
        return None
