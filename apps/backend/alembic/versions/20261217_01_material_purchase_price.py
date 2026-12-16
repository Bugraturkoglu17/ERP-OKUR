"""Depo malzemesine alış fiyatı: birim fiyat satış fiyatıdır, alış fiyatı kâr hesabında maliyettir."""
from alembic import op
import sqlalchemy as sa

revision = "20261217_01"
down_revision = "20261216_05"
branch_labels = depends_on = None


def upgrade():
    op.add_column("retail_materials", sa.Column("purchase_price", sa.Numeric(14, 4), nullable=True))


def downgrade():
    op.drop_column("retail_materials", "purchase_price")
