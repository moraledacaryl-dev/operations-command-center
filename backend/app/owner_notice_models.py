"""Owner communications with private per-recipient delivery and response history."""
from sqlalchemy import Boolean, Column, ForeignKey, Integer, JSON, String, Text

from .clock import UTCDateTime
from .database import Base
from .models import TimestampMixin


class OwnerNotice(Base, TimestampMixin):
    __tablename__ = "owner_notices"

    id = Column(Integer, primary_key=True)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String(160), nullable=False)
    message = Column(Text, nullable=False)
    checklist = Column(JSON, nullable=False)
    link_url = Column(String(800))
    video_url = Column(String(800))
    target_kind = Column(String(20), nullable=False)
    target_value = Column(String(100))
    target_label = Column(String(120), nullable=False)
    track_recipients = Column(Boolean, nullable=False)
    urgent = Column(Boolean, nullable=False)
    due_on = Column(String(10))
    expires_at = Column(UTCDateTime, nullable=False, index=True)
    archived_at = Column(UTCDateTime)
    archived_by_id = Column(Integer, ForeignKey("users.id"))


class OwnerNoticeRecipient(Base):
    __tablename__ = "owner_notice_recipients"

    notice_id = Column(Integer, ForeignKey("owner_notices.id"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True, index=True)
    recipient_name = Column(String(120), nullable=False)
    tracked = Column(Boolean, nullable=False)
    seen_at = Column(UTCDateTime)
    seen_name = Column(String(120))
    seen_staff_id = Column(String(160))
    completed_at = Column(UTCDateTime)
    completed_name = Column(String(120))
    completed_staff_id = Column(String(160))
