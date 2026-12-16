"""Personel hakediş: tamamlanan iş emrinde personel başına servis ücreti ve değişiklik geçmişi."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261216_01"
down_revision = "20261215_03"
branch_labels = depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade():
    op.create_table(
        "personnel_payments",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("work_order_id", UUID, sa.ForeignKey("work_orders.id"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("work_order_id", "user_id", name="uq_personnel_payment_work_order_user"),
        sa.CheckConstraint("amount >= 0", name="ck_personnel_payment_amount"),
    )
    op.create_index("ix_personnel_payments_tenant_id", "personnel_payments", ["tenant_id"])
    op.create_index("ix_personnel_payments_work_order_id", "personnel_payments", ["work_order_id"])
    op.create_index("ix_personnel_payments_user_id", "personnel_payments", ["user_id"])

    op.create_table(
        "personnel_payment_changes",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("work_order_id", UUID, sa.ForeignKey("work_orders.id"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("old_amount", sa.Numeric(12, 2), nullable=True),
        sa.Column("new_amount", sa.Numeric(12, 2), nullable=True),
        sa.Column("changed_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_personnel_payment_changes_tenant_id", "personnel_payment_changes", ["tenant_id"])
    op.create_index("ix_personnel_payment_changes_work_order_id", "personnel_payment_changes", ["work_order_id"])


def downgrade():
    op.drop_table("personnel_payment_changes")
    op.drop_table("personnel_payments")
