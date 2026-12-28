"""Parent-only aggregate of original, independently submitted Security counts.

No call to the owner/staff authorization endpoints. Caller must already pass
the separate parent viewer grant. This uses the existing validated immutable
Security ledger; it never reads or exposes Reception, actors or payments.
"""
import os

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from ..pool_admission_models import PoolAdmissionWindow
from ..routers.pool_admissions import _ledger, _windows
from . import pool_admissions as pool
from .parent_resort_overview import PROPERTY

FIRST_ENTRIES = (*pool.CHARGEABLE, pool.Category.INCLUDED_GUEST, pool.Category.COMPLIMENTARY)


def submitted_security_count(db, now):
    if (os.getenv("PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED") != "true"
            or os.getenv("POOL_ADMISSIONS_ENABLED") != "true"
            or os.getenv("PARENT_RESORT_OVERVIEW_POOL_PROPERTY_ID") != PROPERTY):
        return None
    try:
        day = pool.utc(now).astimezone(pool.MANILA).date()
        windows = _windows(day)
        expected = {window.key: window for window in windows}
        if not expected or len(expected) != len(windows):
            return None
        rows = db.query(PoolAdmissionWindow).filter_by(business_date=day.isoformat()).limit(9).all()
        if len(rows) > len(expected) or any(row.key not in expected for row in rows):
            return None  # historical config change or unknown window
        submitted = 0
        totals = {category: 0 for category in pool.Category}
        latest_submit = None
        for row in rows:
            ledger = _ledger(db, expected[row.key], pool.Side.SECURITY, row)
            if any(pool.utc(event.at) > pool.utc(now) for event in ledger.events):
                return None
            if not ledger.submitted:
                continue  # never publish an open or unsubmitted guard count
            submitted += 1
            timestamp = next(pool.utc(event.at) for event in ledger.events if event.command.action == "submit")
            latest_submit = timestamp if latest_submit is None else max(latest_submit, timestamp)
            for category, count in ledger.totals(corrected=False).items():
                # Keep the original independent guard submission, not owner
                # review adjustments; the latter remain in the owner workspace.
                totals[category] += count
                pool.checked_int(totals[category], 0, pool.MAX_COUNT, "Invalid total.")
        if not submitted:
            return None
        first_entries = sum(totals[category] for category in FIRST_ENTRIES)
        chargeable = sum(totals[category] for category in pool.CHARGEABLE)
        pool.checked_int(first_entries, 0, pool.MAX_COUNT, "Invalid total.")
        return {
            "coverage": "security_submitted_windows", "property_id": PROPERTY,
            "business_date": day.isoformat(), "observed_at": pool.utc(now).isoformat(),
            "last_submitted_at": latest_submit.isoformat(),
            "submitted_windows": submitted, "expected_windows": len(windows),
            "complete": submitted == len(windows),
            "security_admissions": first_entries, "chargeable_admissions": chargeable,
            "security_adults": totals[pool.Category.ADULT],
            "security_kids": totals[pool.Category.CHILD],
            "security_other_chargeable": totals[pool.Category.OTHER_PAID],
            "security_included_guests": totals[pool.Category.INCLUDED_GUEST],
            "security_complimentary": totals[pool.Category.COMPLIMENTARY],
            "security_reentries": totals[pool.Category.REENTRY],
            "security_visitors": totals[pool.Category.VISITOR],
            "unclassified_entries": totals[pool.Category.UNKNOWN],
        }
    except SQLAlchemyError:
        # The viewer route is read-only. Do not continue an aborted read transaction.
        db.rollback()
        return None
    except (HTTPException, pool.RuleError, ValueError, TypeError, KeyError, StopIteration, OverflowError):
        return None
