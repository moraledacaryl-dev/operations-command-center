"""Default-off, isolated aggregate-only parent viewer endpoint."""
import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..clock import utc_now
from ..database import get_db
from ..services.parent_resort_overview import (PROPERTY, overview_projection, parent_viewer_is_isolated)
from ..services.reception_booking_mirror_list import _read_booking_mirror
from ..services.parent_pool_submissions import submitted_security_count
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


@router.get("/parent-resort-overview")
def parent_overview(user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    if not parent_viewer_is_isolated(db, user):
        raise HTTPException(status_code=403, detail="Resort overview access is not enabled.")
    # No user identifiers, booking rows/refs, balances, raw payment details or
    # payroll records cross this boundary. Payment and sales adapters remain
    # absent until exact independent coverage is certified.
    mirror = parent_room_mirror()
    now = utc_now()
    return overview_projection(now=now, mirror=mirror, pool_count=submitted_security_count(db, now))
