"""Pool admission counts are immutable operational evidence, not financial records."""
from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, String, UniqueConstraint

from .clock import UTCDateTime
from .database import Base


class PoolAdmissionWindow(Base):
    __tablename__ = "pool_admission_windows"

    key = Column(String(64), primary_key=True)
    business_date = Column(String(10), nullable=False, index=True)
    starts_at = Column(UTCDateTime, nullable=False)
    ends_at = Column(UTCDateTime, nullable=False)
    submit_until = Column(UTCDateTime, nullable=False)
    security_revision = Column(Integer, nullable=False, default=0)
    reception_revision = Column(Integer, nullable=False, default=0)
    __table_args__ = (
        CheckConstraint("starts_at < ends_at AND ends_at <= submit_until", name="ck_pool_window_times"),
        CheckConstraint("security_revision >= 0 AND reception_revision >= 0", name="ck_pool_window_revisions"),
    )


class PoolAdmissionEvent(Base):
    __tablename__ = "pool_admission_events"

    id = Column(Integer, primary_key=True)
    window_key = Column(String(64), ForeignKey("pool_admission_windows.key"), nullable=False, index=True)
    side = Column(String(12), nullable=False)
    revision = Column(Integer, nullable=False)
    request_id = Column(String(36), nullable=False, unique=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    actor_staff_id = Column(String(120), nullable=False)
    actor_name = Column(String(120), nullable=False)
    reception_session_id = Column(Integer, ForeignKey("reception_work_sessions.id"))
    action = Column(String(24), nullable=False)
    category = Column(String(40))
    delta = Column(Integer, nullable=False)
    reason = Column(String(500), nullable=False)
    recorded_at = Column(UTCDateTime, nullable=False)
    __table_args__ = (
        UniqueConstraint("window_key", "side", "revision", name="uq_pool_count_revision"),
        CheckConstraint("side IN ('security','reception')", name="ck_pool_count_side"),
        CheckConstraint("revision > 0", name="ck_pool_count_revision"),
        CheckConstraint(
            "(action = 'submit' AND delta = 0 AND category IS NULL) OR "
            "(action IN ('change','owner_correction') AND category IS NOT NULL AND delta <> 0 AND delta BETWEEN -100 AND 100)",
            name="ck_pool_count_action",
        ),
    )
