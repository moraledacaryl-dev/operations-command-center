"""Staged room supplies draft; rebase down_revision to 0019_staff_supply_purchase when integrating."""
from alembic import op, context
import sqlalchemy as sa
revision="0020_room_usage"
down_revision="0019_staff_supply_purchase"
branch_labels=None
depends_on=None

def upgrade():
    op.create_table("room_usage_drafts",
        sa.Column("turnover_id",sa.Integer(),sa.ForeignKey("room_turnovers.id"),primary_key=True),
        sa.Column("submitted_by_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("submitted_by_name",sa.String(180),nullable=False),
        sa.Column("lines_json",sa.Text(),nullable=False),
        sa.Column("status",sa.String(20),nullable=False),
        sa.Column("approved_by_id",sa.Integer(),sa.ForeignKey("users.id")),
        sa.Column("approved_by_name",sa.String(180)),
        sa.Column("inventory_record_id",sa.String(36)),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False))

def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Room usage downgrade requires online database inspection; preserve all audit records.")
    connection=op.get_bind()
    if connection.dialect.name=="postgresql":
        connection.execute(sa.text("LOCK TABLE room_usage_drafts IN ACCESS EXCLUSIVE MODE"))
    if connection.execute(sa.text("SELECT 1 FROM room_usage_drafts LIMIT 1")).first() is not None:
        raise RuntimeError("Cannot downgrade room usage: room_usage_drafts contains records or audit metadata. Preserve the database and use a forward fix.")
    op.drop_table("room_usage_drafts")
