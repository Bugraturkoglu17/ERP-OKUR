"""Muhasebe rolü ve iş emrine "faturalandı" bilgisi.

Muhasebe kullanıcısı yalnız tamamlanan iş emirlerini görür ve faturalandığını
işaretler / geri alır; kim ve ne zaman işaretlediği iş emrinde tutulur (17.12.2026 kararı).
"""
import uuid
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261217_04"
down_revision = "20261217_03"
branch_labels = depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("work_orders", sa.Column("invoiced_at", sa.DateTime(), nullable=True))
    op.add_column("work_orders", sa.Column("invoiced_by", UUID, sa.ForeignKey("users.id"), nullable=True))
    op.add_column("work_orders", sa.Column("invoiced_by_name", sa.String(255), nullable=True))
    op.create_index("ix_work_orders_invoiced_at", "work_orders", ["invoiced_at"])

    bind = op.get_bind()
    exists = bind.execute(sa.text("SELECT 1 FROM roles WHERE name = 'muhasebe'")).first()
    if not exists:
        bind.execute(
            sa.text(
                "INSERT INTO roles (id, name, display_name, description, is_active, created_at) "
                "VALUES (:id, 'muhasebe', 'Muhasebe', :description, true, :now)"
            ),
            {"id": uuid.uuid4(), "description": "Tamamlanan iş emirlerinin fatura bilgisini girer",
             "now": datetime.now(timezone.utc).replace(tzinfo=None)},
        )


def downgrade() -> None:
    op.execute(
        "DELETE FROM roles WHERE name = 'muhasebe' AND NOT EXISTS "
        "(SELECT 1 FROM user_roles ur WHERE ur.role_id = roles.id)"
    )
    op.drop_index("ix_work_orders_invoiced_at", table_name="work_orders")
    op.drop_column("work_orders", "invoiced_by_name")
    op.drop_column("work_orders", "invoiced_by")
    op.drop_column("work_orders", "invoiced_at")
