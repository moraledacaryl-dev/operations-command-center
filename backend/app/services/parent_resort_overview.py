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
INTRADAY = "reported_pool_receipts"
ZONE = ZoneInfo("Asia/Manila")
MAX_AGE = timedelta(minutes=2)
ROLE = "resort_viewer"


def approved_parent_ids(*, env=None):
    env = os.environ if env is None else env
    ids = env.get("PARENT_RESORT_OVERVIEW_USER_IDS", "").split(",")
    if not ids or any(not re.fullmatch(r"[1-9][0-9]{0,9}", item.strip()) for item in ids):
        return set()
    return {int(item.strip()) for item in ids}


def parent_overview_allowed(user, *, env=None):
    """An additional gate, not a substitute for isolated role/API authorization."""
    env = os.environ if env is None else env
    if env.get("PARENT_RESORT_OVERVIEW_ENABLED") != "true":
        return False
    approved = approved_parent_ids(env=env)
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



def _reported_in_house(source, now):
    """Known linked mirror cohort using Accounting's guest-movement list rule.

    This is not Accounting's checked-in summary or actual physical occupancy.
    The mirror is date-bounded/partial, so only explicitly verified eligible
    booking groups can contribute; absent status and zero are not completeness.
    """
    if (not isinstance(source, dict) or source.get("coverage") != "partial_booking_mirror"
            or source.get("complete_manifest_verified") is not False
            or source.get("business_date") != now.astimezone(ZONE).date().isoformat()):
        return _empty()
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
    seen, count = set(), 0
    for row in rows:
        ref, status = row.get("accounting_booking_ref"), row.get("accounting_status")
        if not isinstance(ref, str) or not re.fullmatch(r"BOOK-[1-9][0-9]{0,15}", ref):
            continue  # no verified local group identity
        if ref in seen:
            return _empty()  # ambiguous duplicate source identity
        seen.add(ref)
        if status == "checked_in" or (status == "confirmed" and row["schedule"] in {"arrival", "overnight"}):
            count += 1
    return {"state": "reported" if count else "unavailable",
            "value": count or None, "observed_at": stamp.isoformat()}


def _security_projection(source, now):
    """Submitted window count can be reported without claiming a full day."""
    fallback = {"admissions": _measure(source, "security_admissions", "complete_security_admissions", now),
                "chargeable": _empty(), "unclassified": _empty(), "window_coverage": None,
                "security_categories": None}
    if not isinstance(source, dict) or source.get("coverage") != "security_submitted_windows":
        return fallback
    observed = _stamp(source.get("observed_at"), now)
    submitted_at = _stamp(source.get("last_submitted_at"), now)
    submitted, expected = source.get("submitted_windows"), source.get("expected_windows")
    if (not observed or not submitted_at or submitted_at > observed
            or source.get("property_id") != PROPERTY
            or source.get("business_date") != now.astimezone(ZONE).date().isoformat()
            or type(submitted) is not int or type(expected) is not int
            or not 1 <= submitted <= expected <= 8
            or source.get("complete") is not (submitted == expected)):
        return fallback
    if now - observed > MAX_AGE or observed.astimezone(ZONE).date() != now.astimezone(ZONE).date():
        fallback["admissions"] = _empty("stale", observed.isoformat())
        return fallback
    count = source.get("security_admissions")
    chargeable = source.get("chargeable_admissions")
    fields = {"adults": "security_adults", "kids": "security_kids",
              "other_chargeable": "security_other_chargeable", "included_guests": "security_included_guests",
              "complimentary": "security_complimentary", "reentries": "security_reentries",
              "visitors": "security_visitors", "unclassified": "unclassified_entries"}
    categories = {key: source.get(field) for key, field in fields.items()}
    if (any(type(value) is not int or not 0 <= value <= 100_000
            for value in (count, chargeable, *categories.values()))
            or chargeable != categories["adults"] + categories["kids"] + categories["other_chargeable"]
            or count != chargeable + categories["included_guests"] + categories["complimentary"]):
        return fallback
    def reported(value):
        return {"state": "reported", "value": value, "observed_at": observed.isoformat()}
    return {"admissions": reported(count), "chargeable": reported(chargeable),
            "unclassified": reported(categories["unclassified"]),
            "security_categories": {key: reported(value) for key, value in categories.items()},
            "window_coverage": {"submitted": submitted, "expected": expected,
                                "complete": submitted == expected,
                                "last_submitted_at": submitted_at.isoformat()}}



def _registry_projection(source, now):
    if (not isinstance(source, dict) or source.get("property_id") != PROPERTY
            or source.get("business_date") != now.astimezone(ZONE).date().isoformat()
            or source.get("coverage") not in {"verified_mapped_room_subset", "complete_verified_room_registry"}):
        return None
    stamp = _stamp(source.get("observed_at"), now)
    proof = _stamp(source.get("catalog_verified_at"), now)
    count = source.get("physical_room_count")
    if not stamp or not proof or proof > stamp or type(count) is not int or not 1 <= count <= 512:
        return None
    if (now - stamp > MAX_AGE or now - proof >= timedelta(hours=24)
            or stamp.astimezone(ZONE).date() != now.astimezone(ZONE).date()):
        return {"mapped": _empty("stale", proof.isoformat()), "complete": False,
                "names": None, "catalog_verified_at": proof.isoformat()}
    names = source.get("room_names")
    if names is not None and (not isinstance(names, list) or len(names) != count
            or any(not isinstance(name, str) or not name or len(name) > 100
                   or not name.isprintable() or name.strip() != name for name in names)
            or len({name.casefold() for name in names}) != count):
        return None
    booked = source.get("booked_rooms")
    booked_metric, booked_names = _empty(), None
    if isinstance(booked, dict) and booked.get("coverage") == "reported_booked_physical_subset":
        booked_count, labels = booked.get("count"), booked.get("names")
        mirrored = _stamp(booked.get("oldest_mirrored_at"), now)
        if (type(booked_count) is int and 1 <= booked_count <= count and mirrored and mirrored <= stamp
                and now - mirrored < timedelta(hours=24)
                and (labels is None or (names is not None and isinstance(labels, list)
                    and len(labels) == booked_count and all(isinstance(label, str) and label in names for label in labels)
                    and len(set(labels)) == booked_count))):
            booked_metric = {"state": "reported", "value": booked_count, "observed_at": mirrored.isoformat()}
            booked_names = labels

    elif isinstance(booked, dict) and booked.get("coverage") == "verified_booked_physical_rooms":
        verified_at = _stamp(booked.get("verified_at"), now)
        booked_count, labels, state = booked.get("count"), booked.get("names"), booked.get("state")
        if (source["coverage"] == "complete_verified_room_registry" and names is not None
                and verified_at and verified_at <= stamp
                and verified_at.astimezone(ZONE).date() == now.astimezone(ZONE).date()
                and state in ("verified", "stale")
                and type(booked_count) is int and 0 <= booked_count <= count
                and isinstance(labels, list) and len(labels) == booked_count
                and all(isinstance(label, str) and label in names for label in labels)
                and len({label.casefold() for label in labels}) == booked_count):
            if state == "stale" or now - verified_at >= timedelta(minutes=10):
                booked_metric = _empty("stale", verified_at.isoformat())
            else:
                booked_metric = {"state": "verified", "value": booked_count, "observed_at": verified_at.isoformat()}
                booked_names = labels
    return {"mapped": {"state": "verified", "value": count, "observed_at": stamp.isoformat()},
            "booked": booked_metric, "booked_names": booked_names,
            "complete": source["coverage"] == "complete_verified_room_registry",
            "names": names, "catalog_verified_at": proof.isoformat()}


def _chiller_tender_projection(source, now):
    """Preserve receipt-matched tender identity; missing evidence is not zero."""
    coverage = "matched_chiller_ledger_receipts"
    groups = source.get("matched_tenders")
    if not isinstance(groups, dict) or groups.keys() != {"cash", "gcash"}:
        return None
    count, cents = 0, 0
    result = {}
    for method, group in groups.items():
        if group is None:
            result[method] = {"sales": _empty(), "matched_receipts": _empty()}
            continue
        if (not isinstance(group, dict) or group.keys() != {"receipt_count", "ledger_net_centavos"}
                or type(group["receipt_count"]) is not int or not 0 < group["receipt_count"] <= 1000
                or type(group["ledger_net_centavos"]) is not int
                or not 0 <= group["ledger_net_centavos"] <= 100_000_000_000):
            return None
        count += group["receipt_count"]
        cents += group["ledger_net_centavos"]
        scoped = {**source, **group}
        result[method] = {"sales": _money(scoped, "ledger_net_centavos", coverage, now),
                          "matched_receipts": _measure(scoped, "receipt_count", coverage, now, maximum=1000)}
    if (not 0 < count <= 1000 or cents > 100_000_000_000
            or type(source.get("matched_receipt_count")) is not int
            or type(source.get("matched_ledger_centavos")) is not int
            or source["matched_receipt_count"] != count or source["matched_ledger_centavos"] != cents):
        return None
    return result


def overview_projection(*, now, mirror=None, room_units=None, actual_rooms=None, room_registry=None,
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
    intraday = isinstance(pool_payment, dict) and pool_payment.get("coverage") == INTRADAY
    coverage = INTRADAY if intraday else "complete_pool_receipt_evidence"
    pending = _measure(pool_payment, "pending_receipt_count", coverage, now)
    if intraday and pending["value"] is not None:
        pending["state"] = "reported"
    # Submitted includes verified; the two columns are not additive.
    # Keep optional bank/other distinct; no inferred payment-method mapping.
    for method in ("cash", "gcash", "bank", "other"):
        submitted = _money(pool_payment, f"{method}_submitted_centavos",
                           coverage, now)
        verified = _money(pool_payment, f"{method}_verified_centavos",
                          coverage, now)
        if (verified["value"] is not None and (submitted["value"] is None
                or verified["value"] > submitted["value"])):
            submitted, verified = _empty(), _empty()
        # Optional exact typed receipt quantities. Absence is not zero, and
        # verified adults/kids are a subset of the submitted quantities for
        # that method. Never infer quantities from pesos or prices.
        ages = {}
        for age in ("adults", "kids"):
            provisional = (_measure(pool_payment, f"{method}_submitted_{age}",
                                    coverage, now)
                           if submitted["value"] is not None else _empty())
            confirmed = (_measure(pool_payment, f"{method}_verified_{age}",
                                  coverage, now)
                         if verified["value"] is not None else _empty())
            if (confirmed["value"] is not None and (provisional["value"] is None
                    or confirmed["value"] > provisional["value"])):
                provisional, confirmed = _empty(), _empty()
            ages[f"submitted_{age}"], ages[f"verified_{age}"] = provisional, confirmed
        if intraday:
            for metric in (submitted, ages["submitted_adults"], ages["submitted_kids"]):
                if metric["value"] is not None:
                    metric["state"] = "reported"
        pool_methods[method] = {"submitted": submitted, "verified": verified, "admissions": ages}
    registry = _registry_projection(room_registry, now)
    total = registry["mapped"] if registry and registry["complete"] else _measure(room_units, "physical_room_count", "verified_physical_room_registry", now)
    matched_chiller = isinstance(chiller, dict) and chiller.get("coverage") == "matched_chiller_ledger_receipts"
    chiller_sales = (_money(chiller, "matched_ledger_centavos", "matched_chiller_ledger_receipts", now)
                     if matched_chiller else _money(chiller, "confirmed_sales_centavos", "complete_chiller_sales", now))
    chiller_receipts = _measure(chiller, "matched_receipt_count", "matched_chiller_ledger_receipts", now, maximum=1000)
    chiller_tenders = _chiller_tender_projection(chiller, now) if matched_chiller else None
    if matched_chiller and (chiller_tenders is None or (chiller_sales["value"] is not None
            and (chiller_receipts["value"] is None or chiller_receipts["value"] < 1))):
        chiller_sales, chiller_receipts, chiller_tenders = _empty(), _empty(), None
    manual_ice_cream = isinstance(ice_cream, dict) and ice_cream.get("coverage") == "reviewed_ice_cream_manual_cash_receipts"
    ice_cream_cash = (_money(ice_cream, "recorded_cash_centavos", "reviewed_ice_cream_manual_cash_receipts", now)
                      if manual_ice_cream else _money(ice_cream, "confirmed_sales_centavos", "complete_ice_cream_sales", now))
    reviewed_ice_cream = _measure(ice_cream, "receipt_count", "reviewed_ice_cream_manual_cash_receipts", now, maximum=1000)
    if manual_ice_cream and ice_cream_cash["value"] is not None and (
            reviewed_ice_cream["value"] is None or not 0 < reviewed_ice_cream["value"] <= ice_cream_cash["value"]):
        ice_cream_cash, reviewed_ice_cream = _empty(), _empty()
    return {
        "business_date": now.astimezone(ZONE).date().isoformat(),
        "rooms": {
            "total": total,
            "registry": registry,
            "available": _empty(),  # no complete booking and blocked-room manifest yet
            "occupied": _measure(actual_rooms, "occupied_room_count", "verified_actual_room_state", now),
            "arrivals": _measure(actual_rooms, "confirmed_arrivals", "verified_actual_room_state", now),
            "departures": _measure(actual_rooms, "confirmed_departures", "verified_actual_room_state", now),
            "reported_in_house": _reported_in_house(mirror, now),
            "reported_arrivals": _reported(mirror, "arrival", now),
            "reported_departures": _reported(mirror, "checkout", now),
        },
        "pool": {
            **_security_projection(pool_count, now),
            "payments": pool_methods,
            "pending": pending,
            **({"bank_included": True} if isinstance(pool_payment, dict) and pool_payment.get("bank_included") is True
               else {}),
        },
        "chiller": {
            "sales": chiller_sales,
            "pending": _measure(chiller, "pending_sale_count", "complete_chiller_sales", now),
            "receipt_match_only": matched_chiller,
            "matched_receipts": chiller_receipts,
            "matched_tenders": chiller_tenders,
        },
        "ice_cream": {
            "sales": ice_cream_cash,
            "pending": _measure(ice_cream, "pending_sale_count", "complete_ice_cream_sales", now),
            "manual_cash_only": manual_ice_cream,
            "reviewed_receipts": reviewed_ice_cream,
        },
    }
