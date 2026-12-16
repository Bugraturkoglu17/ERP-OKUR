"""Personel hakediş: programa giriş hesabı olmayan çalışanlar (personnel_workers)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261216_02"
down_revision = "20261216_01"
branch_labels = depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade():
    op.create_table(
        "personnel_workers",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_personnel_workers_tenant_id", "personnel_workers", ["tenant_id"])

    op.alter_column("personnel_payments", "user_id", existing_type=UUID, nullable=True)
    op.add_column("personnel_payments", sa.Column("worker_id", UUID, sa.ForeignKey("personnel_workers.id"), nullable=True))
    op.create_index("ix_personnel_payments_worker_id", "personnel_payments", ["worker_id"])
    op.create_unique_constraint("uq_personnel_payment_work_order_worker", "personnel_payments", ["work_order_id", "worker_id"])
    op.create_check_constraint("ck_personnel_payment_person", "personnel_payments", "(user_id IS NULL) <> (worker_id IS NULL)")

    op.alter_column("personnel_payment_changes", "user_id", existing_type=UUID, nullable=True)
    op.add_column("personnel_payment_changes", sa.Column("worker_id", UUID, sa.ForeignKey("personnel_workers.id"), nullable=True))


def downgrade():
    op.execute("DELETE FROM personnel_payment_changes WHERE worker_id IS NOT NULL")
    op.execute("DELETE FROM personnel_payments WHERE worker_id IS NOT NULL")
    op.drop_column("personnel_payment_changes", "worker_id")
    op.alter_column("personnel_payment_changes", "user_id", existing_type=UUID, nullable=False)
    op.drop_constraint("ck_personnel_payment_person", "personnel_payments", type_="check")
    op.drop_constraint("uq_personnel_payment_work_order_worker", "personnel_payments", type_="unique")
    op.drop_index("ix_personnel_payments_worker_id", "personnel_payments")
    op.drop_column("personnel_payments", "worker_id")
    op.alter_column("personnel_payments", "user_id", existing_type=UUID, nullable=False)
    op.drop_table("personnel_workers")
