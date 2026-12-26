"""Default-off read-only Reception views with separate named-user scopes."""
import json
import os
import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from ..clock import utc_now
from ..integration_models import ExternalUserIdentity
from ..routers.my_work import PROPERTY_TIMEZONE
from ..security import _is_placeholder

# Accounting persists NUMERIC(20, 4); the summary contract fixes four decimals.
AMOUNT = re.compile(r"-?[0-9]{1,16}\.[0-9]{4}\Z")
HOST = re.compile(r"(?=.{1,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\Z")
STATES = {"missing", "open", "counted", "reviewed", "discrepancy_flagged",
          "reversed", "closed", "ambiguous", "unavailable"}
CASH_FIELDS = ("opening_ledger", "counted_cash", "variance")
DRAWER_FIELDS = ("opening_ledger", "money_in", "money_out", "transfer_in",
                 "transfer_out", "expected_cash")


def _fetch(url: str, key: str):
    with httpx.Client(timeout=3.0, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", url, headers={"X-Reception-Cash-Key": key}) as response:
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 16384:
                    raise ValueError("Response too large")
            return json.loads(body)


def _authorized_source(user_id: int, prefix: str, path: str):
    if os.getenv(f"{prefix}_ENABLED") != "true":
        return None
    ids = [item.strip() for item in os.getenv(f"{prefix}_USER_IDS", "").split(",")]
    if any(not item.isascii() or not item.isdecimal() or len(item) > 10 or
           not 1 <= int(item) <= 2_147_483_647 for item in ids):
        return None
    if user_id not in {int(item) for item in ids}:
        return None
    url = os.getenv(f"{prefix}_URL", "").strip()
    key = os.getenv("RECEPTION_ACCOUNTING_CASH_KEY", "").strip()
    trusted_hosts = {host.strip().lower() for host in os.getenv(
        "RECEPTION_ACCOUNTING_TRUSTED_HOSTS", "accounting.hiddenoasis.app").split(",")}
    other_keys = {os.getenv(name, "").strip() for name in (
        "SESSION_SECRET", "INTEGRATION_API_KEY", "ACCOUNTING_STAFF_PURCHASE_KEY",
        "INVENTORY_STOCK_REQUEST_ROSTER_KEY", "OPERATIONS_STOCK_REQUEST_COMMAND_KEY",
        "ROOM_USAGE_COMMAND_KEY", "OPERATIONS_DELIVERY_COMMAND_KEY",
        "INVENTORY_DELIVERY_ROSTER_KEY", "INVENTORY_STAFF_PURCHASE_REVIEW_KEY",
        "RECEPTION_POS_SUMMARY_KEY", "RECEPTION_STAFFING_KEY", "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY",
    )}
    try:
        source_keys = json.loads(os.getenv("INTEGRATION_API_KEYS_JSON", "").strip() or "{}")
        if not isinstance(source_keys, dict):
            return None
        other_keys.update(v.strip() for v in source_keys.values() if isinstance(v, str))
    except (ValueError, TypeError):
        return None
    if not trusted_hosts or any(not HOST.fullmatch(host) for host in trusted_hosts):
        return None
    try:
        parts = urlsplit(url)
        if (not url.isascii() or not url.isprintable() or
                parts.scheme != "https" or parts.hostname not in trusted_hosts or
                parts.username or parts.password or parts.port not in (None, 443) or
                parts.query or parts.fragment or parts.path != path or
                len(key) < 32 or not key.isascii() or not key.isprintable() or
                _is_placeholder(key) or key in other_keys):
            return None
        return url, key
    except (ValueError, TypeError, UnicodeError):
        return None


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 80:
        raise ValueError("Invalid timestamp")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Missing timezone")
    return parsed.astimezone(timezone.utc)


def _validate_common(data, now):
    day = now.astimezone(PROPERTY_TIMEZONE).date().isoformat()
    if not isinstance(data, dict) or data.get("business_date") != day or data.get("currency") != "PHP":
        raise ValueError("Wrong business date or currency")
    retrieved = _timestamp(data["retrieved_at"])
    if not 0 <= (now - retrieved).total_seconds() <= 60:
        raise ValueError("Stale or future response")
    return day, retrieved


def _amount(data, name):
    raw = data.get(name)
    if not isinstance(raw, str) or not AMOUNT.fullmatch(raw):
        raise ValueError("Invalid decimal amount")
    return Decimal(raw)


def _closed_source_time(data, retrieved, day):
    updated = _timestamp(data["source_updated_at"])
    if updated > retrieved or updated.astimezone(PROPERTY_TIMEZONE).date().isoformat() != day:
        raise ValueError("Invalid reconciliation timestamp")
    return updated.isoformat()


def _mapped(db, user):
    if not getattr(user, "is_active", False):
        return False
    rows = db.query(ExternalUserIdentity.external_user_id).filter_by(
        user_id=user.id, source_app="hidden_oasis_staff_payroll", status="active"
    ).limit(2).all()
    if len(rows) != 1:
        return False
    staff_id = rows[0][0]
    return (isinstance(staff_id, str) and staff_id.isascii() and staff_id.isdecimal() and
            len(staff_id) <= 19 and 0 < int(staff_id) < 2**63)


def cash_snapshot(db, user):
    source = _authorized_source(user.id, "RECEPTION_ACCOUNTING_CASH",
                                "/api/integrations/reception/daily-cash")
    if not source or not _mapped(db, user):
        return None
    try:
        data = _fetch(*source)
        now = utc_now()
        day, retrieved = _validate_common(data, now)
        for name in CASH_FIELDS:
            _amount(data, name)
        if Decimal(data["counted_cash"]) < 0:
            return None
        _closed_source_time(data, retrieved, day)
        # Legacy response shape retained; no arbitrary upstream fields.
        return {"business_date": day, "currency": "PHP",
                **{name: data[name] for name in CASH_FIELDS}, "fetched_at": now.isoformat()}
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, UnicodeError):
        return None


def drawer_summary(db, user):
    """Read one cash drawer without implying sales, bank or online collections."""
    source = _authorized_source(user.id, "RECEPTION_ACCOUNTING_DRAWER_SUMMARY",
                                "/api/integrations/reception/daily-drawer-summary")
    if not source or not _mapped(db, user):
        return None
    try:
        data = _fetch(*source)
        now = utc_now()
        day, retrieved = _validate_common(data, now)
        opening, money_in, money_out, transfer_in, transfer_out, expected = (
            _amount(data, name) for name in DRAWER_FIELDS
        )
        if min(money_in, money_out, transfer_in, transfer_out) < 0:
            return None
        if opening + money_in - money_out + transfer_in - transfer_out != expected:
            return None
        state = data.get("reconciliation_status")
        if not isinstance(state, str) or state not in STATES:
            return None
        if state == "closed":
            counted, variance = _amount(data, "counted_cash"), _amount(data, "variance")
            if counted < 0 or counted - expected != variance:
                return None
            source_time = _closed_source_time(data, retrieved, day)
            counted_text, variance_text = data["counted_cash"], data["variance"]
        else:
            # Explicit nulls only: no implied count from a ledger value.
            if any(name not in data or data[name] is not None for name in
                   ("counted_cash", "variance", "source_updated_at")):
                return None
            source_time = counted_text = variance_text = None
        return {
            "business_date": day, "currency": "PHP",
            **{name: data[name] for name in DRAWER_FIELDS},
            "reconciliation_status": state, "counted_cash": counted_text, "variance": variance_text,
            "source_updated_at": source_time, "retrieved_at": retrieved.isoformat(), "fetched_at": now.isoformat(),
        }
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, UnicodeError):
        return None
