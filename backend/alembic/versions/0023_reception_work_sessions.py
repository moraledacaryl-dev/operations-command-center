"""Record named Reception work sessions without financial or payroll postings."""
from alembic import context, op
import sqlalchemy as sa

revision = "0023_reception_work_sessions"
down_revision = "0022_owner_notices"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reception_work_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("employee_name", sa.String(120), nullable=False),
        sa.Column("staff_source_id", sa.String(160)),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id"), nullable=False),
        sa.Column("start_request_id", sa.String(36), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("handover_note_id", sa.Integer(), sa.ForeignKey("shift_notes.id")),
        sa.UniqueConstraint("user_id", "start_request_id", name="uq_reception_start_request"),
        sa.CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ck_reception_session_times"),
    )
    op.create_index("uq_reception_open_user", "reception_work_sessions", ["user_id"], unique=True,
                    sqlite_where=sa.text("ended_at IS NULL"),
                    postgresql_where=sa.text("ended_at IS NULL"))


def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Reception work session downgrade requires an online audit history check.")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text("LOCK TABLE reception_work_sessions IN ACCESS EXCLUSIVE MODE"))
    if bind.execute(sa.text("SELECT 1 FROM reception_work_sessions LIMIT 1")).first():
        raise RuntimeError("Reception work session history exists. Preserve it and use a forward fix.")
    op.drop_table("reception_work_sessions")
