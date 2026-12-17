"""Mağaza zinciri alt grupları ve mağazaya alt grup.

Migros zincirine alt gruplar eklenir ve mevcut Migros mağazaları, Excel'den gelen
"format" bilgisine göre alt gruba bağlanır (17.12.2026 kararı). Tanınmayan format
kendi adıyla alt grup olur; formatı olmayan mağaza boş kalır.
"""
import json
import uuid
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261217_03"
down_revision = "20261217_02"
branch_labels = depends_on = None

UUID = postgresql.UUID(as_uuid=True)

# Excel "format" değeri → alt grup adı
MIGROS_FORMATS = {
    "SELF SERVİS M": "M Migros", "SERVİS REYONLU M": "M Migros", "M ANADOLU": "M Migros", "M": "M Migros",
    "MM": "MM Migros", "MMM": "MMM Migros", "5M": "5M Migros",
    "M-JET": "Migros Jet", "MJET": "Migros Jet", "MJET-İSTASYON": "Migros Jet", "MJET-PLAZA": "Migros Jet",
    "MACROCENTER": "Macrocenter", "MACROCENTER S": "Macrocenter",
    "MION": "Mion", "MACROKIOSK": "Macrokiosk", "TOPTAN SATIŞ": "Migros Toptan",
    "E-TİCARET": "E-Ticaret", "MİGROS KANTİN": "Migros Kantin", "DK MUTFAK": "DK Mutfak",
    "PETİMO": "Petimo", "GROSS": "Gross",
}


def upgrade():
    op.create_table(
        "store_subgroups",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column("customer_id", UUID, sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("customer_id", "name", name="uq_store_subgroup_customer_name"),
    )
    op.create_index("ix_store_subgroups_tenant_id", "store_subgroups", ["tenant_id"])
    op.create_index("ix_store_subgroups_customer_id", "store_subgroups", ["customer_id"])
    op.add_column("projects", sa.Column("subgroup_id", UUID, sa.ForeignKey("store_subgroups.id"), nullable=True))
    op.create_index("ix_projects_subgroup_id", "projects", ["subgroup_id"])

    conn = op.get_bind()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    chains = conn.execute(sa.text("SELECT id, tenant_id FROM customers WHERE name ILIKE 'migros%'")).all()
    for chain_id, tenant_id in chains:
        stores = conn.execute(sa.text("SELECT id, description FROM projects WHERE customer_id = :c"), {"c": chain_id}).all()
        groups: dict[str, uuid.UUID] = {}
        for store_id, description in stores:
            try:
                fmt = (json.loads(description or "{}").get("format") or "").strip()
            except (ValueError, AttributeError):
                fmt = ""
            if not fmt:
                continue
            name = (MIGROS_FORMATS.get(fmt) or MIGROS_FORMATS.get(fmt.upper()) or fmt)[:200]
            if name not in groups:
                groups[name] = uuid.uuid4()
                conn.execute(sa.text(
                    "INSERT INTO store_subgroups (id, tenant_id, customer_id, name, is_active, created_at) "
                    "VALUES (:id, :t, :c, :n, true, :now)"
                ), {"id": groups[name], "t": tenant_id, "c": chain_id, "n": name, "now": now})
            conn.execute(sa.text("UPDATE projects SET subgroup_id = :g WHERE id = :p"), {"g": groups[name], "p": store_id})


def downgrade():
    op.drop_index("ix_projects_subgroup_id", table_name="projects")
    op.drop_column("projects", "subgroup_id")
    op.drop_table("store_subgroups")
