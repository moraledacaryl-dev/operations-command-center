"""Read-only Operations snapshot for the Reception workspace."""
import os
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import models
from ..authorization_policy import scope_query
from ..clock import as_utc, utc_now
from ..database import get_db
from ..integration_models import AccountingRoomBooking
from ..services.accounting_room_workflow import ACTIVE
from ..services.reception_accounting import cash_snapshot, drawer_summary
from ..services.reception_booking_source import booking_source_evidence
from ..services.reception_booking_mirror_list import booking_mirror_list
from ..services.reception_breakfast_pending import pending_breakfast
from ..services.reception_status import pos_summary, staffing
from ..services.reception_booking_schedule import booking_schedule_snapshot
from ..services import reception_work_sessions as work_sessions
from ..services import reception_physical_cash as physical_cash
from .api import require_user
from .delivery_receiver_grants import current_receiver
from .housekeeping import _frontdesk, list_turnovers
from .my_work import PROPERTY_TIMEZONE, active_personal_tasks

router = APIRouter(prefix="/api")
BOOKING_UPDATE_WINDOW = timedelta(hours=24)


def booking_updates(db: Session, now):
    """The change feed has no heartbeat or completeness signal."""
    # The legacy mirror has no property ID. Never assign aggregate reports
    # from multiple properties to the owner-approved property.
    if (os.getenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED") == "true" or
            os.getenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_ENABLED") == "true"):
        return {"last_update_at": None, "stale": False, "arrivals": None,
                "checkouts": None, "property_scope_only": True}
    bookings = db.query(AccountingRoomBooking).filter(AccountingRoomBooking.origin.in_(("beds24", "accounting")))
    last = bookings.with_entities(func.max(AccountingRoomBooking.reported_at)).scalar()
    day = now.astimezone(PROPERTY_TIMEZONE).date().isoformat()
    counts = None
    # Future-dated reports cannot establish freshness.
    if last and now - BOOKING_UPDATE_WINDOW <= as_utc(last) <= now:
        relevant = bookings.filter(
            AccountingRoomBooking.reported_at >= now - BOOKING_UPDATE_WINDOW,
            AccountingRoomBooking.status.in_(ACTIVE),
            or_(AccountingRoomBooking.check_in == day, AccountingRoomBooking.check_out == day),
        ).with_entities(AccountingRoomBooking.check_in, AccountingRoomBooking.check_out).all()
        counts = {
            "arrivals": sum(arrival == day for arrival, _ in relevant) or None,
            "checkouts": sum(checkout == day for _, checkout in relevant) or None,
        }
    return {
        "last_update_at": as_utc(last) if last and as_utc(last) <= now else None,
        "stale": bool(last and counts is None),
        "arrivals": counts["arrivals"] if counts else None,
        "checkouts": counts["checkouts"] if counts else None,
    }


@router.get("/reception")
def reception(user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    if not _frontdesk(db, user):
        raise HTTPException(403, "Reception access requires Front Desk or manager access")
    now = utc_now()
    day = now.astimezone(PROPERTY_TIMEZONE).date()
    front_desk_id = db.query(models.Department.id).filter_by(name="Front Desk").scalar()

    today = now.astimezone(PROPERTY_TIMEZONE).replace(hour=0, minute=0, second=0, microsecond=0)
    tasks = active_personal_tasks(db, user).filter(
        models.Task.due_date >= today,
        models.Task.due_date < today + timedelta(days=1),
        func.lower(models.Task.status).not_in(("review", "waiting", "blocked")),
    ).order_by(models.Task.due_date, models.Task.id).limit(3).all()
    handover = scope_query(db, user, models.ShiftNote, db.query(models.ShiftNote)).filter(
        models.ShiftNote.department_id == front_desk_id,
        models.ShiftNote.hidden_from_active.is_(False),
        models.ShiftNote.status != "Done",
    ).order_by(models.ShiftNote.created_at.desc(), models.ShiftNote.id.desc()).first() if front_desk_id else None

    try:
        turnover_rows = list_turnovers(service_date=day.isoformat(), user=user, db=db)["rooms"]
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        turnover_rows = []
    housekeeping = {"needs_cleaning": 0, "cleaning": 0, "for_inspection": 0, "cleared": 0}
    status_keys = {"Needs cleaning": "needs_cleaning", "Needs rework": "needs_cleaning", "Cleaning": "cleaning",
                   "For inspection": "for_inspection", "Cleared": "cleared"}
    for room in turnover_rows:
        key = "needs_cleaning" if room.get("needs_another_clean") else status_keys.get(room["status"])
        if key and (key != "cleared" or (room.get("inspected_at") and room.get("vacated_confirmed"))):
            housekeeping[key] += 1

    try:
        current_receiver(db, user)
        can_receive = True
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        can_receive = False

    drawer = drawer_summary(db, user)
    schedule = booking_schedule_snapshot(db, user.id)
    current_work_session = work_sessions.snapshot(db, user)
    return {
        "employee": {"id": user.id, "name": user.name, "role": user.role},
        "read_at": now,
        "front_desk_id": front_desk_id,
        "bookings": booking_updates(db, now),
        "booking_schedule": schedule,
        "booking_mirror_list": booking_mirror_list(db, user.id),
        "booking_source_evidence": booking_source_evidence(db, user.id) if schedule is None else None,
        "accounting_cash": cash_snapshot(db, user) if drawer is None else None,
        "accounting_drawer_summary": drawer,
        "pos_summary": pos_summary(db, user),
        "pending_breakfast": pending_breakfast(db, user),
        "staffing": staffing(db, user),
        "work_session": current_work_session,
        "physical_cash": physical_cash.snapshot(db, user, current_work_session),
        "physical_cash_review_available": user.role == "owner" and (physical_cash.configuration() is not None or
            db.query(models.ReceptionCashObservation.id).first() is not None),
        "housekeeping": housekeeping if turnover_rows else None,
        "tasks": [{"id": task.id, "title": task.title} for task in tasks],
        "handover": {"id": handover.id, "title": handover.title, "created_at": handover.created_at} if handover else None,
        "can_receive": can_receive,
    }


@router.post("/reception/work-session/start")
def start_work_session(payload: work_sessions.StartSession, user: models.User = Depends(require_user),
                       db: Session = Depends(get_db)):
    return work_sessions.start(db, user, payload)


@router.post("/reception/work-session/{session_id}/end")
def end_work_session(session_id: int, payload: work_sessions.EndSession,
                     user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    return work_sessions.end(db, user, session_id, payload)

@router.post("/reception/work-session/{session_id}/cash-observations")
def observe_physical_cash(session_id: int, payload: physical_cash.ObserveCash,
                          user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    return physical_cash.record(db, user, session_id, payload)


@router.get("/reception/cash-observations/review")
def review_physical_cash(before_id: int | None = Query(default=None, gt=0),
                         user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    return physical_cash.owner_review(db, user, before_id)
