"""Default-off, isolated aggregate-only parent viewer endpoint."""
import os

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..clock import utc_now
from ..database import get_db
from ..services.parent_resort_overview import (PROPERTY, overview_projection, parent_viewer_is_isolated)
from ..services.reception_booking_mirror_list import _read_booking_mirror
from ..services.parent_pool_payments import parent_pool_payments
from ..services.parent_chiller_receipts import parent_chiller_receipts
from ..services.parent_ice_cream_receipts import parent_ice_cream_receipts
from ..services.parent_pool_submissions import submitted_security_count
from ..services.parent_room_registry import parent_room_registry
from ..services.parent_view_history import record_open, owner_viewer_activity
from .api import require_user

router = APIRouter(prefix="/api")


def parent_room_mirror():
    # Existing approved server-only Accounting source, never impersonate a
    # member of Reception. New separate source flag also remains off.
    if (os.getenv("PARENT_RESORT_OVERVIEW_ROOM_SOURCE_ENABLED") != "true"
            or os.getenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_ENABLED") != "true"
            or os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED") != "true"
            or os.getenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID", "").strip() != PROPERTY):
        return None
    return _read_booking_mirror()


def configured_parent_sections():
    # Presentation only. Never derive presence from returned values: a source
    # deliberately enabled but stale/unavailable must remain visible.
    enabled = lambda name: os.getenv(name) == "true"
    return {"pool": enabled("PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED") or enabled("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_SOURCE_ENABLED"),
            "chiller": enabled("PARENT_RESORT_OVERVIEW_CHILLER_SOURCE_ENABLED"),
            "ice_cream": enabled("PARENT_RESORT_OVERVIEW_ICE_CREAM_SOURCE_ENABLED")}


@router.get("/parent-resort-overview")
def parent_overview(user: models.User = Depends(require_user), db: Session = Depends(get_db),
                    x_parent_overview_open: str | None = Header(None)):
    if not parent_viewer_is_isolated(db, user):
        raise HTTPException(status_code=403, detail="Resort overview access is not enabled.")
    # No user identifiers, booking rows/refs, balances, raw payment details or
    # payroll records cross this boundary. Accounting labels partial reports separately
    # from the certified register. Chiller and Ice Cream receive only their distinct receipt evidence.
    mirror = parent_room_mirror()
    registry = parent_room_registry()
    payment = parent_pool_payments()
    chiller = parent_chiller_receipts()
    ice_cream = parent_ice_cream_receipts()
    now = utc_now()
    result = overview_projection(now=now, mirror=mirror, room_registry=registry,
                                 pool_count=submitted_security_count(db, now), pool_payment=payment, chiller=chiller, ice_cream=ice_cream)
    result["sections"] = configured_parent_sections()
    if x_parent_overview_open == "true":
        record_open(db, user, now)
    return result


@router.get("/parent-resort-overview/owner/viewers")
def parent_viewer_activity(user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    if user.role != "owner" or not user.is_active:
        raise HTTPException(status_code=403, detail="Owner access required.")
    return {"viewers": owner_viewer_activity(db)}
