"""Owner publishing and optional, signed-in staff responses."""
from datetime import date, datetime, time, timedelta
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session
from typing_extensions import Annotated

from .. import models
from ..authorization_policy import department_ids_for
from ..clock import utc_now
from ..database import get_db
from ..integration_models import ExternalUserIdentity
from ..owner_notice_models import OwnerNotice, OwnerNoticeRecipient
from .api import require_user
from .my_work import PROPERTY_TIMEZONE

router = APIRouter(prefix="/api/owner-notices")
ROLES = ("owner", "admin", "manager", "supervisor", "lead", "staff")
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]


class NoticeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=160)
    message: str = Field(min_length=1, max_length=1200)
    checklist: list[ShortText] = Field(default_factory=list, max_length=12)
    link_url: str | None = Field(default=None, max_length=800)
    video_url: str | None = Field(default=None, max_length=800)
    target_kind: Literal["all", "department", "role", "employees"]
    department_id: int | None = Field(default=None, gt=0)
    role: Literal["owner", "admin", "manager", "supervisor", "lead", "staff"] | None = None
    employee_ids: list[int] = Field(default_factory=list, max_length=200)
    urgent: bool = False
    track_recipients: bool = False
    tracked_employee_ids: list[int] = Field(default_factory=list, max_length=200)
    due_on: date | None = None
    expires_at: datetime | None = None

    @field_validator("link_url", "video_url")
    @classmethod
    def secure_url(cls, value):
        if value is None:
            return None
        if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
            raise ValueError("Enter an HTTPS address.")
        try:
            url = urlsplit(value)
            if url.scheme == "https" and url.hostname and url.username is None and url.password is None:
                return value
        except ValueError:
            pass
        raise ValueError("Enter an HTTPS address.")


class ChecklistResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checked: list[int] = Field(max_length=12)


def require_owner(user: models.User = Depends(require_user)):
    if user.role != "owner":
        raise HTTPException(403, "Owner access required")
    return user


def recipients_for(db: Session, payload: NoticeInput):
    users = db.query(models.User).filter(models.User.is_active.is_(True))
    value = None
    label = "All staff"
    if payload.target_kind == "department":
        department = db.get(models.Department, payload.department_id) if payload.department_id else None
        if not department:
            raise HTTPException(422, "Choose a valid department")
        value, label = str(department.id), department.name
        member_ids = select(models.UserDepartment.user_id).where(models.UserDepartment.department_id == department.id)
        users = users.filter(or_(models.User.department_id == department.id, models.User.id.in_(member_ids)))
    elif payload.target_kind == "role":
        if not payload.role:
            raise HTTPException(422, "Choose a role")
        value, label = payload.role, payload.role.title()
        users = users.filter(models.User.role == payload.role)
    elif payload.target_kind == "employees":
        ids = set(payload.employee_ids)
        recipients = users.filter(models.User.id.in_(ids)).all()
        if not ids or len(recipients) != len(ids):
            raise HTTPException(422, "Choose active employees")
        return None, "Selected employees", recipients
    else:
        users = users.filter(models.User.role != "owner")
    recipients = users.all()
    if not recipients:
        raise HTTPException(422, "No active employees match this audience")
    return value, label, recipients


def present(notice, now):
    return {
        "id": notice.id,
        "title": notice.title,
        "message": notice.message,
        "checklist": notice.checklist,
        "link_url": notice.link_url,
        "video_url": notice.video_url,
        "urgent": notice.urgent,
        "due_on": notice.due_on,
        "expires_at": notice.expires_at,
        "status": "Archived" if notice.archived_at else "Expired" if notice.expires_at <= now else "Active",
    }


def audience_filter(db: Session, user: models.User):
    department_ids = [str(value) for value in department_ids_for(db, user)]
    return or_(
        and_(OwnerNotice.target_kind == "all", user.role != "owner"),
        OwnerNotice.target_kind == "employees",
        and_(OwnerNotice.target_kind == "role", OwnerNotice.target_value == user.role),
        and_(OwnerNotice.target_kind == "department", OwnerNotice.target_value.in_(department_ids)),
    )


@router.get("/inbox")
def inbox(user=Depends(require_user), db: Session = Depends(get_db)):
    now = utc_now()
    rows = db.query(OwnerNotice, OwnerNoticeRecipient).join(
        OwnerNoticeRecipient, OwnerNoticeRecipient.notice_id == OwnerNotice.id,
    ).filter(
        OwnerNoticeRecipient.user_id == user.id,
        OwnerNotice.archived_at.is_(None), OwnerNotice.expires_at > now, audience_filter(db, user),
    ).order_by(OwnerNotice.urgent.desc(), OwnerNotice.created_at.desc(), OwnerNotice.id.desc()).all()
    return {
        "unread": sum(recipient.seen_at is None for _, recipient in rows),
        "items": [{**present(notice, now), "seen_at": recipient.seen_at, "completed_at": recipient.completed_at}
                  for notice, recipient in rows],
    }


@router.get("/audiences")
def audiences(user=Depends(require_owner), db: Session = Depends(get_db)):
    departments = db.query(models.Department.id, models.Department.name).order_by(models.Department.name).all()
    employees = db.query(models.User.id, models.User.name).filter(models.User.is_active.is_(True)).order_by(
        models.User.name, models.User.id,
    ).all()
    return {
        "departments": [{"id": row.id, "name": row.name} for row in departments],
        "employees": [{"id": row.id, "name": row.name} for row in employees],
        "roles": ROLES,
    }


@router.get("/manage")
def manage(before_id: int | None = Query(default=None, gt=0), user=Depends(require_owner), db: Session = Depends(get_db)):
    now = utc_now()
    notices = db.query(OwnerNotice)
    if before_id is not None:
        notices = notices.filter(OwnerNotice.id < before_id)
    rows = notices.order_by(OwnerNotice.id.desc()).limit(26).all()
    page = rows[:25]
    responses = {notice.id: [] for notice in page}
    recipients = db.query(OwnerNoticeRecipient).filter(OwnerNoticeRecipient.notice_id.in_(responses)).order_by(
        OwnerNoticeRecipient.recipient_name, OwnerNoticeRecipient.user_id,
    ).all()
    for recipient in recipients:
        responses[recipient.notice_id].append({
            "user_id": recipient.user_id, "name": recipient.recipient_name, "tracked": recipient.tracked,
            "seen_name": recipient.seen_name, "seen_at": recipient.seen_at, "seen_staff_id": recipient.seen_staff_id,
            "completed_at": recipient.completed_at, "completed_name": recipient.completed_name,
            "completed_staff_id": recipient.completed_staff_id,
        })
    return {
        "items": [{**present(notice, now), "target_label": notice.target_label, "created_at": notice.created_at,
                   "archived_at": notice.archived_at, "track_recipients": notice.track_recipients,
                   "recipients": responses[notice.id]} for notice in page],
        "next_before_id": page[-1].id if len(rows) > 25 else None,
    }


@router.post("/manage", status_code=201)
def publish(payload: NoticeInput, user=Depends(require_owner), db: Session = Depends(get_db)):
    now = utc_now()
    property_day = now.astimezone(PROPERTY_TIMEZONE).date()
    expiry = payload.expires_at or datetime.combine(property_day + timedelta(days=1), time.min, PROPERTY_TIMEZONE)
    if expiry.utcoffset() is None or expiry <= now:
        raise HTTPException(422, "Choose a future expiry with a time zone")
    last_active_day = (expiry.astimezone(PROPERTY_TIMEZONE) - timedelta(microseconds=1)).date()
    if payload.due_on and payload.due_on > last_active_day:
        raise HTTPException(422, "The due date must be on or before expiry")
    value, label, recipients = recipients_for(db, payload)
    tracked = set(payload.tracked_employee_ids)
    recipient_ids = {recipient.id for recipient in recipients}
    if not tracked <= recipient_ids:
        raise HTTPException(422, "Track only employees in this notice’s audience")
    notice = OwnerNotice(
        author_id=user.id, title=payload.title, message=payload.message, checklist=payload.checklist,
        link_url=payload.link_url, video_url=payload.video_url, target_kind=payload.target_kind,
        target_value=value, target_label=label, track_recipients=payload.track_recipients, urgent=payload.urgent,
        due_on=payload.due_on.isoformat() if payload.due_on else None, expires_at=expiry,
    )
    db.add(notice)
    db.flush()
    db.add_all([OwnerNoticeRecipient(notice_id=notice.id, user_id=recipient.id, recipient_name=recipient.name,
                                     tracked=payload.track_recipients or recipient.id in tracked)
                for recipient in recipients])
    db.commit()
    return present(notice, now)


@router.post("/manage/{notice_id}/archive")
def archive(notice_id: int, user=Depends(require_owner), db: Session = Depends(get_db)):
    notice = db.get(OwnerNotice, notice_id)
    if not notice:
        raise HTTPException(404, "Notice unavailable")
    now = utc_now()
    db.execute(update(OwnerNotice).where(OwnerNotice.id == notice_id, OwnerNotice.archived_at.is_(None)).values(
        archived_at=now, archived_by_id=user.id,
    ))
    db.commit()
    return {"ok": True}


def respond(notice_id, user, db, checked=None):
    now = utc_now()
    active = select(OwnerNotice.id).where(
        OwnerNotice.id == notice_id, OwnerNotice.archived_at.is_(None), OwnerNotice.expires_at > now,
        audience_filter(db, user),
    )
    notice = db.query(OwnerNotice).join(OwnerNoticeRecipient).filter(
        OwnerNotice.id.in_(active), OwnerNoticeRecipient.user_id == user.id,
    ).with_for_update().first()
    if not notice:
        raise HTTPException(404, "Notice unavailable")
    identity = db.query(ExternalUserIdentity.external_user_id).filter_by(
        user_id=user.id, source_app="hidden_oasis_staff_payroll", status="active",
    ).limit(2).all()
    staff_id = identity[0][0] if len(identity) == 1 else None
    recipient_scope = (
        OwnerNoticeRecipient.notice_id.in_(active), OwnerNoticeRecipient.user_id == user.id,
    )
    if checked is None:
        statement = update(OwnerNoticeRecipient).where(*recipient_scope, OwnerNoticeRecipient.seen_at.is_(None)).values(
            seen_at=now, seen_name=user.name, seen_staff_id=staff_id,
        )
    else:
        if not notice.checklist or sorted(checked) != list(range(len(notice.checklist))):
            raise HTTPException(422, "Check each item before completing the checklist")
        statement = update(OwnerNoticeRecipient).where(*recipient_scope, OwnerNoticeRecipient.completed_at.is_(None)).values(
            completed_at=now, completed_name=user.name, completed_staff_id=staff_id,
        )
    db.execute(statement)
    db.commit()
    return {"ok": True}


@router.post("/{notice_id}/seen")
def seen(notice_id: int, user=Depends(require_user), db: Session = Depends(get_db)):
    return respond(notice_id, user, db)


@router.post("/{notice_id}/complete")
def complete(notice_id: int, payload: ChecklistResponse, user=Depends(require_user), db: Session = Depends(get_db)):
    return respond(notice_id, user, db, payload.checked)
