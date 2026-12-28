"""Proje kapanışında ana depodan düşülen malzemenin fiyatı sabitlenir (26.12.2026 kararı).

Kapanmış projelerde o günkü fiyat kayıtlı olmadığı için bugünkü katalog fiyatı yazılır. Katalogda boş
olan fiyat boş kalır; girilince eski projeye de yansır. İş emrinde kullanılan malzemenin fiyatı zaten
work_order_materials satırındadır.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261226_02"
down_revision = "20261226_01"
branch_labels = depends_on = None

_TABLE = "retail_movements"
_CODES = "('EUR', 'USD', 'TRY')"


def upgrade() -> None:
    for field in ("purchase", "sale"):
        op.add_column(_TABLE, sa.Column(f"{field}_price", sa.Numeric(14, 4), nullable=True))
        op.add_column(_TABLE, sa.Column(f"{field}_currency", sa.String(3), nullable=True))
    op.create_check_constraint(
        "ck_retail_movement_currency", _TABLE, f"purchase_currency IN {_CODES} AND sale_currency IN {_CODES}")
    for field, source in (("purchase", "purchase"), ("sale", "unit")):
        op.execute(
            f"UPDATE {_TABLE} v SET {field}_price = m.{source}_price, {field}_currency = m.{source}_currency "
            f"FROM retail_materials m WHERE m.id = v.material_id AND v.kind = 'use' "
            f"AND v.installation_project_id IS NOT NULL AND m.{source}_price IS NOT NULL")


def downgrade() -> None:
    op.drop_constraint("ck_retail_movement_currency", _TABLE, type_="check")
    for field in ("sale", "purchase"):
        op.drop_column(_TABLE, f"{field}_currency")
        op.drop_column(_TABLE, f"{field}_price")
