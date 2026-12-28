"""Independent pool admission evidence. No payment or inventory mutations."""
from alembic import context, op
import sqlalchemy as sa

revision = "0025_pool_admission_counts"
down_revision = "0024_reception_cash_observation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pool_admission_windows",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("business_date", sa.String(10), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submit_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("security_revision", sa.Integer(), nullable=False),
        sa.Column("reception_revision", sa.Integer(), nullable=False),
        sa.CheckConstraint("starts_at < ends_at AND ends_at <= submit_until", name="ck_pool_window_times"),
        sa.CheckConstraint("security_revision >= 0 AND reception_revision >= 0", name="ck_pool_window_revisions"),
    )
    op.create_index("ix_pool_admission_windows_business_date", "pool_admission_windows", ["business_date"])
    op.create_table(
        "pool_admission_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("window_key", sa.String(64), sa.ForeignKey("pool_admission_windows.key"), nullable=False),
        sa.Column("side", sa.String(12), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False, unique=True),
        sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("actor_staff_id", sa.String(120), nullable=False),
        sa.Column("actor_name", sa.String(120), nullable=False),
        sa.Column("reception_session_id", sa.Integer(), sa.ForeignKey("reception_work_sessions.id")),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("category", sa.String(40)),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("window_key", "side", "revision", name="uq_pool_count_revision"),
        sa.CheckConstraint("side IN ('security','reception')", name="ck_pool_count_side"),
        sa.CheckConstraint("revision > 0", name="ck_pool_count_revision"),
        sa.CheckConstraint(
            "(action = 'submit' AND delta = 0 AND category IS NULL) OR "
            "(action IN ('change','owner_correction') AND category IS NOT NULL AND delta <> 0 AND delta BETWEEN -100 AND 100)",
            name="ck_pool_count_action",
        ),
    )
    op.create_index("ix_pool_admission_events_window_key", "pool_admission_events", ["window_key"])


def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Pool admission downgrade requires an online audit history check.")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text("LOCK TABLE pool_admission_windows, pool_admission_events IN ACCESS EXCLUSIVE MODE"))
    for table in ("pool_admission_events", "pool_admission_windows"):
        if bind.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise RuntimeError("Pool admission history exists. Preserve it and use a forward fix.")
    op.drop_table("pool_admission_events")
    op.drop_table("pool_admission_windows")
