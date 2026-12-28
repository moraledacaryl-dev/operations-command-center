"""Default-off, named independent pool counters. No payment write or estimate."""
import json
import os
import re
from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ..clock import utc_now
from ..database import get_db
from ..models import ReceptionWorkSession, User
from ..pool_admission_models import PoolAdmissionEvent, PoolAdmissionWindow
from ..services import pool_admissions as domain
from ..services.reception_source_identity import SCOPE_ENV, canonical_staff_id, verified_employee_scope
from .api import require_user, user_departments

router = APIRouter(prefix="/api/pool-admissions", tags=["pool-admissions"])
FLAG = "POOL_ADMISSIONS_ENABLED"
WINDOWS = "POOL_ADMISSION_WINDOWS_JSON"
RECEPTION = "POOL_ADMISSION_RECEPTION_STAFF_LINKS_JSON"
SECURITY = "POOL_ADMISSION_SECURITY_STAFF_LINKS_JSON"
OWNERS = "POOL_ADMISSION_OWNER_USER_IDS_JSON"


def _fail(status, detail):
    raise HTTPException(status, detail, headers={"Cache-Control": "private, no-store"})


def _actor(db, user, expected_account, *, lock=False):
    if os.getenv(FLAG) != "true":
        _fail(404, "Pool count is not enabled.")
    if user.id != expected_account:
        _fail(409, "Account changed. Reopen Pool Count.")
    if lock:
        user = db.query(User).filter_by(id=user.id, is_active=True).populate_existing().with_for_update().one_or_none()
    if user is None or not user.is_active or user.must_change_password or not user.email or not user.password_hash:
        _fail(403, "Pool count needs a verified named account.")
    rec = verified_employee_scope(os.getenv(RECEPTION))
    sec = verified_employee_scope(os.getenv(SECURITY))
    # Independent named role scopes must not overlap, even by alternate login.
    if not rec or not sec or set(rec) & set(sec) or set(rec.values()) & set(sec.values()):
        _fail(503, "Pool count assignment needs owner review.")
    try:
        owners = json.loads(os.getenv(OWNERS, "[]"))
        if (not isinstance(owners, list) or not 1 <= len(owners) <= 20 or
                any(not isinstance(v, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", v) or
                    int(v) > 2**31 - 1 for v in owners) or len(owners) != len(set(owners)) or
                set(owners) & (set(rec) | set(sec))):
            raise ValueError("Invalid reviewed owner IDs.")
    except (ValueError, TypeError, RecursionError):
        _fail(503, "Pool owner review assignment needs configuration.")
    account = str(user.id)
    if user.role == "owner" and account in owners:
        # Owner is a reviewed local account, not a payroll identity claim.
        return domain.Actor(account, "owner:" + account, None, True)
    # Operational titles do not confer pool access. Each permitted role still
    # needs the exact named, disjoint canonical scope and current department
    # below; a lead/supervisor remains a blind counter, never an owner reviewer.
    if user.role not in {"staff", "lead", "supervisor"}:
        _fail(403, "Pool count access is not assigned.")
    departments = {dept["name"] for dept in user_departments(db, user)}
    if account in rec and "Front Desk" in departments:
        # Match the existing independently reviewed Reception identity crosswalk.
        if (verified_employee_scope(os.getenv(SCOPE_ENV)).get(account) != rec[account] or
                canonical_staff_id(db, user.id) != rec[account]):
            _fail(403, "Reception staff identity needs review.")
        return domain.Actor(account, rec[account], domain.Side.RECEPTION)
    if account in sec and "Security" in departments:
        desk = verified_employee_scope(os.getenv(SCOPE_ENV))
        if account in desk or sec[account] in desk.values():
            _fail(403, "Security staff identity conflicts with Reception.")
        return domain.Actor(account, sec[account], domain.Side.SECURITY)
    _fail(403, "Pool count access is not assigned.")


def _minutes(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("Invalid local time.")
    hour, minute = map(int, value.split(":"))
    return hour * 60 + minute


def _config():
    # Owner-reviewed recurring named windows in local Manila time. Empty or
    # invalid configuration grants nothing. No hidden opening-hours default.
    try:
        raw = os.getenv(WINDOWS, "")
        if len(raw) > 2048:
            raise ValueError("Invalid window list.")
        rows = json.loads(raw)
        if not isinstance(rows, list) or not 1 <= len(rows) <= 8:
            raise ValueError("Invalid window list.")
        seen, spans, result = set(), [], []
        for row in rows:
            if not isinstance(row, list) or len(row) != 4:
                raise ValueError("Invalid window.")
            label, starts, ends, grace = row
            if (not isinstance(label, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,24}", label) or label in seen
                    or type(grace) is not int or not 5 <= grace <= 240):
                raise ValueError("Invalid window configuration.")
            start, end = _minutes(starts), _minutes(ends)
            if start == end:
                raise ValueError("A window needs distinct start and end times.")
            end += 1440 if end < start else 0
            spans += [(start + offset, end + offset) for offset in (-1440, 0, 1440)]
            seen.add(label)
            result.append((label, start, end, grace))
        spans.sort()
        if any(first[1] > second[0] for first, second in zip(spans, spans[1:])):
            raise ValueError("Pool windows overlap.")
        return result
    except (ValueError, TypeError, RecursionError):
        _fail(503, "Pool operating windows need owner review.")


def _windows(day):
    midnight = datetime.combine(day, time.min, domain.MANILA)
    return [domain.Window(f"{day.isoformat()}:{label}", day,
                          midnight + timedelta(minutes=start), midnight + timedelta(minutes=end),
                          midnight + timedelta(minutes=end + grace))
            for label, start, end, grace in _config()]


def _active_windows(now):
    today = now.astimezone(domain.MANILA).date()
    return [
        window for day in (today - timedelta(days=1), today) for window in _windows(day)
        if domain.utc(window.starts_at) <= now <= domain.utc(window.submit_until)
    ]


def _window(row):
    return domain.Window(row.key, date.fromisoformat(row.business_date),
                         row.starts_at, row.ends_at, row.submit_until)


def _event(row):
    side = domain.Side(row.side)
    actor = domain.Actor(str(row.actor_user_id), row.actor_staff_id,
                         None if row.action == "owner_correction" else side,
                         row.action == "owner_correction")
    command = domain.Command(UUID(row.request_id), row.revision - 1, actor.account_id,
                             row.action, domain.Category(row.category) if row.category else None,
                             row.delta, row.reason)
    return domain.Event(actor, command, row.recorded_at)


def _ledger(db, window, side, row):
    if row is None:
        return domain.Ledger(window, side)
    if _window(row) != window:
        _fail(409, "The reviewed operating window changed. Ask the owner to review.")
    events = db.query(PoolAdmissionEvent).filter_by(window_key=window.key, side=side.value).order_by(
        PoolAdmissionEvent.revision).limit(domain.MAX_COUNT + 1).all()
    revision = getattr(row, side.value + "_revision")
    if revision != len(events) or any(event.revision != i for i, event in enumerate(events, 1)):
        _fail(503, "Pool count history needs review.")
    try:
        # Replay the immutable log to validate every precondition, including
        # clock, lock, role and negative counts. Never trust malformed history.
        history, counts, first_count_actors = [], {c: 0 for c in domain.Category}, set()
        submitted = False
        previous = domain.utc(window.starts_at)
        start, end, submit = map(domain.utc, (window.starts_at, window.ends_at, window.submit_until))
        for item in events:
            event = _event(item)
            stamp = domain.utc(event.at)
            command = event.command
            if stamp < previous:
                raise domain.RuleError("Count history clock changed.")
            previous = stamp
            if command.action == "owner_correction":
                if not submitted or any(account == event.actor.account_id or staff == event.actor.staff_id
                                        for account, staff in first_count_actors):
                    raise domain.RuleError("Invalid owner correction.")
            else:
                if submitted:
                    raise domain.RuleError("Count changed after submission.")
                first_count_actors.add((event.actor.account_id, event.actor.staff_id))
                if command.action == "submit":
                    if not end <= stamp <= submit:
                        raise domain.RuleError("Count submitted outside window.")
                    submitted = True
                elif not start <= stamp < end:
                    raise domain.RuleError("Count changed outside window.")
            if command.category is not None:
                counts[command.category] += command.delta
                domain.checked_int(counts[command.category], 0, domain.MAX_COUNT, "Invalid count history.")
                domain.checked_int(sum(counts.values()), 0, domain.MAX_COUNT, "Invalid total history.")
            history.append(event)
        ledger = domain.Ledger(window, side, tuple(history))
    except (domain.RuleError, ValueError):
        _fail(503, "Pool count history needs review.")
    return ledger


def _staff_view(db, user, actor, window, row, now):
    ledger = _ledger(db, window, actor.side, row)
    data = domain.staff_view(ledger, actor)
    start, end, submit = map(domain.utc, (window.starts_at, window.ends_at, window.submit_until))
    return {**data, "starts_at": start.isoformat(), "ends_at": end.isoformat(),
            "can_count": not ledger.submitted and start <= now < end,
            "can_submit": not ledger.submitted and end <= now <= submit}


def _owner_view(db, actor, window, row, now):
    # Authorize independent owner review before contacting the narrow private
    # source. Both staff count views never call or receive the payment adapter.
    security = _ledger(db, window, domain.Side.SECURITY, row)
    reception = _ledger(db, window, domain.Side.RECEPTION, row)
    try:
        from ..services.pool_receipts_bridge import fetch_snapshot, register_available
        result = domain.owner_review(security, reception, actor, None, now)
        link_allowed = register_available(actor, window)
        if security.submitted and reception.submitted and result['independent']:
            source = fetch_snapshot(actor, window, now)
            if source is not None:
                result = domain.owner_review(security, reception, actor, source, utc_now())
    except domain.RuleError as exc:
        _fail(403, str(exc))
    history = db.query(PoolAdmissionEvent).filter_by(window_key=window.key).order_by(
        PoolAdmissionEvent.id).all() if row else []
    if row is not None and (len(history) != security.revision + reception.revision):
        _fail(409, "Pool count changed. Refresh review.")
    return {
        "window": window.key, "business_date": window.business_date.isoformat(), **result,
        "register_link_allowed": link_allowed,
        "security_submitted": security.submitted, "reception_submitted": reception.submitted,
        "security_revision": security.revision, "reception_revision": reception.revision,
        "history": [{"side": item.side, "name": item.actor_name, "action": item.action,
                     "category": item.category, "delta": item.delta, "reason": item.reason,
                     "recorded_at": item.recorded_at.isoformat(), "reception_session_id": item.reception_session_id} for item in history],
    }


class CountInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    expected_account_id: int = Field(strict=True, gt=0)
    expected_revision: int = Field(strict=True, ge=0, le=domain.MAX_COUNT)
    action: Literal["change", "submit"]
    category: domain.Category | None = None
    delta: int = Field(default=0, strict=True, ge=-100, le=100)
    reason: str = Field(default="", max_length=500)


class CorrectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    expected_account_id: int = Field(strict=True, gt=0)
    expected_revision: int = Field(strict=True, ge=0, le=domain.MAX_COUNT)
    category: domain.Category
    delta: int = Field(strict=True, ge=-100, le=100)
    reason: str = Field(min_length=1, max_length=500)


def _command(payload, actor, action):
    try:
        return domain.Command(payload.request_id, payload.expected_revision, actor.account_id,
                              action, payload.category, payload.delta, payload.reason)
    except domain.RuleError as exc:
        _fail(422, str(exc))


def _record(db, user, actor, window_key, side, command, now):
    # Check globally, before looking up the current window, so a network retry
    # cannot be reapplied to a later shift. Current scoped actor is required.
    existing = db.query(PoolAdmissionEvent).filter_by(request_id=str(command.request_id)).one_or_none()
    if existing:
        old = _event(existing)
        if existing.window_key != window_key or existing.side != side.value or old.actor != actor or old.command != command:
            _fail(409, "That request was already used. Refresh first.")
        row = db.get(PoolAdmissionWindow, window_key)
        if not row:
            _fail(503, "Pool count history needs review.")
        return row
    row = db.query(PoolAdmissionWindow).filter_by(key=window_key).with_for_update().one_or_none()
    if actor.owner:
        if row is None:
            _fail(404, "No submitted count is available.")
        window = _window(row)
    else:
        window = next((item for item in _active_windows(now) if item.key == window_key), None)
        if window is None:
            _fail(409, "This window is closed. Refresh Pool Count.")
    if not actor.owner and db.query(PoolAdmissionWindow.key).filter(
        PoolAdmissionWindow.key != window.key,
        PoolAdmissionWindow.starts_at < window.ends_at,
        PoolAdmissionWindow.ends_at > window.starts_at,
    ).first():
        _fail(409, "An existing pool window overlaps. Ask the owner to review.")
    ledger = _ledger(db, window, side, row)
    # A reassigned employee must not contribute to both sides. Locking and the
    # paired-revision CAS below protect this even across separate requests.
    if not actor.owner and row is not None and db.query(PoolAdmissionEvent.id).filter(
        PoolAdmissionEvent.window_key == window.key, PoolAdmissionEvent.side != side.value,
        PoolAdmissionEvent.action != "owner_correction",
        or_(PoolAdmissionEvent.actor_staff_id == actor.staff_id,
            PoolAdmissionEvent.actor_user_id == user.id),
    ).first():
        _fail(409, "Pool count needs an independent assigned employee.")
    if actor.owner and db.query(PoolAdmissionEvent.id).filter(
        PoolAdmissionEvent.window_key == window.key, PoolAdmissionEvent.action != "owner_correction",
        PoolAdmissionEvent.actor_user_id == user.id,
    ).first():
        _fail(403, "The owner reviewer must be independent of both counts.")
    # Preserve named Reception shift evidence when that existing workflow is
    # enabled. Security uses its own authorised pool window, not Reception's
    # cash custody or a synthetic payroll clock.
    session_id = None
    if not actor.owner and actor.side == domain.Side.RECEPTION and command.action == "change":
        if os.getenv("RECEPTION_WORK_SESSIONS_ENABLED") == "true":
            session = db.query(ReceptionWorkSession).filter_by(user_id=user.id, ended_at=None).one_or_none()
            if session is None or session.staff_source_id != actor.staff_id or domain.utc(session.started_at) > now:
                _fail(409, "Open your named Reception shift first.")
            session_id = session.id
    try:
        updated = domain.apply(ledger, actor, command, now)
    except domain.RuleError as exc:
        _fail(409, str(exc))
    try:
        if row is None:
            row = PoolAdmissionWindow(key=window.key, business_date=window.business_date.isoformat(),
                                      starts_at=window.starts_at, ends_at=window.ends_at,
                                      submit_until=window.submit_until, security_revision=0, reception_revision=0)
            db.add(row)
            db.flush()
        # One row represents the common window: both revisions are checked so
        # a concurrent opposite-side event cannot bypass identity independence.
        # Clients never receive the other revision; retry a conflict by refresh.
        changed = db.query(PoolAdmissionWindow).filter_by(
            key=window.key, security_revision=row.security_revision,
            reception_revision=row.reception_revision,
        ).update({side.value + "_revision": updated.revision}, synchronize_session=False)
        if changed != 1:
            db.rollback()
            _fail(409, "Count changed. Refresh before trying again.")
        db.add(PoolAdmissionEvent(window_key=window.key, side=side.value, revision=updated.revision,
                                 request_id=str(command.request_id), actor_user_id=user.id,
                                 actor_staff_id=actor.staff_id, actor_name=user.name,
                                 action=command.action, category=command.category.value if command.category else None,
                                 delta=command.delta, reason=command.reason, recorded_at=now,
                                 reception_session_id=session_id))
        db.commit()
    except (IntegrityError, OperationalError):
        db.rollback()
        # Never retry a write automatically or expose the other count's state.
        # An exact retry by the same actor/UUID will recover a committed event.
        _fail(409, "Count changed or could not be saved. Check and retry.")
    return db.get(PoolAdmissionWindow, window.key)


@router.get("")
def current(expected_account_id: int = Query(gt=0), user: User = Depends(require_user),
            db: Session = Depends(get_db)):
    actor = _actor(db, user, expected_account_id)
    now = utc_now()
    if actor.owner:
        return {"name": user.name, "account_id": user.id, "role": "owner",
                "business_date": now.astimezone(domain.MANILA).date().isoformat()}
    windows = [_staff_view(db, user, actor, window, db.get(PoolAdmissionWindow, window.key), now)
               for window in _active_windows(now)]
    return {"name": user.name, "account_id": user.id, "role": actor.side.value, "windows": windows}


@router.post("/windows/{window_key}/events")
def write_count(window_key: str, payload: CountInput, user: User = Depends(require_user),
                db: Session = Depends(get_db)):
    actor = _actor(db, user, payload.expected_account_id, lock=True)
    if actor.owner:
        _fail(403, "The owner cannot submit a staff count.")
    now = utc_now()
    row = _record(db, user, actor, window_key, actor.side, _command(payload, actor, payload.action), now)
    return _staff_view(db, user, actor, _window(row), row, now)


@router.get("/review")
def review(business_date: date, expected_account_id: int = Query(gt=0),
           user: User = Depends(require_user), db: Session = Depends(get_db)):
    actor = _actor(db, user, expected_account_id)
    if not actor.owner:
        _fail(403, "Owner review is required.")
    now = utc_now()
    if business_date > now.astimezone(domain.MANILA).date():
        _fail(422, "Review a current or previous business date.")
    stored = {row.key: row for row in db.query(PoolAdmissionWindow).filter_by(
        business_date=business_date.isoformat()).all()}
    # Historical windows are preserved even if current owner schedule changes.
    windows = {key: _window(row) for key, row in stored.items()}
    if business_date == now.astimezone(domain.MANILA).date():
        for window in _windows(business_date):
            windows.setdefault(window.key, window)
    return {"name": user.name, "business_date": business_date.isoformat(),
            "windows": [_owner_view(db, actor, window, stored.get(window.key), now)
                        for window in sorted(windows.values(), key=lambda item: item.starts_at)]}


@router.post("/review/{window_key}/{side}/corrections")
def correct(window_key: str, side: domain.Side, payload: CorrectionInput,
            user: User = Depends(require_user), db: Session = Depends(get_db)):
    actor = _actor(db, user, payload.expected_account_id, lock=True)
    if not actor.owner:
        _fail(403, "Independent owner review is required.")
    now = utc_now()
    row = _record(db, user, actor, window_key, side, _command(payload, actor, "owner_correction"), now)
    return _owner_view(db, actor, _window(row), row, now)
