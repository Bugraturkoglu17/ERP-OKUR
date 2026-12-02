"""WhatsApp özelliği kaldırıldı: iki kayıt tablosu silinir.

Tablolarda kayıt varsa güncelleme durur; kayıtlar fark edilmeden silinmez.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261202_01"
down_revision = "20261128_01"
branch_labels = depends_on = None

TABLES = ("work_order_whatsapp_messages", "outbound_whatsapp_audits")


def upgrade():
    bind = op.get_bind()
    for table in TABLES:
        exists = bind.execute(sa.text("SELECT to_regclass(:t)"), {"t": f"public.{table}"}).scalar()
        if not exists:
            continue
        count = bind.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar()
        if count:
            raise RuntimeError(f"{table} tablosunda {count} kayıt var; WhatsApp tabloları silinmedi.")
        op.drop_table(table)


def downgrade():
    op.create_table(
        "outbound_whatsapp_audits",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("phone_number", sa.String(50), nullable=False, index=True),
        sa.Column("template_name", sa.String(120), nullable=False, index=True),
        sa.Column("provider_message_id", sa.String(255), index=True),
        sa.Column("conversation_id", sa.String(255), index=True),
        sa.Column("pricing_category", sa.String(100)),
        sa.Column("status", sa.String(40), nullable=False, index=True),
        sa.Column("error_message", sa.String(2000)),
        sa.Column("payload_json", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime()),
        sa.Column("delivered_at", sa.DateTime()),
        sa.Column("read_at", sa.DateTime()),
    )
    op.create_table(
        "work_order_whatsapp_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("work_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("work_orders.id"), nullable=False, index=True),
        sa.Column("to_phone", sa.String(30), nullable=False),
        sa.Column("whatsapp_message_id", sa.String(255), index=True),
        sa.Column("status", sa.String(30), nullable=False, index=True),
        sa.Column("error_message", sa.String(1000)),
        sa.Column("sent_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
