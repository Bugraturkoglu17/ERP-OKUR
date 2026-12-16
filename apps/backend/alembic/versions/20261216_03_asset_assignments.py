"""Zimmet: demirbaş listesi, personel zimmet bilgileri ve zimmet kayıtları."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261216_03"
down_revision = "20261216_02"
branch_labels = depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade():
    op.create_table(
        "asset_items",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False, server_default="Adet"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_asset_item_tenant_code"),
    )
    op.create_index("ix_asset_items_tenant_id", "asset_items", ["tenant_id"])

    op.create_table(
        "asset_holder_profiles",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("worker_id", UUID, sa.ForeignKey("personnel_workers.id"), nullable=True),
        sa.Column("position", sa.String(100), nullable=True),
        sa.Column("department", sa.String(100), nullable=True),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("hire_date", sa.Date(), nullable=True),
        sa.Column("depot_name", sa.String(100), nullable=True),
        sa.Column("updated_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_asset_holder_user"),
        sa.UniqueConstraint("tenant_id", "worker_id", name="uq_asset_holder_worker"),
        sa.CheckConstraint("(user_id IS NULL) <> (worker_id IS NULL)", name="ck_asset_holder_person"),
    )
    op.create_index("ix_asset_holder_profiles_tenant_id", "asset_holder_profiles", ["tenant_id"])

    op.create_table(
        "asset_assignments",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("worker_id", UUID, sa.ForeignKey("personnel_workers.id"), nullable=True),
        sa.Column("item_id", UUID, sa.ForeignKey("asset_items.id"), nullable=False),
        sa.Column("serial_no", sa.String(100), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("assigned_on", sa.Date(), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("returned_on", sa.Date(), nullable=True),
        sa.Column("return_note", sa.String(300), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("(user_id IS NULL) <> (worker_id IS NULL)", name="ck_asset_assignment_person"),
        sa.CheckConstraint("quantity > 0", name="ck_asset_assignment_quantity"),
    )
    for col in ("tenant_id", "user_id", "worker_id", "item_id"):
        op.create_index(f"ix_asset_assignments_{col}", "asset_assignments", [col])


def downgrade():
    op.drop_table("asset_assignments")
    op.drop_table("asset_holder_profiles")
    op.drop_table("asset_items")
