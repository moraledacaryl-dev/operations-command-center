"""Staged room supplies draft; rebase down_revision to 0019_staff_supply_purchase when integrating."""
from alembic import op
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
    op.drop_table("room_usage_drafts")
