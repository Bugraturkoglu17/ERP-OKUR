"""Malzeme fiyatlarına para birimi; iş emri ve projeye elle yazılan kur (26.12.2026 kararı).

- Malzemenin birim ve alış fiyatı ayrı para biriminde olabilir (EUR / USD / TRY). Kayıtlı fiyatlar
  euro fiyat listesinden geldiği için hepsi EUR işaretlenir; sayılar değişmez.
- İş emrine sabitlenmiş / özel fiyatlar ve fiyat geçmişi de EUR işaretlenir.
- eur_rate / usd_rate: 1 birimin TL karşılığı, yönetici yazar. Boşsa toplam hesaplanmaz.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261226_01"
down_revision = "20261218_01"
branch_labels = depends_on = None

_CODES = "('EUR', 'USD', 'TRY')"
_CHECKS = (
    ("retail_materials", "ck_retail_material_currency", ("unit_currency", "purchase_currency")),
    ("work_order_materials", "ck_work_order_material_currency", ("purchase_currency", "sale_currency")),
)


def upgrade() -> None:
    for column in ("unit_currency", "purchase_currency"):
        op.add_column("retail_materials", sa.Column(column, sa.String(3), nullable=False, server_default="EUR"))
    for column in ("purchase_currency", "sale_currency"):
        op.add_column("work_order_materials", sa.Column(column, sa.String(3), nullable=True))
    for column in ("old_currency", "new_currency"):
        op.add_column("work_order_material_price_changes", sa.Column(column, sa.String(3), nullable=True))
    for table in ("work_orders", "installation_projects"):
        for column in ("eur_rate", "usd_rate"):
            op.add_column(table, sa.Column(column, sa.Numeric(12, 4), nullable=True))
    op.execute("UPDATE work_order_materials SET purchase_currency = 'EUR' WHERE purchase_price IS NOT NULL")
    op.execute("UPDATE work_order_materials SET sale_currency = 'EUR' WHERE sale_price IS NOT NULL")
    op.execute("UPDATE work_order_material_price_changes SET old_currency = 'EUR' WHERE old_price IS NOT NULL")
    op.execute("UPDATE work_order_material_price_changes SET new_currency = 'EUR' WHERE new_price IS NOT NULL")
    for table, name, columns in _CHECKS:
        op.create_check_constraint(name, table, " AND ".join(f"{c} IN {_CODES}" for c in columns))


def downgrade() -> None:
    for table, name, _columns in _CHECKS:
        op.drop_constraint(name, table, type_="check")
    for table in ("installation_projects", "work_orders"):
        for column in ("usd_rate", "eur_rate"):
            op.drop_column(table, column)
    for column in ("new_currency", "old_currency"):
        op.drop_column("work_order_material_price_changes", column)
    for column in ("sale_currency", "purchase_currency"):
        op.drop_column("work_order_materials", column)
    for column in ("purchase_currency", "unit_currency"):
        op.drop_column("retail_materials", column)
