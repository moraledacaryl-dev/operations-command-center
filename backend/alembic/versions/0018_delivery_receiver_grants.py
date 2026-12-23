"""Explicit owner-managed receipt entitlement for existing Operations users."""
from alembic import op
import sqlalchemy as sa

revision = "0018_delivery_receiver_grants"
down_revision = "0017_password_change_required"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("delivery_receiver_grants",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("updated_by_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("delivery_receiver_grant_audit",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("updated_by_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "revision", name="uq_delivery_receiver_audit_revision"))


def downgrade():
    if op.get_context().as_sql:raise RuntimeError('Offline downgrade cannot verify delivery access audit')
    conn=op.get_bind()
    if any(conn.execute(sa.text('SELECT COUNT(*) FROM '+table)).scalar_one()>0 for table in ('delivery_receiver_grant_audit','delivery_receiver_grants')):raise RuntimeError('Cannot downgrade: delivery access audit exists. Preserve records.')
    op.drop_table("delivery_receiver_grant_audit")
    op.drop_table("delivery_receiver_grants")
