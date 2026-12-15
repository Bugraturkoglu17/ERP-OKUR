"""İş emrine bildirim şekli: Telefon, Mail, WhatsApp, SMS, Miss Portal, İzleme.

Eski iş emirlerinde boş kalır.
"""
from alembic import op
import sqlalchemy as sa

revision = "20261215_02"
down_revision = "20261215_01"
branch_labels = depends_on = None


def upgrade():
    op.add_column("work_orders", sa.Column("notification_method", sa.String(30), nullable=True))
    op.create_index("ix_work_orders_notification_method", "work_orders", ["notification_method"])


def downgrade():
    op.drop_index("ix_work_orders_notification_method", table_name="work_orders")
    op.drop_column("work_orders", "notification_method")
