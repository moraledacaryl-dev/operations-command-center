"""Preserve immutable physical observations and one active custodian per drawer."""
from alembic import context, op
import sqlalchemy as sa

revision = "0024_reception_cash_observation"
down_revision = "0023_reception_work_sessions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reception_cash_custody",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("session_id", sa.Integer(), sa.ForeignKey("reception_work_sessions.id"), nullable=False, unique=True),
        sa.Column("drawer_code", sa.String(80), nullable=False),
        sa.Column("drawer_label", sa.String(120), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("employee_name", sa.String(120), nullable=False),
        sa.Column("staff_source_id", sa.String(19), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("released_at IS NULL OR released_at >= claimed_at", name="ck_reception_cash_custody_times"),
    )
    op.create_index("uq_reception_cash_open_drawer", "reception_cash_custody", ["drawer_code"], unique=True,
                    sqlite_where=sa.text("released_at IS NULL"), postgresql_where=sa.text("released_at IS NULL"))
    op.create_table(
        "reception_cash_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("custody_id", sa.Integer(), sa.ForeignKey("reception_cash_custody.id"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("amount_centavos", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("property_day", sa.String(10), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("custody_id", "kind", name="uq_reception_cash_kind"),
        sa.UniqueConstraint("custody_id", "request_id", name="uq_reception_cash_request"),
        sa.CheckConstraint("kind IN ('opening','closing')", name="ck_reception_cash_kind"),
        sa.CheckConstraint("currency = 'PHP'", name="ck_reception_cash_currency"),
        sa.CheckConstraint("amount_centavos >= 0 AND amount_centavos <= 999999999999",
                           name="ck_reception_cash_centavos"),
    )


def downgrade():
    if context.is_offline_mode():
        raise RuntimeError("Physical cash observation downgrade requires an online audit history check.")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text("LOCK TABLE reception_cash_custody, reception_cash_observations IN ACCESS EXCLUSIVE MODE"))
    for table in ("reception_cash_custody", "reception_cash_observations"):
        if bind.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise RuntimeError("Physical cash history exists. Preserve it and use a forward fix.")
    op.drop_table("reception_cash_observations")
    op.drop_table("reception_cash_custody")
