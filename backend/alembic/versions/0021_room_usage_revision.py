"""Version actual room usage and link approved supplemental usage or return."""
from alembic import op
import sqlalchemy as sa
revision="0021_room_usage_revision"
down_revision="0020_room_usage"
branch_labels=None
depends_on=None
def upgrade():
    op.add_column("room_usage_drafts",sa.Column("configuration_revision",sa.Integer(),nullable=True))
    op.add_column("room_usage_drafts",sa.Column("approved_by_role",sa.String(40),nullable=True))
    op.create_table("room_usage_revisions",
        sa.Column("turnover_id",sa.Integer(),sa.ForeignKey("room_turnovers.id"),primary_key=True),
        sa.Column("revision",sa.Integer(),primary_key=True),
        sa.Column("mode",sa.String(20),nullable=False),
        sa.Column("reason",sa.String(300),nullable=False),
        sa.Column("configuration_revision",sa.Integer(),nullable=False),
        sa.Column("submitted_by_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("submitted_by_name",sa.String(180),nullable=False),
        sa.Column("lines_json",sa.Text(),nullable=False),
        sa.Column("status",sa.String(20),nullable=False),
        sa.Column("approved_by_id",sa.Integer(),sa.ForeignKey("users.id")),
        sa.Column("approved_by_name",sa.String(180)),
        sa.Column("approved_by_role",sa.String(40)),
        sa.Column("inventory_record_id",sa.String(36)),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False))
def downgrade():
    op.drop_table("room_usage_revisions")
    op.drop_column("room_usage_drafts","configuration_revision")
    op.drop_column("room_usage_drafts","approved_by_role")
