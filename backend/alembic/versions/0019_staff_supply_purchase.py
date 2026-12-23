"""Separate named staff supply purchase submission and owner review."""
from alembic import op
import sqlalchemy as sa
revision='0019_staff_supply_purchase'
down_revision='0018_delivery_receiver_grants'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('staff_supply_purchases',sa.Column('id',sa.Integer,primary_key=True),sa.Column('submitted_by_id',sa.Integer,sa.ForeignKey('users.id'),nullable=False),sa.Column('item_description',sa.Text,nullable=False),sa.Column('actual_amount',sa.String(32),nullable=False),sa.Column('paid',sa.Boolean,nullable=False),sa.Column('receipt_reference',sa.Text,nullable=False),sa.Column('supplier_name',sa.String(180),nullable=True),sa.Column('payment_reference',sa.String(180),nullable=True),sa.Column('client_reference',sa.String(80),nullable=False),sa.Column('status',sa.String(20),nullable=False),sa.Column('reviewer_id',sa.Integer,sa.ForeignKey('users.id'),nullable=True),sa.Column('review_note',sa.Text,nullable=True),sa.Column('reviewed_at',sa.DateTime(timezone=True),nullable=True),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('submitted_by_id','client_reference',name='uq_staff_supply_purchase_client_ref'))

def downgrade():
    if op.get_context().as_sql:raise RuntimeError('Offline downgrade cannot verify staff purchase evidence')
    if op.get_bind().execute(sa.text('SELECT COUNT(*) FROM staff_supply_purchases')).scalar_one()>0:raise RuntimeError('Cannot downgrade: staff purchase evidence exists. Preserve records.')
    op.drop_table('staff_supply_purchases')
