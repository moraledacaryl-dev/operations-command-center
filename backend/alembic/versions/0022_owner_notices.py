"""Add owner notices and private recipient response history."""
from alembic import context, op
import sqlalchemy as sa

revision = "0022_owner_notices"
down_revision = "0021_room_usage_revision"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "owner_notices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("checklist", sa.JSON(), nullable=False),
        sa.Column("link_url", sa.String(800)),
        sa.Column("video_url", sa.String(800)),
        sa.Column("target_kind", sa.String(20), nullable=False),
        sa.Column("target_value", sa.String(100)),
        sa.Column("target_label", sa.String(120), nullable=False),
        sa.Column("track_recipients", sa.Boolean(), nullable=False),
        sa.Column("urgent", sa.Boolean(), nullable=False),
        sa.Column("due_on", sa.String(10)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("archived_by_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_owner_notices_expires_at", "owner_notices", ["expires_at"])
    op.create_table(
        "owner_notice_recipients",
        sa.Column("notice_id", sa.Integer(), sa.ForeignKey("owner_notices.id"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("recipient_name", sa.String(120), nullable=False),
        sa.Column("tracked", sa.Boolean(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True)),
        sa.Column("seen_name", sa.String(120)),
        sa.Column("seen_staff_id", sa.String(160)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("completed_name", sa.String(120)),
        sa.Column("completed_staff_id", sa.String(160)),
    )
    op.create_index("ix_owner_notice_recipients_user_id", "owner_notice_recipients", ["user_id"])


def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Owner notice downgrade requires an online audit history check.")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text("LOCK TABLE owner_notice_recipients, owner_notices IN ACCESS EXCLUSIVE MODE"))
    if bind.execute(sa.text("SELECT 1 FROM owner_notices LIMIT 1")).first():
        raise RuntimeError("Owner notice history exists. Preserve the database and use a forward fix.")
    op.drop_table("owner_notice_recipients")
    op.drop_table("owner_notices")
