"""Named, idempotent operational shift checklist; never posts money or attendance."""
import os
from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import exists, func, insert, literal, select
from sqlalchemy.exc import IntegrityError

from .. import models
from .reception_source_identity import canonical_staff_id
from ..clock import utc_now
from ..routers.housekeeping import _frontdesk


class StartSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_employee_id: int = Field(gt=0, strict=True)
    request_id: UUID
    previous_session_id: int | None = Field(gt=0, strict=True)
    handover_reviewed: StrictBool
    priorities_reviewed: StrictBool


class EndSession(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_employee_id: int = Field(gt=0, strict=True)
    tasks_reviewed: StrictBool
    handover_reviewed: StrictBool
    handover_note: str = Field(default="", max_length=2000)


def enabled():
    return os.getenv("RECEPTION_WORK_SESSIONS_ENABLED") == "true"


def _present(session):
    return {
        "id": session.id,
        "started_at": session.started_at,
        "ended_at": session.ended_at,
        "staff_id_linked": session.staff_source_id is not None,
        "handover_recorded": session.handover_note_id is not None,
    }


def _active(db, user_id):
    return db.query(models.ReceptionWorkSession).filter_by(user_id=user_id, ended_at=None).one_or_none()


def _latest_id(db, user_id):
    return db.query(models.ReceptionWorkSession.id).filter_by(user_id=user_id).order_by(models.ReceptionWorkSession.id.desc()).limit(1).scalar()


def _unresolved_due_tasks(db, user, now):
    # Use the same named and permission-scoped personal task query as My Work;
    # include overdue and waiting/review tasks even when omitted from the
    # three-item dashboard preview. Tasks without a deadline are not assumed due.
    from ..routers.my_work import PROPERTY_TIMEZONE, active_personal_tasks
    tomorrow = now.astimezone(PROPERTY_TIMEZONE).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return active_personal_tasks(db, user).filter(models.Task.due_date < tomorrow).count()


def snapshot(db, user):
    if not enabled():
        return None
    latest = db.query(models.ReceptionWorkSession).filter_by(user_id=user.id).order_by(
        models.ReceptionWorkSession.id.desc()).first()
    active = _present(latest) if latest and latest.ended_at is None else None
    result = {"active": active, "last_session_id": latest.id if latest else None}
    if active:
        result["unresolved_due_tasks"] = _unresolved_due_tasks(db, user, utc_now())
    return result


def _check(db, user, expected_id):
    if not enabled():
        raise HTTPException(404, "Work sessions are not enabled.")
    if not _frontdesk(db, user):
        raise HTTPException(403, "Reception access required.")
    if user.id != expected_id:
        raise HTTPException(409, "Your login changed. Refresh before continuing.")
    # Serialize two tabs of the same user on PostgreSQL. The partial unique
    # index also prevents duplicate opens even under SQLite/concurrent retries.
    locked = db.query(models.User).filter_by(id=user.id, is_active=True).populate_existing().with_for_update().one_or_none()
    if locked is None:
        raise HTTPException(401, "Invalid session user.")
    if not _frontdesk(db, locked):
        raise HTTPException(403, "Reception access required.")
    department_id = db.query(models.Department.id).filter_by(name="Front Desk").scalar()
    if not department_id:
        raise HTTPException(409, "Front Desk needs administrator setup.")
    return department_id


def start(db, user, payload: StartSession):
    department_id = _check(db, user, payload.expected_employee_id)
    if not payload.handover_reviewed or not payload.priorities_reviewed:
        raise HTTPException(422, "Review handover and today's priorities first.")
    request_id = str(payload.request_id)
    existing = db.query(models.ReceptionWorkSession).filter_by(user_id=user.id, start_request_id=request_id).one_or_none()
    if existing:
        if existing.ended_at:
            raise HTTPException(409, "That work session was already closed. Refresh first.")
        return _present(existing)
    existing = _active(db, user.id)
    if existing:
        # Do not consume a different request ID for the active session: a
        # delayed retry must not open a later session after this one closes.
        raise HTTPException(409, "A work session is already open. Refresh first.")
    if payload.previous_session_id != _latest_id(db, user.id):
        raise HTTPException(409, "Work session history changed. Refresh first.")
    identity = canonical_staff_id(db, user.id)
    table = models.ReceptionWorkSession.__table__
    latest = select(func.max(table.c.id)).where(table.c.user_id == user.id).scalar_subquery()
    no_open = ~exists(select(table.c.id).where(table.c.user_id == user.id, table.c.ended_at.is_(None)))
    same_history = latest.is_(None) if payload.previous_session_id is None else latest == payload.previous_session_id
    # The condition is checked again atomically at the write itself. On SQLite,
    # SELECT does not necessarily acquire the PostgreSQL-style user row lock,
    # and an intervening open+close must still invalidate this stale request.
    values = select(
        literal(user.id), literal(user.name), literal(department_id),
        literal(identity, type_=table.c.staff_source_id.type),
        literal(request_id), literal(utc_now(), type_=table.c.started_at.type),
    ).where(no_open, same_history)
    try:
        result = db.execute(insert(table).from_select(
            ["user_id", "employee_name", "department_id", "staff_source_id", "start_request_id", "started_at"],
            values,
        ))
        if result.rowcount != 1:
            db.rollback()
            existing = db.query(models.ReceptionWorkSession).filter_by(user_id=user.id, start_request_id=request_id).one_or_none()
            if existing and not existing.ended_at:
                return _present(existing)
            raise HTTPException(409, "Work session changed. Refresh first.")
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(models.ReceptionWorkSession).filter_by(user_id=user.id, start_request_id=request_id).one_or_none()
        if existing and not existing.ended_at:
            return _present(existing)
        raise HTTPException(409, "Work session changed. Refresh first.")
    row = db.query(models.ReceptionWorkSession).filter_by(user_id=user.id, start_request_id=request_id).one()
    return _present(row)


def end(db, user, session_id, payload: EndSession):
    from . import reception_physical_cash
    department_id = _check(db, user, payload.expected_employee_id)
    row = db.query(models.ReceptionWorkSession).filter_by(
        id=session_id, user_id=user.id, department_id=department_id,
    ).with_for_update().one_or_none()
    if row is None:
        raise HTTPException(404, "Work session unavailable.")
    if row.ended_at:
        return _present(row)
    if not payload.tasks_reviewed or not payload.handover_reviewed:
        raise HTTPException(422, "Review today's tasks and handover first.")
    now = utc_now()
    if now < row.started_at:
        raise HTTPException(409, "Work session time needs review.")
    if _unresolved_due_tasks(db, user, now) and not payload.handover_note.strip():
        raise HTTPException(422, "Add a handover note for your unresolved due tasks before ending this shift.")
    # Claim the close before writing its optional handover. This protects
    # SQLite and repeat requests even when row locking is unavailable.
    changed = db.query(models.ReceptionWorkSession).filter_by(id=row.id, ended_at=None).filter(
        reception_physical_cash.end_guard(row.id, now)).update(
        {"ended_at": now}, synchronize_session=False)
    if changed != 1:
        db.rollback()
        current = db.get(models.ReceptionWorkSession, session_id)
        if current and current.user_id == user.id and current.ended_at:
            return _present(current)
        if db.query(models.ReceptionCashCustody.id).filter_by(session_id=session_id, released_at=None).first():
            raise HTTPException(409, "Record the closing physical count before ending drawer custody. Contact the owner if unavailable.")
        raise HTTPException(409, "Work session changed. Refresh first.")
    if payload.handover_note:
        note = models.ShiftNote(
            title="Reception handover", note=payload.handover_note, shift="Reception",
            department_id=department_id, submitted_by_id=user.id,
            urgency="Normal", status="New",
        )
        db.add(note)
        db.flush()
        row.handover_note_id = note.id
    reception_physical_cash.release_on_end(db, session_id, now)
    db.commit()
    db.refresh(row)
    return _present(row)
