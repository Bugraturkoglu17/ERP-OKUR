"""Zimmet belgesi form numarası (OKRZ-AAYY-0001): asset_documents."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261216_05"
down_revision = "20261216_04"
branch_labels = depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade():
    op.create_table(
        "asset_documents",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("worker_id", UUID, sa.ForeignKey("personnel_workers.id"), nullable=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("issued_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.UniqueConstraint("tenant_id", "seq", name="uq_asset_document_tenant_seq"),
        sa.CheckConstraint("(user_id IS NULL) <> (worker_id IS NULL)", name="ck_asset_document_person"),
    )
    op.create_index("ix_asset_documents_tenant_id", "asset_documents", ["tenant_id"])
    op.create_index("ix_asset_documents_user_id", "asset_documents", ["user_id"])
    op.create_index("ix_asset_documents_worker_id", "asset_documents", ["worker_id"])


def downgrade():
    op.drop_table("asset_documents")
