"""Restricted, read-only Accounting cash snapshot for an explicit user allowlist."""
import json
import os
import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from ..clock import utc_now
from ..routers.my_work import PROPERTY_TIMEZONE

AMOUNT = re.compile(r"-?[0-9]{1,12}(?:\.[0-9]{1,4})?\Z")
CURRENCY = re.compile(r"[A-Z]{3}\Z")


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


def cash_snapshot(user_id: int):
    if os.getenv("RECEPTION_ACCOUNTING_CASH_ENABLED") != "true":
        return None
    ids = os.getenv("RECEPTION_ACCOUNTING_CASH_USER_IDS", "").split(",")
    if not ids or any(not item.strip().isascii() or not item.strip().isdecimal() or len(item.strip()) > 10 or int(item.strip()) < 1 for item in ids):
        return None
    if user_id not in {int(item.strip()) for item in ids}:
        return None
    url = os.getenv("RECEPTION_ACCOUNTING_CASH_URL", "").strip()
    key = os.getenv("RECEPTION_ACCOUNTING_CASH_KEY", "").strip()
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password or
                parts.query or parts.fragment or not parts.path.endswith("/integrations/reception/daily-cash") or
                len(key) < 32 or not key.isascii()):
            return None
        data = _fetch(url, key)
        now = utc_now()
        if not isinstance(data, dict) or data.get("business_date") != now.astimezone(PROPERTY_TIMEZONE).date().isoformat():
            return None
        currency = data.get("currency")
        names = ("opening_ledger", "counted_cash", "variance")
        if not isinstance(currency, str) or not CURRENCY.fullmatch(currency):
            return None
        if any(not isinstance(data.get(name), str) or not AMOUNT.fullmatch(data[name]) for name in names):
            return None
        if Decimal(data["counted_cash"]) < 0:
            return None
        retrieved = datetime.fromisoformat(data["retrieved_at"])
        if retrieved.tzinfo is None or abs((now - retrieved.astimezone(timezone.utc)).total_seconds()) > 60:
            return None
        return {"business_date": data["business_date"], "currency": currency,
                **{name: data[name] for name in names}, "fetched_at": now.isoformat()}
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError, KeyError, UnicodeError):
        return None
