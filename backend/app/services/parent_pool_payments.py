"""Read the separately authorized Accounting aggregate for the private parent view."""
import json
import os
import re
import time

import httpx

from ..security import _is_placeholder
from .parent_resort_overview import PROPERTY, INTRADAY

URL = "http://127.0.0.1:8000/api/integrations/reception/parent-pool-payments"
COVERAGE = "complete_pool_receipt_evidence"


def _unique_fields(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate aggregate field")
    return data


def _fetch(key):
    deadline = time.monotonic() + 2
    with httpx.Client(timeout=2, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", URL, headers={"X-Parent-Pool-Payments-Key": key}) as response:
            response.raise_for_status()
            if response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                raise ValueError("Wrong aggregate content type")
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=4096):
                body.extend(chunk)
                if len(body) > 4096 or time.monotonic() > deadline:
                    raise ValueError("Aggregate response exceeded limits")
            return json.loads(body, object_pairs_hook=_unique_fields)


def _valid_report(totals):
    limits = {"receipt_count": 1000, "centavos": 10_000_000_000, "adults": 100_000, "children": 100_000}
    return (isinstance(totals, dict) and totals.keys() == limits.keys()
            and all(type(totals[k]) is int and 0 <= totals[k] <= maximum for k, maximum in limits.items())
            and 0 < totals["receipt_count"] <= min(totals["centavos"], totals["adults"] + totals["children"]))


def _reports(data, result, methods):
    count = pending = 0
    for method in methods:
        group = data[method]
        if not isinstance(group, dict) or group.keys() != {"submitted", "verified"}:
            return None
        reported, verified = group["submitted"], group["verified"]
        if reported is None and verified is None:
            continue
        if not _valid_report(reported):
            return None
        count += reported["receipt_count"]
        pending += reported["receipt_count"]
        if verified is not None:
            if not _valid_report(verified):
                return None
            # The remaining reports must themselves be possible receipts.
            remainder = {k: reported[k] - verified[k] for k in reported}
            if any(remainder.values()) and not _valid_report(remainder):
                return None
            pending -= verified["receipt_count"]
        for kind, totals in group.items():
            if totals is not None:
                for target, source in (("centavos", "centavos"), ("adults", "adults"), ("kids", "children")):
                    result[f"{method}_{kind}_{target}"] = totals[source]
    if not 0 < count <= 1000:
        return None
    return {**result, "pending_receipt_count": pending}


def _projection(data):
    fields = {"property_id", "business_date", "observed_at", "coverage", "currency"}
    include_bank = os.getenv("PARENT_RESORT_OVERVIEW_POOL_BANK_ENABLED") == "true"
    methods = ("cash", "gcash", "bank") if include_bank else ("cash", "gcash")
    if (not isinstance(data, dict) or data.keys() != fields | set(methods)
            or data["property_id"] != PROPERTY or data["currency"] != "PHP"):
        return None

    result = {field: data[field] for field in fields}
    if include_bank:
        result["bank_included"] = True
    if data["coverage"] == INTRADAY and os.getenv("PARENT_RESORT_OVERVIEW_POOL_INTRADAY_ENABLED") == "true":
        return _reports(data, result, methods)
    if data["coverage"] != COVERAGE:
        return None
    # A complete, independently reviewed register has no unresolved receipts.
    # Its recorded and verified columns cover the same evidence, never sums
    # to be added together. Unreviewed data does not enter this adapter.
    result["pending_receipt_count"] = 0
    for method in methods:
        totals = data[method]
        limits = {"centavos": 10_000_000_000, "adults": 100_000, "children": 100_000}
        if (not isinstance(totals, dict) or totals.keys() != limits.keys()
                or any(type(totals[field]) is not int or not 0 <= totals[field] <= maximum
                       for field, maximum in limits.items())):
            return None
        # A certified settled register has monetary receipts and admission
        # quantities together. Never display impossible zero-amount admissions.
        if bool(totals["centavos"]) != bool(totals["adults"] + totals["children"]):
            return None
        for target, source in (("centavos", "centavos"), ("adults", "adults"), ("kids", "children")):
            result[f"{method}_submitted_{target}"] = totals[source]
            result[f"{method}_verified_{target}"] = totals[source]
    return result


def parent_pool_payments():
    if (os.getenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_SOURCE_ENABLED") != "true"
            or os.getenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_PROPERTY_ID") != PROPERTY):
        return None
    key = os.getenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY", "").strip()
    other_keys = {os.getenv(name, "").strip() for name in (
        "SESSION_SECRET", "INTEGRATION_API_KEY", "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY",
        "RECEPTION_ACCOUNTING_CASH_KEY", "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY",
        "RECEPTION_POS_SUMMARY_KEY", "RECEPTION_STAFFING_KEY", "POOL_ADMISSION_RECEIPT_SOURCE_KEY",
        "RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY", "ACCOUNTING_POOL_RECEIPTS_KEY",
        "PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_KEY", "ACCOUNTING_STAFF_PURCHASE_KEY",
        "INVENTORY_STOCK_REQUEST_ROSTER_KEY", "OPERATIONS_STOCK_REQUEST_COMMAND_KEY",
        "ROOM_USAGE_COMMAND_KEY", "OPERATIONS_DELIVERY_COMMAND_KEY",
        "INVENTORY_DELIVERY_ROSTER_KEY", "INVENTORY_STAFF_PURCHASE_REVIEW_KEY",
    )}
    # The sibling Chiller and Ice Cream sources require separate keys.
    # Also reject future direct integration credentials rather than relying solely
    # on the older static enumeration.
    other_keys.update(value.strip() for name, value in os.environ.items()
                      if name != "PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY"
                      and name.endswith(("_KEY", "_SECRET", "_TOKEN", "_PASSWORD")))
    try:
        raw_keys = os.getenv("INTEGRATION_API_KEYS_JSON", "") or "{}"
        if len(raw_keys) > 32768:
            return None
        source_keys = json.loads(raw_keys, object_pairs_hook=_unique_fields)
        if not isinstance(source_keys, dict) or any(not isinstance(v, str) for v in source_keys.values()):
            return None
        other_keys.update(v.strip() for v in source_keys.values())
    except (ValueError, TypeError, RecursionError):
        return None
    if (not 32 <= len(key) <= 256 or len(set(key)) < 12 or not re.fullmatch(r"[!-~]+", key)
            or _is_placeholder(key) or key in other_keys):
        return None

    try:
        return _projection(_fetch(key))
    except (httpx.HTTPError, ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        return None
