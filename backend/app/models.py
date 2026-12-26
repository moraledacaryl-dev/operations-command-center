from sqlalchemy import BigInteger, CheckConstraint, Boolean, Column, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from .clock import UTCDateTime as DateTime, utc_now
from .database import Base


class TimestampMixin:
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class ArchiveMixin:
    completed_at = Column(DateTime, nullable=True)
    archived_at = Column(DateTime, nullable=True)
    hidden_from_active = Column(Boolean, default=False, nullable=False)
    archive_reason = Column(String(120), nullable=True)


class Department(Base, TimestampMixin):
    __tablename__ = "departments"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), unique=True, nullable=False)
    short_name = Column(String(40), nullable=True)
    users = relationship("User", back_populates="department")
    memberships = relationship("UserDepartment", back_populates="department", cascade="all, delete-orphan")


class UserDepartment(Base, TimestampMixin):
    __tablename__ = "user_departments"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=False)
    is_primary = Column(Boolean, default=False, nullable=False)
    role_override = Column(String(40), nullable=True)
    user = relationship("User", back_populates="department_memberships")
    department = relationship("Department", back_populates="memberships")


class User(Base, TimestampMixin):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(160), unique=True, nullable=True)
    password_hash = Column(String(255), nullable=True)
    password_set_at = Column(DateTime, nullable=True)
    must_change_password = Column(Boolean, nullable=False, default=False, server_default="false")
    last_login_at = Column(DateTime, nullable=True)
    role = Column(String(40), default="manager", nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    department = relationship("Department", back_populates="users")
    department_memberships = relationship("UserDepartment", back_populates="user", cascade="all, delete-orphan")


class RoomArea(Base, TimestampMixin):
    __tablename__ = "rooms_areas"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    kind = Column(String(20), default="room", nullable=False)
    status = Column(String(40), default="active", nullable=False)
    note = Column(Text, nullable=True)


class RoomStay(Base):
    """Front Desk's record of a guest's arrival and departure in one room."""
    __tablename__ = "room_stays"
    id = Column(Integer, primary_key=True)
    room_area_id = Column(Integer, ForeignKey("rooms_areas.id"), nullable=False)
    checked_in_at = Column(DateTime, nullable=False, default=utc_now)
    checked_in_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    checked_out_at = Column(DateTime, nullable=True)
    checked_out_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    voided_at = Column(DateTime, nullable=True)
    voided_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    __table_args__ = (
        Index("uq_room_stays_active_room", "room_area_id", unique=True,
              sqlite_where=checked_out_at.is_(None) & voided_at.is_(None), postgresql_where=checked_out_at.is_(None) & voided_at.is_(None)),
        Index("ix_room_stays_room_id", "room_area_id", "id"),
    )


class RoomStayCorrection(Base):
    __tablename__ = "room_stay_corrections"
    id = Column(Integer, primary_key=True)
    stay_id = Column(Integer, ForeignKey("room_stays.id"), nullable=False)
    action = Column(String(32), nullable=False)
    reason = Column(Text, nullable=False)
    previous_at = Column(DateTime, nullable=True)
    previous_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    corrected_at = Column(DateTime, nullable=False, default=utc_now)
    corrected_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)


class RoomTurnover(Base, TimestampMixin):
    """Manual housekeeping clearance for a single room on one service date.

    This does not represent a Beds24 reservation or override PMS occupancy.
    """
    __tablename__ = "room_turnovers"
    id = Column(Integer, primary_key=True)
    room_area_id = Column(Integer, ForeignKey("rooms_areas.id"), nullable=False)
    service_date = Column(String(10), nullable=False)
    cycle = Column(Integer, default=1, nullable=False)
    status = Column(String(32), default="Needs cleaning", nullable=False)
    source = Column(String(24), default="manual", nullable=False)
    vacated_confirmed = Column(Boolean, default=False, nullable=False)
    vacated_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    vacated_at = Column(DateTime, nullable=True)
    rework_note = Column(Text, nullable=True)
    items_json = Column(Text, nullable=False)
    started_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    submitted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    inspected_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    inspected_at = Column(DateTime, nullable=True)
    __table_args__ = (
        UniqueConstraint("room_area_id", "service_date", "cycle", name="uq_room_turnover_cycle"),
    )


class Project(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    start_date = Column(DateTime, nullable=True)
    due_date = Column(DateTime, nullable=True)
    status = Column(String(40), default="Planned", nullable=False)
    priority = Column(String(20), default="Normal", nullable=False)
    note = Column(Text, nullable=True)


class Task(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    linked_guest_note_id = Column(Integer, ForeignKey("guest_notes.id"), nullable=True)
    linked_fix_id = Column(Integer, ForeignKey("fixes.id"), nullable=True)
    linked_post_id = Column(Integer, ForeignKey("posts.id"), nullable=True)
    marketing_areas = Column(JSON, nullable=True)
    due_date = Column(DateTime, nullable=True)
    status = Column(String(40), default="To Do", nullable=False)
    priority = Column(String(20), default="Normal", nullable=False)
    note = Column(Text, nullable=True)


class ShiftNote(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "shift_notes"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    shift = Column(String(40), nullable=True)
    category = Column(String(40), nullable=True)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    submitted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    urgency = Column(String(20), default="Normal", nullable=False)
    status = Column(String(40), default="New", nullable=False)
    note = Column(Text, nullable=True)
    linked_task_id = Column(Integer, ForeignKey("tasks.id"), nullable=True)
    linked_guest_note_id = Column(Integer, ForeignKey("guest_notes.id"), nullable=True)
    linked_fix_id = Column(Integer, ForeignKey("fixes.id"), nullable=True)
    seen_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    seen_at = Column(DateTime, nullable=True)


class GuestNote(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "guest_notes"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    room_area_id = Column(Integer, ForeignKey("rooms_areas.id"), nullable=True)
    guest_name = Column(String(120), nullable=True)
    issue_type = Column(String(40), nullable=True)
    urgency = Column(String(20), default="Normal", nullable=False)
    status = Column(String(40), default="Open", nullable=False)
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    action_taken = Column(Text, nullable=True)
    follow_up_date = Column(DateTime, nullable=True)
    note = Column(Text, nullable=True)
    linked_task_id = Column(Integer, ForeignKey("tasks.id"), nullable=True)
    linked_fix_id = Column(Integer, ForeignKey("fixes.id"), nullable=True)


class Fix(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "fixes"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    room_area_id = Column(Integer, ForeignKey("rooms_areas.id"), nullable=True)
    problem = Column(Text, nullable=True)
    urgency = Column(String(20), default="Normal", nullable=False)
    status = Column(String(40), default="Open", nullable=False)
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reported_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    verified_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    note = Column(Text, nullable=True)
    linked_guest_note_id = Column(Integer, ForeignKey("guest_notes.id"), nullable=True)
    linked_task_id = Column(Integer, ForeignKey("tasks.id"), nullable=True)


class Post(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "posts"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    platform = Column(String(40), nullable=True)
    post_date = Column(DateTime, nullable=True)
    content_type = Column(String(40), nullable=True)
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    campaign = Column(String(120), nullable=True)
    marketing_areas = Column(JSON, nullable=True)
    status = Column(String(40), default="Idea", nullable=False)
    caption = Column(Text, nullable=True)
    final_url = Column(Text, nullable=True)
    results_json = Column(Text, nullable=True)
    note = Column(Text, nullable=True)


class PostVersion(Base, TimestampMixin):
    __tablename__ = "post_versions"
    id = Column(Integer, primary_key=True)
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False)
    version_no = Column(Integer, nullable=False)
    filename = Column(String(220), nullable=True)
    file_url = Column(Text, nullable=True)
    caption_snapshot = Column(Text, nullable=True)
    note = Column(Text, nullable=True)
    uploaded_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    is_current = Column(Boolean, default=True, nullable=False)
    __table_args__ = (UniqueConstraint("post_id", "version_no", name="uq_post_version_number"),)


class Approval(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "approvals"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    source_type = Column(String(40), nullable=True)
    source_id = Column(Integer, nullable=True)
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    status = Column(String(40), default="Pending", nullable=False)
    priority = Column(String(20), default="Normal", nullable=False)
    decision_note = Column(Text, nullable=True)
    decided_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    decided_at = Column(DateTime, nullable=True)
    note = Column(Text, nullable=True)


class Memo(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "memos"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    message = Column(Text, nullable=True)
    status = Column(String(40), default="Open", nullable=False)
    expiry_date = Column(DateTime, nullable=True)
    must_ack = Column(Boolean, default=False, nullable=False)


class Submission(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "submissions"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    source_app = Column(String(40), default="command_center", nullable=False)
    source_type = Column(String(40), nullable=True)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    submitted_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    submitted_at = Column(DateTime, default=utc_now, nullable=False)
    requires_review = Column(Boolean, default=True, nullable=False)
    review_status = Column(String(40), default="New", nullable=False)
    reviewed_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    payload_json = Column(Text, nullable=True)
    linked_task_id = Column(Integer, ForeignKey("tasks.id"), nullable=True)
    linked_guest_note_id = Column(Integer, ForeignKey("guest_notes.id"), nullable=True)
    linked_fix_id = Column(Integer, ForeignKey("fixes.id"), nullable=True)
    linked_post_id = Column(Integer, ForeignKey("posts.id"), nullable=True)
    linked_room_area_id = Column(Integer, ForeignKey("rooms_areas.id"), nullable=True)
    note = Column(Text, nullable=True)


class ExternalReviewItem(Base, TimestampMixin):
    __tablename__ = "external_review_items"
    id = Column(Integer, primary_key=True)
    external_source = Column(String(80), nullable=False)
    external_id = Column(String(200), nullable=False)
    event_type = Column(String(120), nullable=False)
    source_app = Column(String(80), nullable=False)
    source_record_type = Column(String(120), nullable=True)
    source_record_id = Column(String(120), nullable=True)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    title = Column(String(180), nullable=False)
    summary = Column(Text, nullable=True)
    priority = Column(String(20), default="Normal", nullable=False)
    status = Column(String(40), default="For Review", nullable=False)
    payload_json = Column(Text, nullable=True)
    linked_task_id = Column(Integer, ForeignKey("tasks.id"), nullable=True)
    linked_approval_id = Column(Integer, ForeignKey("approvals.id"), nullable=True)
    __table_args__ = (UniqueConstraint("external_source", "external_id", name="uq_external_review_item_external_event"),)


class Request(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "requests"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    requested_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    request_type = Column(String(60), default="General", nullable=False)
    urgency = Column(String(20), default="Normal", nullable=False)
    status = Column(String(40), default="Draft", nullable=False)
    reason = Column(Text, nullable=True)
    decision = Column(Text, nullable=True)
    linked_task_id = Column(Integer, ForeignKey("tasks.id"), nullable=True)
    linked_project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    external_accounting_ref = Column(String(180), nullable=True)
    note = Column(Text, nullable=True)


class TalkMessage(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "talk_messages"
    id = Column(Integer, primary_key=True)
    parent_type = Column(String(40), default="department", nullable=False)
    parent_id = Column(Integer, nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    message_type = Column(String(40), default="Update", nullable=False)
    body = Column(Text, nullable=False)
    status = Column(String(40), default="Open", nullable=False)


class DepartmentDoc(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "department_docs"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    doc_type = Column(String(40), default="SOP", nullable=False)
    body = Column(Text, nullable=True)
    status = Column(String(40), default="Active", nullable=False)


class RoutineTemplate(Base, TimestampMixin, ArchiveMixin):
    __tablename__ = "routine_templates"
    id = Column(Integer, primary_key=True)
    title = Column(String(180), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    assigned_to_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    frequency = Column(String(40), default="Weekly", nullable=False)
    checklist = Column(Text, nullable=True)
    status = Column(String(40), default="Active", nullable=False)
    priority = Column(String(20), default="Normal", nullable=False)
    last_generated_at = Column(DateTime, nullable=True)


class Comment(Base, TimestampMixin):
    __tablename__ = "comments"
    id = Column(Integer, primary_key=True)
    parent_type = Column(String(40), nullable=False)
    parent_id = Column(Integer, nullable=False)
    reply_to_id = Column(Integer, ForeignKey("comments.id"), nullable=True, index=True)
    comment_type = Column(String(40), default="General", nullable=False)
    body = Column(Text, nullable=False)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=True)


class Attachment(Base, TimestampMixin):
    __tablename__ = "attachments"
    id = Column(Integer, primary_key=True)
    parent_type = Column(String(40), nullable=False)
    parent_id = Column(Integer, nullable=False)
    filename = Column(String(220), nullable=False)
    file_url = Column(Text, nullable=True)
    mime_type = Column(String(120), nullable=True)
    version_no = Column(Integer, nullable=True)
    uploaded_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)


class ActivityLog(Base):
    __tablename__ = "activity_logs"
    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(Integer, nullable=False)
    action = Column(String(80), nullable=False)
    message = Column(Text, nullable=True)
    metadata_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)


class ProjectCommentVote(Base, TimestampMixin):
    __tablename__ = "project_comment_votes"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_project_comment_vote"),)
    id = Column(Integer, primary_key=True)
    comment_id = Column(Integer, ForeignKey("comments.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)


class ProjectBudget(Base, TimestampMixin):
    __tablename__ = "project_budgets"
    __table_args__ = (CheckConstraint("limit_cents >= 0", name="ck_project_budget_nonnegative"),)
    project_id = Column(Integer, ForeignKey("projects.id"), primary_key=True)
    limit_cents = Column(Integer, nullable=True)
    version = Column(Integer, default=1, nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)


class ProjectPurchaseItem(Base, TimestampMixin):
    __tablename__ = "project_purchase_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_project_purchase_quantity"),
        CheckConstraint("unit_price_cents >= 0", name="ck_project_purchase_price"),
        CheckConstraint("actual_total_cents >= 0", name="ck_project_purchase_actual"),
        CheckConstraint("status IN ('Suggested', 'Planned', 'Purchased', 'Declined')", name="ck_project_purchase_status"),
    )
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    source_comment_id = Column(Integer, ForeignKey("comments.id"), nullable=True)
    name = Column(String(180), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    unit_price_cents = Column(Integer, nullable=True)
    actual_total_cents = Column(Integer, nullable=True)
    category = Column(String(60), nullable=False, default="Other")
    note = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="Suggested")
    proposed_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    version = Column(Integer, nullable=False, default=1)


class DeliveryReceiverGrant(Base):
    """Explicit current entitlement for a named Operations user, not an Inventory account."""
    __tablename__ = "delivery_receiver_grants"
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False)
    revision = Column(Integer, nullable=False, default=1)
    updated_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utc_now)


class DeliveryReceiverGrantAudit(Base):
    __tablename__ = "delivery_receiver_grant_audit"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    enabled = Column(Boolean, nullable=False)
    revision = Column(Integer, nullable=False)
    updated_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    updated_at = Column(DateTime, nullable=False, default=utc_now)
    __table_args__ = (UniqueConstraint("user_id", "revision", name="uq_delivery_receiver_audit_revision"),)

class StaffSupplyPurchase(Base):
    __tablename__='staff_supply_purchases'
    id=Column(Integer,primary_key=True)
    submitted_by_id=Column(Integer,ForeignKey('users.id'),nullable=False)
    item_description=Column(Text,nullable=False)
    actual_amount=Column(String(32),nullable=False) # fixed Decimal text, no float rounding
    paid=Column(Boolean,nullable=False)
    receipt_reference=Column(Text,nullable=False)
    supplier_name=Column(String(180),nullable=True)
    payment_reference=Column(String(180),nullable=True)
    client_reference=Column(String(80),nullable=False)
    status=Column(String(20),nullable=False,default='pending_review')
    reviewer_id=Column(Integer,ForeignKey('users.id'),nullable=True)
    review_note=Column(Text,nullable=True)
    reviewed_at=Column(DateTime,nullable=True)
    created_at=Column(DateTime,nullable=False,default=utc_now)
    __table_args__=(UniqueConstraint('submitted_by_id','client_reference',name='uq_staff_supply_purchase_client_ref'),)


class RoomUsageDraft(Base, TimestampMixin):
    """Immutable actual consumables after lead approval starts."""
    __tablename__ = "room_usage_drafts"
    configuration_revision = Column(Integer, nullable=True)
    turnover_id = Column(Integer, ForeignKey("room_turnovers.id"), primary_key=True)
    submitted_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    submitted_by_name = Column(String(180), nullable=False)
    lines_json = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="Draft")
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_by_name = Column(String(180), nullable=True)
    approved_by_role = Column(String(40), nullable=True)
    inventory_record_id = Column(String(36), nullable=True)

class RoomUsageRevision(Base, TimestampMixin):
    """Actual additional consumables or returned unused material, linked to initial issue."""
    __tablename__ = "room_usage_revisions"
    turnover_id = Column(Integer, ForeignKey("room_turnovers.id"), primary_key=True)
    revision = Column(Integer, primary_key=True)
    mode = Column(String(20), nullable=False)
    reason = Column(String(300), nullable=False)
    configuration_revision = Column(Integer, nullable=False)
    submitted_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    submitted_by_name = Column(String(180), nullable=False)
    lines_json = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="Draft")
    approved_by_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_by_name = Column(String(180), nullable=True)
    approved_by_role = Column(String(40), nullable=True)
    inventory_record_id = Column(String(36), nullable=True)


class ReceptionWorkSession(Base):
    """Named Operations work session; not a payroll clock or Accounting close."""
    __tablename__ = "reception_work_sessions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    employee_name = Column(String(120), nullable=False)
    staff_source_id = Column(String(160), nullable=True)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=False)
    start_request_id = Column(String(36), nullable=False)
    started_at = Column(DateTime, nullable=False)
    ended_at = Column(DateTime, nullable=True)
    handover_note_id = Column(Integer, ForeignKey("shift_notes.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "start_request_id", name="uq_reception_start_request"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ck_reception_session_times"),
        Index("uq_reception_open_user", "user_id", unique=True,
              sqlite_where=ended_at.is_(None), postgresql_where=ended_at.is_(None)),
    )

class ReceptionCashCustody(Base):
    """One named work session holding one explicitly configured physical drawer."""
    __tablename__ = "reception_cash_custody"
    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("reception_work_sessions.id"), nullable=False, unique=True)
    drawer_code = Column(String(80), nullable=False)
    drawer_label = Column(String(120), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    employee_name = Column(String(120), nullable=False)
    staff_source_id = Column(String(19), nullable=False)
    claimed_at = Column(DateTime, nullable=False)
    released_at = Column(DateTime, nullable=True)
    __table_args__ = (
        CheckConstraint("released_at IS NULL OR released_at >= claimed_at", name="ck_reception_cash_custody_times"),
        Index("uq_reception_cash_open_drawer", "drawer_code", unique=True,
              sqlite_where=released_at.is_(None), postgresql_where=released_at.is_(None)),
    )


class ReceptionCashObservation(Base):
    """Immutable actual physical count; never a ledger balance or reconciliation."""
    __tablename__ = "reception_cash_observations"
    id = Column(Integer, primary_key=True)
    custody_id = Column(Integer, ForeignKey("reception_cash_custody.id"), nullable=False)
    kind = Column(String(10), nullable=False)
    request_id = Column(String(36), nullable=False)
    payload_sha256 = Column(String(64), nullable=False)
    amount_centavos = Column(BigInteger, nullable=False)
    currency = Column(String(3), nullable=False)
    property_day = Column(String(10), nullable=False)
    recorded_at = Column(DateTime, nullable=False)
    __table_args__ = (
        UniqueConstraint("custody_id", "kind", name="uq_reception_cash_kind"),
        UniqueConstraint("custody_id", "request_id", name="uq_reception_cash_request"),
        CheckConstraint("kind IN ('opening','closing')", name="ck_reception_cash_kind"),
        CheckConstraint("currency = 'PHP'", name="ck_reception_cash_currency"),
        CheckConstraint("amount_centavos >= 0 AND amount_centavos <= 999999999999",
                        name="ck_reception_cash_centavos"),
    )
