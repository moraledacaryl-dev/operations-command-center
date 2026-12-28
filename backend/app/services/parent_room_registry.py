"""Protected same-host room master aggregate receiver; no browser source."""
import json
import os
import re
import time

import httpx

from .parent_resort_overview import PROPERTY

URL = "http://127.0.0.1:8000/api/integrations/reception/parent-room-registry"


def _fetch(key):
    deadline = time.monotonic() + 2
    with httpx.Client(timeout=2, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", URL, headers={"X-Parent-Room-Registry-Key": key}) as response:
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 65536 or time.monotonic() > deadline:
                    raise ValueError("Room registry response unavailable")
            return json.loads(body)


def parent_room_registry():
    if (os.getenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_ENABLED") != "true"
            or os.getenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_PROPERTY_ID") != PROPERTY):
        return None
    key = os.getenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_KEY", "").strip()
    other_keys = {os.getenv(name, "").strip() for name in (
        "SESSION_SECRET", "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", "RECEPTION_ACCOUNTING_CASH_KEY",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY", "RECEPTION_POS_SUMMARY_KEY", "RECEPTION_STAFFING_KEY",
        "POOL_ADMISSION_RECEIPT_SOURCE_KEY", "RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY", "ACCOUNTING_POOL_RECEIPTS_KEY",
        "PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY",
    )}
    if (len(key) < 32 or len(set(key)) < 12 or not re.fullmatch(r"[!-~]+", key)
            or key.casefold().startswith(("changeme", "replace", "placeholder")) or key in other_keys):
        return None
    try:
        return _fetch(key)
    except (httpx.HTTPError, ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        return None
