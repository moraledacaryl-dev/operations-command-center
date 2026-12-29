from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models
from ..authorization_policy import Action, DEPARTMENT_SCOPED_RESOURCES, SYSTEM_OWNED_RESOURCES, authorize_action, scope_query
from ..clock import as_utc, utc_now
from ..database import get_db
from ..domain_values import WORKFLOW_RESOURCES
from ..marketing_areas import validate_marketing_areas
from ..pagination import cursor_page
from ..schemas.resources import validate_resource_payload
from ..services.operational_workflow import allowed_actions_for
from ..services.notifications import create_mentions, notify_user
from ..utils import apply_payload, log_activity, mark_completed_if_needed, model_to_dict, serialize_many
from .api import CommentPayload, StatusPayload, active_filter, apply_search, fetch_or_404, get_model, require_user

router = APIRouter(prefix="/api")

AUDIT_IDENTITY_FIELDS = {
    "requested_by_id", "submitted_by_id", "reported_by_id", "verified_by_id",
    "actor_id", "author_id", "uploaded_by_id", "decided_by_id", "reviewed_by_id",
    "seen_by_id", "seen_at",
}
DERIVED_CREATE_FIELDS = {
    "requests": "requested_by_id",
    "talk": "author_id",
    "shift-notes": "submitted_by_id",
    "fixes": "reported_by_id",
}
WORKFLOW_STATE_RESOURCES = WORKFLOW_RESOURCES
# Guest ↔ Fix links must be written atomically by the canonical workflow.
# Generic CRUD must not forge or unlink either end of this relationship.
WORKFLOW_OWNED_LINK_FIELDS = {
    "guests": {"linked_fix_id"},
    "fixes": {"linked_guest_note_id"},
}
# References passed through generic CRUD must be real records that the
# caller can read. Otherwise a guessed foreign ID becomes a persistent
# cross-department link (or a dangling link on databases without FK checking).
LINKED_REFERENCE_FIELDS = {
    "requests": {
        "linked_task_id": ("tasks", models.Task),
        "linked_project_id": ("projects", models.Project),
    },
    "tasks": {
        "project_id": ("projects", models.Project),
        "linked_guest_note_id": ("guests", models.GuestNote),
        "linked_fix_id": ("fixes", models.Fix),
        "linked_post_id": ("posts", models.Post),
    },
    "shift-notes": {
        "linked_task_id": ("tasks", models.Task),
        "linked_guest_note_id": ("guests", models.GuestNote),
        "linked_fix_id": ("fixes", models.Fix),
    },
    "guests": {"linked_task_id": ("tasks", models.Task)},
    "fixes": {"linked_task_id": ("tasks", models.Task)},
    "posts": {"project_id": ("projects", models.Project)},
}
TASK_STATUS_ORDER = {"To Do": 0, "Doing": 1, "Review": 2, "Done": 3}

RESOURCE_URLS = {
    "tasks": "/tasks", "projects": "/projects", "requests": "/requests",
    "shift-notes": "/shift", "guests": "/guests", "fixes": "/fixes",
    "posts": "/posts", "approvals": "/approvals",
}
PERSON_FIELDS = (
    "requested_by_id", "submitted_by_id", "reported_by_id", "verified_by_id",
    "decided_by_id", "reviewed_by_id", "assigned_to_id", "owner_id", "author_id",
)


def _enrich_people(data: dict[str, Any], names: dict[int, str]) -> dict[str, Any]:
    for field in PERSON_FIELDS:
        if data.get(field):
            data[f"{field.removesuffix('_id')}_name"] = names.get(int(data[field]))
    return data


def _reject_identity_fields(payload: dict[str, Any]) -> None:
    supplied = sorted(AUDIT_IDENTITY_FIELDS.intersection(payload))
    if supplied:
        raise HTTPException(status_code=400, detail=f"Audit identity fields are server-controlled: {', '.join(supplied)}")


def _reject_workflow_owned_links(resource: str, payload: dict[str, Any]) -> None:
    supplied = sorted(WORKFLOW_OWNED_LINK_FIELDS.get(resource, set()).intersection(payload))
    if supplied:
        raise HTTPException(
            status_code=405,
            detail=f"Use the canonical workflow endpoint for {', '.join(supplied)}.",
        )


def _validate_payload(resource: str, payload: dict[str, Any], *, patch: bool = False) -> dict[str, Any]:
    try:
        return validate_resource_payload(resource, payload, patch=patch)
    except KeyError:
        raise HTTPException(status_code=405, detail="This resource uses an explicit API contract.")
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc


def _require_assignee_visibility(db: Session, resource: str, assignee_id: int | None, department_id: int | None) -> None:
    # A notification containing a record title is still an information
    # disclosure, and a task outside the assignee's department will not appear
    # in their scoped My Work queue. Validate the recipient before assignment.
    if assignee_id is None or resource not in DEPARTMENT_SCOPED_RESOURCES:
        return
    assignee = db.get(models.User, assignee_id)
    if assignee is None or not assignee.is_active:
        raise HTTPException(status_code=422, detail="Assign an active team member.")
    try:
        authorize_action(db, assignee, resource, Action.VIEW, department_id=department_id)
    except HTTPException as exc:
        if exc.status_code == 403:
            raise HTTPException(
                status_code=403,
                detail="The assignee cannot access this record's department.",
            ) from exc
        raise


def _validate_linked_references(
    db: Session,
    user: models.User,
    resource: str,
    values: dict[str, Any],
    *,
    original: Any = None,
    department_changed: bool = False,
) -> None:
    # Validate references before writing anything. Department changes also
    # recheck retained links against the record's resulting department.
    department_id = values.get("department_id", getattr(original, "department_id", None))
    for field, (target_resource, target_model) in LINKED_REFERENCE_FIELDS.get(resource, {}).items():
        if field not in values and not department_changed:
            continue
        target_id = values.get(field, getattr(original, field, None))
        if target_id is None:
            continue
        target = db.get(target_model, target_id)
        if target is None:
            raise HTTPException(status_code=409, detail=f"Linked {target_resource} record no longer exists.")
        authorize_action(db, user, target_resource, Action.VIEW, obj=target)
        # A Request's planned Task is owned by the Request's department.
        # General Project/Task collaboration may intentionally cross teams.
        if resource == "requests" and field == "linked_task_id" and target.department_id != department_id:
            raise HTTPException(
                status_code=409,
                detail="Linked Task department does not match Request.",
            )


def _validate_marketing_scope(db: Session, resource: str, values: dict, department_id: int | None, existing_areas=None) -> None:
    if resource not in {"posts", "tasks"}:
        return
    if "marketing_areas" not in values and existing_areas is None:
        return
    areas = values.get("marketing_areas", existing_areas)
    validate_marketing_areas(areas)
    if areas is None:
        return
    department = db.get(models.Department, department_id) if department_id else None
    if not department or department.name != "Marketing":
        raise HTTPException(status_code=422, detail="Areas covered can only be set on Marketing work.")


def _commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="The requested change conflicts with an existing record or database constraint.",
        ) from exc


def _validate_task_transition(current: str, target: str) -> None:
    if current not in TASK_STATUS_ORDER or target not in TASK_STATUS_ORDER:
        raise HTTPException(status_code=422, detail="Unsupported Task status.")
    if TASK_STATUS_ORDER[target] < TASK_STATUS_ORDER[current]:
        raise HTTPException(status_code=409, detail="Task status cannot move backward. Use an explicit reopen action.")


@router.get("/{resource}")
def list_resource_authorized(
    resource: str,
    active: bool = Query(default=True),
    q: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    department_id: Optional[int] = Query(default=None),
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    paginated: bool = Query(default=False),
    cursor: Optional[str] = Query(default=None),
    user: models.User = Depends(require_user),
    db: Session = Depends(get_db),
):
    model = get_model(resource)
    authorize_action(db, user, resource, Action.VIEW, department_id=department_id)
    query = scope_query(db, user, model, db.query(model))
    query = active_filter(query, model, active)
    query = apply_search(query, model, resource, q)
    if status and hasattr(model, "status"):
        query = query.filter(getattr(model, "status") == status)
    if department_id and hasattr(model, "department_id"):
        query = query.filter(getattr(model, "department_id") == department_id)
    if paginated:
        return cursor_page(query, model, resource, min(limit, 100), cursor)
    if hasattr(model, "updated_at"):
        query = query.order_by(getattr(model, "updated_at").desc(), model.id.desc())
    return serialize_many(query.limit(limit).all())


@router.post("/{resource}")
def create_resource_authorized(
    resource: str,
    payload: dict[str, Any],
    user: models.User = Depends(require_user),
    db: Session = Depends(get_db),
    expected_shift_actor: Annotated[int | None, Header(alias="X-Shift-Actor")] = None,
):
    # Existing authenticated identity still owns and authorizes creation. The
    # optional precondition rejects stale shared-computer handover drafts.
    if resource == "shift-notes" and expected_shift_actor is not None and expected_shift_actor != user.id:
        raise HTTPException(409, "Your login changed. Open a new handover again.")
    model = get_model(resource)
    if resource in SYSTEM_OWNED_RESOURCES:
        authorize_action(db, user, resource, Action.CREATE)
    _reject_identity_fields(payload)
    _reject_workflow_owned_links(resource, payload)
    clean = _validate_payload(resource, payload)
    authorize_action(db, user, resource, Action.CREATE, department_id=clean.get("department_id"))
    _validate_marketing_scope(db, resource, clean, clean.get("department_id"))
    obj = model()
    if resource == "requests":
        clean["status"] = "Draft"
    elif resource == "fixes":
        clean["status"] = "Open"
    derived_field = DERIVED_CREATE_FIELDS.get(resource)
    if derived_field and hasattr(obj, derived_field):
        clean[derived_field] = user.id
    _require_assignee_visibility(db, resource, clean.get("assigned_to_id"), clean.get("department_id"))
    _require_assignee_visibility(db, resource, clean.get("owner_id"), clean.get("department_id"))
    _validate_linked_references(db, user, resource, clean)
    apply_payload(obj, clean)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="The requested record conflicts with an existing record or database constraint.",
        ) from exc
    log_activity(db, resource, obj.id, "created", f"Created {resource}", actor_id=user.id)
    recipients = {getattr(obj, field, None) for field in ("assigned_to_id", "owner_id")} - {None, user.id}
    for recipient in recipients:
        notify_user(db, recipient, "assignment", f"Assigned: {getattr(obj, 'title', resource)}", source_type=resource, source_id=obj.id, action_url=f"/projects/{obj.id}" if resource == "projects" else RESOURCE_URLS.get(resource))
    _commit_or_conflict(db)
    db.refresh(obj)
    return model_to_dict(obj)


@router.get("/{resource}/{item_id}")
def get_resource_authorized(resource: str, item_id: int, user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    model = get_model(resource)
    obj = fetch_or_404(db, model, item_id)
    authorize_action(db, user, resource, Action.VIEW, obj=obj)
    data = model_to_dict(obj)
    comment_rows = db.query(models.Comment).filter(models.Comment.parent_type == resource, models.Comment.parent_id == item_id).order_by(models.Comment.created_at.desc()).all()
    comments = [model_to_dict(row) for row in comment_rows]
    data["attachments"] = serialize_many(db.query(models.Attachment).filter(models.Attachment.parent_type == resource, models.Attachment.parent_id == item_id).order_by(models.Attachment.created_at.desc()).all())
    activity_rows = db.query(models.ActivityLog).filter(models.ActivityLog.entity_type == resource, models.ActivityLog.entity_id == item_id).order_by(models.ActivityLog.created_at.desc()).limit(30).all()
    person_ids = {int(row[field]) for row in [data, *comments] for field in PERSON_FIELDS if row.get(field)}
    person_ids.update(row.actor_id for row in activity_rows if row.actor_id)
    # Names only: avoid loading private account columns for every comment.
    names = dict(db.query(models.User.id, models.User.name).filter(models.User.id.in_(person_ids)).all()) if person_ids else {}
    _enrich_people(data, names)
    data["comments"] = [_enrich_people(row, names) for row in comments]
    data["activity"] = [{**model_to_dict(row), "actor_name": names.get(row.actor_id)} for row in activity_rows]
    data["allowed_actions"] = allowed_actions_for(db, user, resource, obj)
    return data


@router.patch("/{resource}/{item_id}")
def update_resource_authorized(
    resource: str,
    item_id: int,
    payload: dict[str, Any],
    user: models.User = Depends(require_user),
    db: Session = Depends(get_db),
):
    model = get_model(resource)
    # Re-read the current row *under the write lock* before comparing the
    # caller's version. PostgreSQL READ COMMITTED waits for an earlier editor,
    # then exposes its committed version; ordinary db.get() can reuse a stale
    # identity-map object instead and let two simultaneous edits both pass.
    obj = (
        db.query(model)
        .filter(model.id == item_id)
        .with_for_update()
        .populate_existing()
        .one_or_none()
    )
    if obj is None:
        raise HTTPException(status_code=404, detail="Record not found")
    previous_assignee = getattr(obj, "assigned_to_id", None)
    previous_owner = getattr(obj, "owner_id", None)
    # Do not consume the caller's request dictionary on a failed retry.
    clean_payload = dict(payload)
    expected_updated_at = clean_payload.pop("expected_updated_at", None)
    _reject_identity_fields(clean_payload)
    _reject_workflow_owned_links(resource, clean_payload)
    if expected_updated_at and hasattr(obj, "updated_at"):
        try:
            expected = as_utc(datetime.fromisoformat(str(expected_updated_at).replace("Z", "+00:00")))
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Invalid record version timestamp.")
        if as_utc(obj.updated_at) != expected:
            raise HTTPException(status_code=409, detail="This record changed after you opened it. Refresh before saving.")
    if resource in WORKFLOW_STATE_RESOURCES and "status" in clean_payload:
        raise HTTPException(status_code=405, detail="Use the canonical workflow endpoint.")
    clean = _validate_payload(resource, clean_payload, patch=True)
    # Validate authority over the original record before considering any
    # requested department reassignment. The target must not override the
    # source scope when deciding if an existing record can be edited.
    authorize_action(db, user, resource, Action.EDIT, obj=obj)
    if "department_id" in clean and clean["department_id"] != getattr(obj, "department_id", None):
        # Validate the destination independently, including an explicit null
        # destination. Non-executive users cannot move scoped records into an
        # unscoped location or to another department they do not manage.
        authorize_action(db, user, resource, Action.EDIT, department_id=clean["department_id"])
    next_department = clean.get("department_id", getattr(obj, "department_id", None))
    _validate_marketing_scope(db, resource, clean, next_department, getattr(obj, "marketing_areas", None))
    next_assignee_id = clean.get("assigned_to_id", previous_assignee)
    if next_assignee_id != previous_assignee or next_department != getattr(obj, "department_id", None):
        _require_assignee_visibility(db, resource, next_assignee_id, next_department)
    next_owner_id = clean.get("owner_id", previous_owner)
    if next_owner_id != previous_owner or next_department != getattr(obj, "department_id", None):
        _require_assignee_visibility(db, resource, next_owner_id, next_department)
    _validate_linked_references(
        db, user, resource, clean, original=obj,
        department_changed=next_department != getattr(obj, "department_id", None),
    )
    apply_payload(obj, clean, excluded={"id", "created_at", "updated_at"} | AUDIT_IDENTITY_FIELDS)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="The requested change conflicts with an existing record or database constraint.",
        ) from exc
    assignment_changes = {
        field: {"previous_id": previous, "new_id": current}
        for field, previous, current in (
            ("assigned_to_id", previous_assignee, next_assignee_id),
            ("owner_id", previous_owner, next_owner_id),
        ) if previous != current
    }
    log_activity(db, resource, obj.id, "updated", f"Updated {resource}", actor_id=user.id,
                 metadata={"assignment_changes": assignment_changes} if assignment_changes else None)
    next_assignee = getattr(obj, "assigned_to_id", None)
    recipients = {next_assignee if next_assignee != previous_assignee else None,
                  next_owner_id if next_owner_id != previous_owner else None} - {None, user.id}
    for recipient in recipients:
        notify_user(db, recipient, "assignment", f"Assigned: {getattr(obj, 'title', resource)}", source_type=resource, source_id=obj.id, action_url=f"/projects/{obj.id}" if resource == "projects" else RESOURCE_URLS.get(resource))
    _commit_or_conflict(db)
    db.refresh(obj)
    return model_to_dict(obj)


@router.post("/{resource}/{item_id}/status")
def set_status_authorized(resource: str, item_id: int, payload: StatusPayload, user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    model = get_model(resource)
    obj = fetch_or_404(db, model, item_id)
    if resource in WORKFLOW_STATE_RESOURCES:
        raise HTTPException(status_code=405, detail="Use the canonical workflow endpoint.")
    authorize_action(db, user, resource, Action.TRANSITION, obj=obj)
    if not hasattr(obj, "status") and not hasattr(obj, "review_status"):
        raise HTTPException(status_code=400, detail="Resource has no status")
    target_field = "status" if hasattr(obj, "status") else "review_status"
    setattr(obj, target_field, payload.status)
    mark_completed_if_needed(obj, payload.status)
    log_activity(db, resource, obj.id, "status", f"Status → {payload.status}", actor_id=user.id, metadata={"note": payload.note})
    _commit_or_conflict(db)
    db.refresh(obj)
    return model_to_dict(obj)


@router.post("/{resource}/{item_id}/archive")
def archive_resource_authorized(resource: str, item_id: int, reason: str = "manual", user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    model = get_model(resource)
    obj = fetch_or_404(db, model, item_id)
    authorize_action(db, user, resource, Action.ARCHIVE, obj=obj)
    if not hasattr(obj, "hidden_from_active"):
        raise HTTPException(status_code=400, detail="Resource cannot be archived")
    obj.hidden_from_active = True
    obj.archived_at = utc_now()
    obj.archive_reason = reason
    log_activity(db, resource, obj.id, "archived", reason, actor_id=user.id)
    _commit_or_conflict(db)
    db.refresh(obj)
    return model_to_dict(obj)


@router.post("/{resource}/{item_id}/comments")
def add_comment_authorized(resource: str, item_id: int, payload: CommentPayload, user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    model = get_model(resource)
    obj = fetch_or_404(db, model, item_id)
    authorize_action(db, user, resource, Action.COMMENT, obj=obj)
    comment = models.Comment(parent_type=resource, parent_id=item_id, body=payload.body, author_id=user.id, comment_type=payload.comment_type)
    db.add(comment)
    create_mentions(db, payload.body, mentioned_by_id=user.id, parent_type=resource, parent_id=item_id, action_url=RESOURCE_URLS.get(resource))
    log_activity(db, resource, item_id, "comment", payload.body[:120], actor_id=user.id)
    _commit_or_conflict(db)
    db.refresh(comment)
    return model_to_dict(comment)


@router.get("/{resource}/{item_id}/comments")
def comments_authorized(resource: str, item_id: int, user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    model = get_model(resource)
    obj = fetch_or_404(db, model, item_id)
    authorize_action(db, user, resource, Action.VIEW, obj=obj)
    return serialize_many(db.query(models.Comment).filter(models.Comment.parent_type == resource, models.Comment.parent_id == item_id).order_by(models.Comment.created_at.desc()).all())
