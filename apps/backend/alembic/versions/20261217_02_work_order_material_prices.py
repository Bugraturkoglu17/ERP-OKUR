"""İş emri malzeme satırına özel alış/satış fiyatı, fiyat sabitleme ve değişiklik geçmişi.

Mevcut tamamlanmış (stoğu düşülmüş) satırlara bugünkü katalog fiyatları bir kez kopyalanır.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261217_02"
down_revision = "20261217_01"
branch_labels = depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade():
    op.add_column("work_order_materials", sa.Column("purchase_price", sa.Numeric(14, 4), nullable=True))
    op.add_column("work_order_materials", sa.Column("sale_price", sa.Numeric(14, 4), nullable=True))
    op.add_column("work_order_materials", sa.Column("purchase_price_manual", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("work_order_materials", sa.Column("sale_price_manual", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("work_order_materials", sa.Column("prices_fixed_at", sa.DateTime(), nullable=True))
    op.execute(
        "UPDATE work_order_materials w SET purchase_price = m.purchase_price, sale_price = m.unit_price, "
        "prices_fixed_at = COALESCE(w.issued_at, now()) "
        "FROM retail_materials m WHERE m.id = w.material_id AND w.movement_id IS NOT NULL"
    )

    op.create_table(
        "work_order_material_price_changes",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("work_order_id", UUID, sa.ForeignKey("work_orders.id"), nullable=False),
        sa.Column("material_id", UUID, sa.ForeignKey("retail_materials.id"), nullable=False),
        sa.Column("field", sa.String(10), nullable=False),
        sa.Column("old_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("new_price", sa.Numeric(14, 4), nullable=True),
        sa.Column("reverted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("changed_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("field IN ('purchase', 'sale')", name="ck_wo_material_price_change_field"),
    )
    op.create_index("ix_work_order_material_price_changes_tenant_id", "work_order_material_price_changes", ["tenant_id"])
    op.create_index("ix_work_order_material_price_changes_work_order_id", "work_order_material_price_changes", ["work_order_id"])


def downgrade():
    op.drop_table("work_order_material_price_changes")
    op.drop_column("work_order_materials", "prices_fixed_at")
    op.drop_column("work_order_materials", "sale_price_manual")
    op.drop_column("work_order_materials", "purchase_price_manual")
    op.drop_column("work_order_materials", "sale_price")
    op.drop_column("work_order_materials", "purchase_price")
