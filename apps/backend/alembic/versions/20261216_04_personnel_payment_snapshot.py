"""Personel ücreti iş emrinden bağımsız: iş tarihi sabitlenir, iş emri silinince ücret kalır.

- personnel_payments.work_completed_at: ücretin yazılacağı ay bu tarihe göre belirlenir.
  Mevcut kayıtlara iş emrinin bugünkü tamamlanma tarihi yazılır (ay toplamları değişmez).
- wo_title / wo_store_name / wo_work_type / wo_deleted_at: yalnız iş emri silinirken doldurulur.
- work_order_id (ücret ve geçmiş) boş olabilir: silinen iş emrinin ücreti ve geçmişi korunur.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261216_04"
down_revision = "20261216_03"
branch_labels = depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade():
    op.add_column("personnel_payments", sa.Column("work_completed_at", sa.DateTime(), nullable=True))
    op.execute(
        "UPDATE personnel_payments p SET work_completed_at = COALESCE(w.completed_at, p.created_at) "
        "FROM work_orders w WHERE w.id = p.work_order_id"
    )
    op.execute("UPDATE personnel_payments SET work_completed_at = created_at WHERE work_completed_at IS NULL")
    op.alter_column("personnel_payments", "work_completed_at", existing_type=sa.DateTime(), nullable=False)
    op.create_index("ix_personnel_payments_work_completed_at", "personnel_payments", ["work_completed_at"])

    op.add_column("personnel_payments", sa.Column("wo_title", sa.String(300), nullable=True))
    op.add_column("personnel_payments", sa.Column("wo_store_name", sa.String(300), nullable=True))
    op.add_column("personnel_payments", sa.Column("wo_work_type", sa.String(50), nullable=True))
    op.add_column("personnel_payments", sa.Column("wo_deleted_at", sa.DateTime(), nullable=True))

    op.alter_column("personnel_payments", "work_order_id", existing_type=UUID, nullable=True)
    op.alter_column("personnel_payment_changes", "work_order_id", existing_type=UUID, nullable=True)


def downgrade():
    # Geri dönüşte iş emri silinmiş ücretler (work_order_id boş) eski şemaya sığmaz.
    op.execute("DELETE FROM personnel_payment_changes WHERE work_order_id IS NULL")
    op.execute("DELETE FROM personnel_payments WHERE work_order_id IS NULL")
    op.alter_column("personnel_payment_changes", "work_order_id", existing_type=UUID, nullable=False)
    op.alter_column("personnel_payments", "work_order_id", existing_type=UUID, nullable=False)
    op.drop_column("personnel_payments", "wo_deleted_at")
    op.drop_column("personnel_payments", "wo_work_type")
    op.drop_column("personnel_payments", "wo_store_name")
    op.drop_column("personnel_payments", "wo_title")
    op.drop_index("ix_personnel_payments_work_completed_at", table_name="personnel_payments")
    op.drop_column("personnel_payments", "work_completed_at")
