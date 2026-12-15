"""İş emrine servis türü: Garantili, Garanti Dışı, Periyodik Genel Bakım, Periyodik Ağır Bakım.

Eski iş emirlerinde boş kalır.
"""
from alembic import op
import sqlalchemy as sa

revision = "20261215_01"
down_revision = "20261202_01"
branch_labels = depends_on = None


def upgrade():
    op.add_column("work_orders", sa.Column("service_type", sa.String(30), nullable=True))
    op.create_index("ix_work_orders_service_type", "work_orders", ["service_type"])


def downgrade():
    op.drop_index("ix_work_orders_service_type", table_name="work_orders")
    op.drop_column("work_orders", "service_type")
