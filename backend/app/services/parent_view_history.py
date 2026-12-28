"""Minimal named parent overview open timestamps; no device or screen data."""
from datetime import timedelta

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from .. import models
from ..clock import as_utc
from .parent_resort_overview import ROLE, approved_parent_ids, parent_viewer_is_isolated

ENTITY = "parent-overview-viewer"
ACTION = "opened"
THROTTLE = timedelta(minutes=2)


def _last(db, user_id):
    return db.query(func.max(models.ActivityLog.created_at)).filter(
        models.ActivityLog.entity_type == ENTITY, models.ActivityLog.entity_id == user_id,
        models.ActivityLog.actor_id == user_id, models.ActivityLog.action == ACTION).scalar()


def record_open(db, user, now):
    # Only called after a successful authorized parent projection. Recheck the
    # named grant; polling requests never call this helper. Audit failure may
    # not prevent seeing the otherwise valid overview.
    try:
        if not parent_viewer_is_isolated(db, user):
            return
        last = _last(db, user.id)
        if last is not None and now - as_utc(last) < THROTTLE:
            return
        db.add(models.ActivityLog(entity_type=ENTITY, entity_id=user.id,
                                  actor_id=user.id, action=ACTION, message=None,
                                  metadata_json=None, created_at=now))
        db.commit()
    except SQLAlchemyError:
        db.rollback()


def owner_viewer_activity(db):
    """Caller must establish exact current owner role; never expose to viewer/admin."""
    ids = approved_parent_ids()
    if not ids:
        return []
    users = db.query(models.User).filter(models.User.id.in_(ids), models.User.role == ROLE).order_by(models.User.name).all()
    result = []
    for user in users:
        last = _last(db, user.id)
        result.append({"user_id": user.id, "name": user.name,
                       "last_login_at": as_utc(user.last_login_at).isoformat() if user.last_login_at else None,
                       "last_overview_opened_at": as_utc(last).isoformat() if last else None})
    return result
