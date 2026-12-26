"""Physical cash observation only: no Accounting, payment or payroll writes."""
import hashlib
import json
import os
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import exists, insert, literal, select
from sqlalchemy.exc import IntegrityError

from .. import models
from ..clock import utc_now
from ..integration_models import ExternalUserIdentity
from ..routers.my_work import PROPERTY_TIMEZONE

STATUS = "recorded_not_reconciled"
ID = re.compile(r"[1-9][0-9]{0,18}")
DRAWER_CODE = re.compile(r"[A-Z0-9][A-Z0-9_.-]{0,79}")
AMOUNT = r"^(?:0|[1-9][0-9]{0,9})(?:\.[0-9]{1,2})?$"


@dataclass(frozen=True)
class CashConfig:
    drawer_code: str
    drawer_label: str
    user_ids: frozenset[int]


class ObserveCash(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_employee_id: int = Field(gt=0, strict=True)
    request_id: UUID
    kind: Literal["opening", "closing"]
    amount_php: str = Field(strict=True, pattern=AMOUNT, max_length=13)


def configuration():
    # No default drawer, account assignment or capture authority. The owner
    # must verify that Accounting is not separately collecting these counts.
    if os.getenv("RECEPTION_PHYSICAL_CASH_ENABLED") != "true" or \
            os.getenv("RECEPTION_PHYSICAL_CASH_CAPTURE_AUTHORITY") != "operations_only":
        return None
    code = os.getenv("RECEPTION_PHYSICAL_CASH_DRAWER_CODE", "").strip()
    label = os.getenv("RECEPTION_PHYSICAL_CASH_DRAWER_LABEL", "").strip()
    raw_ids = os.getenv("RECEPTION_PHYSICAL_CASH_USER_IDS", "").split(",")
    if not DRAWER_CODE.fullmatch(code) or not label or len(label) > 120 or \
            any(ord(c) < 32 for c in label) or not raw_ids or any(not ID.fullmatch(v.strip()) for v in raw_ids):
        return None
    return CashConfig(code, label, frozenset(int(v.strip()) for v in raw_ids))


def _staff_id(db, user_id):
    rows = db.query(ExternalUserIdentity.external_user_id).filter_by(
        user_id=user_id, source_app="hidden_oasis_staff_payroll", status="active",
    ).limit(2).all()
    return rows[0][0] if len(rows) == 1 and ID.fullmatch(rows[0][0] or "") else None


def _custody(db, session_id):
    return db.query(models.ReceptionCashCustody).filter_by(session_id=session_id).one_or_none()


def _facts(db, custody):
    if custody is None:
        return {}
    return {r.kind: r for r in db.query(models.ReceptionCashObservation).filter_by(custody_id=custody.id).all()}


def _same_custody(custody, session, config, staff_id):
    return (custody.drawer_code == config.drawer_code and custody.user_id == session.user_id
            and custody.staff_source_id == staff_id)


def _public(row):
    return {"id": row.id, "kind": row.kind, "status": STATUS, "recorded_at": row.recorded_at,
            "property_day": row.property_day}


def snapshot(db, user, work_session):
    config = configuration()
    if not config or user.id not in config.user_ids or not work_session or not work_session.get("active"):
        return None
    session = db.get(models.ReceptionWorkSession, work_session["active"]["id"])
    staff_id = _staff_id(db, user.id)
    if not session or session.user_id != user.id or not staff_id or staff_id != session.staff_source_id or session.ended_at:
        return None
    custody = _custody(db, session.id)
    if custody and not _same_custody(custody, session, config, staff_id):
        return None
    held = db.query(models.ReceptionCashCustody.id).filter_by(drawer_code=config.drawer_code, released_at=None).scalar()
    records = _facts(db, custody)
    return {
        "session_id": session.id, "drawer_label": custody.drawer_label if custody else config.drawer_label,
        "available": held is None or bool(custody and held == custody.id),
        "opening": _public(records["opening"]) if "opening" in records else None,
        "closing": _public(records["closing"]) if "closing" in records else None,
    }


def _digest(session_id, drawer, staff_id, kind, cents):
    return hashlib.sha256(json.dumps([session_id, drawer, staff_id, kind, cents, "PHP"],
                                     separators=(",", ":")).encode()).hexdigest()


def _retry(db, custody, payload, digest):
    if custody:
        row = db.query(models.ReceptionCashObservation).filter_by(
            custody_id=custody.id, request_id=str(payload.request_id)).one_or_none()
        if row:
            if row.payload_sha256 == digest and row.kind == payload.kind:
                return _public(row)
            raise HTTPException(409, "That physical cash request has different details.")
        if payload.kind in _facts(db, custody):
            raise HTTPException(409, "This count is already recorded. It cannot be changed.")
    return None


def record(db, user, session_id, payload):
    from . import reception_work_sessions as work
    config = configuration()
    if config is None:
        raise HTTPException(404, "Physical cash observation is not configured.")
    if user.id not in config.user_ids:
        raise HTTPException(403, "Drawer custody access required.")
    department_id = work._check(db, user, payload.expected_employee_id)
    session = db.query(models.ReceptionWorkSession).filter_by(
        id=session_id, user_id=user.id, department_id=department_id).with_for_update().one_or_none()
    if session is None:
        raise HTTPException(404, "Work session unavailable.")
    staff_id = _staff_id(db, user.id)
    if not staff_id or staff_id != session.staff_source_id:
        raise HTTPException(409, "Canonical staff identity needs owner review.")
    cents = int(Decimal(payload.amount_php) * 100)
    digest = _digest(session_id, config.drawer_code, staff_id, payload.kind, cents)
    custody = _custody(db, session.id)
    if custody and not _same_custody(custody, session, config, staff_id):
        raise HTTPException(409, "Drawer custody configuration changed. Contact the owner.")
    retry = _retry(db, custody, payload, digest)
    if retry is not None:
        return retry
    if session.ended_at or (custody and custody.released_at):
        raise HTTPException(409, "This work session is already closed.")
    now = utc_now()
    if now < session.started_at:
        raise HTTPException(409, "Work session time needs review.")
    session_open = exists(select(models.ReceptionWorkSession.id).where(
        models.ReceptionWorkSession.id == session.id, models.ReceptionWorkSession.ended_at.is_(None)))
    custody_table = models.ReceptionCashCustody.__table__
    observation_table = models.ReceptionCashObservation.__table__
    try:
        if payload.kind == "opening":
            if custody:
                raise HTTPException(409, "Drawer custody already exists. Refresh first.")
            # Recheck active session during the insert (SQLite has no row lock).
            result = db.execute(insert(custody_table).from_select(
                ["session_id", "drawer_code", "drawer_label", "user_id", "employee_name", "staff_source_id", "claimed_at"],
                select(literal(session.id), literal(config.drawer_code), literal(config.drawer_label),
                       literal(user.id), literal(session.employee_name), literal(staff_id),
                       literal(now, type_=custody_table.c.claimed_at.type)).where(session_open),
            ))
            if result.rowcount != 1:
                raise HTTPException(409, "Work session changed. Refresh first.")
            custody = _custody(db, session.id)
        elif not custody or "opening" not in _facts(db, custody):
            raise HTTPException(409, "Record the opening count and claim drawer custody first.")
        elif now < custody.claimed_at or now < _facts(db, custody)["opening"].recorded_at:
            raise HTTPException(409, "Physical cash observation time needs review.")
        # Recheck both the session and the custody at the write boundary.
        custody_open = exists(select(custody_table.c.id).where(
            custody_table.c.id == custody.id, custody_table.c.released_at.is_(None)))
        result = db.execute(insert(observation_table).from_select(
            ["custody_id", "kind", "request_id", "payload_sha256", "amount_centavos", "currency", "property_day", "recorded_at"],
            select(literal(custody.id), literal(payload.kind), literal(str(payload.request_id)),
                   literal(digest), literal(cents), literal("PHP"),
                   literal(now.astimezone(PROPERTY_TIMEZONE).date().isoformat()),
                   literal(now, type_=observation_table.c.recorded_at.type)).where(session_open, custody_open),
        ))
        if result.rowcount != 1:
            raise HTTPException(409, "Drawer custody or work session changed. Refresh first.")
        db.commit()
    except IntegrityError:
        db.rollback()
        custody = _custody(db, session_id)
        if custody and _same_custody(custody, session, config, staff_id):
            retry = _retry(db, custody, payload, digest)
            if retry:
                return retry
        raise HTTPException(409, "Drawer is already held or count changed. Refresh first.")
    except HTTPException:
        db.rollback()
        raise
    return _public(db.query(models.ReceptionCashObservation).filter_by(
        custody_id=custody.id, request_id=str(payload.request_id)).one())


def end_guard(session_id, now):
    custody = models.ReceptionCashCustody
    observation = models.ReceptionCashObservation
    # A non-custodian can end normally. The current custodian must record the
    # closing observation before releasing; no financial completion implied.
    open_custody = exists(select(custody.id).where(custody.session_id == session_id,
                       custody.released_at.is_(None)))
    closed_count = exists(select(custody.id).join(observation, observation.custody_id == custody.id).where(
        custody.session_id == session_id, custody.released_at.is_(None), custody.claimed_at <= now,
        observation.kind == "closing", observation.recorded_at <= now))
    return ~open_custody | closed_count


def release_on_end(db, session_id, now):
    db.query(models.ReceptionCashCustody).filter_by(session_id=session_id, released_at=None).update(
        {"released_at": now}, synchronize_session=False)


def owner_review(db, user, before_id=None):
    if user.role != "owner":
        raise HTTPException(403, "Owner access required.")
    q = db.query(models.ReceptionCashObservation, models.ReceptionCashCustody).join(
        models.ReceptionCashCustody, models.ReceptionCashObservation.custody_id == models.ReceptionCashCustody.id)
    if before_id is not None:
        q = q.filter(models.ReceptionCashObservation.id < before_id)
    rows = q.order_by(models.ReceptionCashObservation.id.desc()).limit(51).all()
    return {
        "items": [{**_public(row), "amount_php": f"{Decimal(row.amount_centavos) / 100:.2f}",
                   "currency": "PHP", "session_id": custody.session_id, "drawer_code": custody.drawer_code,
                   "drawer_label": custody.drawer_label, "employee_name": custody.employee_name,
                   "operations_user_id": custody.user_id, "staff_source_id": custody.staff_source_id,
                   "custody_released_at": custody.released_at} for row, custody in rows[:50]],
        "next_before_id": rows[49][0].id if len(rows) > 50 else None,
    }
