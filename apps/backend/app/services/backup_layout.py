"""Sistem Yedeği klasör düzeni.

Depodaki her dosya, ait olduğu kayda (mağaza, proje, iş emri) bakılarak okunabilir bir yola
yerleştirilir:

    Mağazalar/<Mağaza adı>/Proje Dosyaları/<Proje adı>/teklif.pdf
    Mağazalar/<Mağaza adı>/Görsel Envanter/foto.jpg
    Mağazalar/<Mağaza adı>/Saha Fotoğrafları/<İş emri>/foto.jpg
    Mağazalar/<Mağaza adı>/Servis Formları/form.pdf
    Mağazalar/<Mağaza adı>/Raporlar/<İş emri>/rapor.jpg
    Genel Arşiv/2026/11/dosya.pdf

Yalnız kullanıcının firmasına ait kayıtlar listelenir (firmasız platform admini hepsini görür).
Aynı girdilerle her çalıştırmada aynı yollar üretilir; böylece artımlı yedek doğru çalışır.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

STORES = "Mağazalar"
ARCHIVE = "Genel Arşiv"

PROJECT_FILES = "Proje Dosyaları"
VISUAL = "Görsel Envanter"
FIELD_PHOTOS = "Saha Fotoğrafları"
SERVICE_FORMS = "Servis Formları"
REPORTS = "Raporlar"
OTHER = "Diğer Dosyalar"

# Genel Arşiv / mağaza belgelerindeki doc_type → klasör.
_DOC_CATEGORY = {
    "project_file": PROJECT_FILES,
    "contract": PROJECT_FILES,
    "drawing_hvac": PROJECT_FILES,
    "drawing_fire": PROJECT_FILES,
    "drawing_seismic": PROJECT_FILES,
    "drawing_mep": PROJECT_FILES,
    "revision": PROJECT_FILES,
    "invoice_doc": PROJECT_FILES,
    "visual_inventory": VISUAL,
    "photo": VISUAL,
    "field_report": SERVICE_FORMS,
}

_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_TIMESTAMP_PREFIX = re.compile(r"^\d{9,}_")


def safe_segment(value: Optional[str], fallback: str, limit: int = 80) -> str:
    """Windows/macOS klasör ve dosya adlarında geçersiz karakterleri temizler."""
    cleaned = _INVALID.sub(" ", (value or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = fallback
    if cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = f"_{cleaned}"
    if len(cleaned) > limit:
        stem, dot, ext = cleaned.rpartition(".")
        if dot and 0 < len(ext) <= 8:
            cleaned = f"{stem[: limit - len(ext) - 1].rstrip(' .')}.{ext}"
        else:
            cleaned = cleaned[:limit].rstrip(" .")
    return cleaned


def _file_name(name: Optional[str], key: str) -> str:
    base = name or key.rsplit("/", 1)[-1]
    return safe_segment(_TIMESTAMP_PREFIX.sub("", base), "dosya", limit=120)


@dataclass
class LayoutEntry:
    key: str
    path: str
    store: str
    category: str
    name: str
    uploaded_at: Optional[str]


@dataclass
class _Raw:
    key: str
    name: Optional[str]
    store_id: Optional[UUID]
    category: str
    sub: Optional[str]
    uploaded_at: Optional[datetime]


def _tenant_clause(column: str) -> str:
    return f"(CAST(:tid AS uuid) IS NULL OR {column} = CAST(:tid AS uuid))"


async def build_backup_layout(db: AsyncSession, tenant_id: Optional[UUID]) -> list[LayoutEntry]:
    params = {"tid": str(tenant_id) if tenant_id else None}
    raws: list[_Raw] = []

    async def rows(sql: str):
        return (await db.execute(text(sql), params)).mappings().all()

    # 1) Mağaza belgeleri ve Genel Arşiv (documents)
    for r in await rows(f"""
        SELECT d.file_key, d.original_name, d.doc_type, d.transferred_category, d.archived, d.version,
               d.created_at, COALESCE(d.project_id, d.transferred_project_id) AS store_id
        FROM documents d
        LEFT JOIN projects p ON p.id = COALESCE(d.project_id, d.transferred_project_id)
        LEFT JOIN users u ON u.id = d.uploaded_by
        WHERE {_tenant_clause("COALESCE(p.tenant_id, u.tenant_id)")}
    """):
        name = r["original_name"]
        if r["archived"] and r["version"]:
            stem, dot, ext = (name or "dosya").rpartition(".")
            name = f"{stem} (sürüm {r['version']}).{ext}" if dot else f"{name} (sürüm {r['version']})"
        if r["store_id"]:
            category = _DOC_CATEGORY.get(r["transferred_category"] or r["doc_type"], OTHER)
            raws.append(_Raw(r["file_key"], name, r["store_id"], category, None, r["created_at"]))
        else:
            raws.append(_Raw(r["file_key"], name, None, ARCHIVE, None, r["created_at"]))

    # 2) Kurulum projesi belgeleri
    for r in await rows(f"""
        SELECT d.file_key, d.file_name, d.uploaded_at, ip.store_id, ip.name AS project_name
        FROM installation_project_documents d
        JOIN installation_projects ip ON ip.id = d.project_id
        WHERE {_tenant_clause("ip.tenant_id")}
    """):
        raws.append(_Raw(r["file_key"], r["file_name"], r["store_id"], PROJECT_FILES, r["project_name"], r["uploaded_at"]))

    # 3) İş emri fotoğrafları, servis formları ve rapor görselleri
    for table, category, name_col, date_col in (
        ("work_order_photos", FIELD_PHOTOS, "file_name", "uploaded_at"),
        ("work_order_service_forms", SERVICE_FORMS, "file_name", "uploaded_at"),
        ("work_order_report_photos", REPORTS, "file_name", "uploaded_at"),
    ):
        for r in await rows(f"""
            SELECT f.file_key, f.{name_col} AS file_name, f.{date_col} AS uploaded_at, w.project_id, w.title
            FROM {table} f
            JOIN work_orders w ON w.id = f.work_order_id
            LEFT JOIN projects p ON p.id = w.project_id
            WHERE {_tenant_clause("COALESCE(w.tenant_id, p.tenant_id)")}
        """):
            raws.append(_Raw(r["file_key"], r["file_name"], r["project_id"], category, r["title"], r["uploaded_at"]))

    # Mağaza klasör adları: aynı adı taşıyan mağazalar mağaza no / kısa kimlik ile ayrılır.
    store_ids = {raw.store_id for raw in raws if raw.store_id}
    store_names: dict[UUID, str] = {}
    if store_ids:
        result = await db.execute(
            text("SELECT id, name, project_no FROM projects WHERE id = ANY(:ids)"),
            {"ids": list(store_ids)},
        )
        found = result.mappings().all()
        by_name: dict[str, list] = defaultdict(list)
        for row in found:
            by_name[safe_segment(row["name"], "Mağaza")].append(row)
        for base, group in by_name.items():
            for row in group:
                suffix = f" - {row['project_no'] or str(row['id'])[:8]}" if len(group) > 1 else ""
                store_names[row["id"]] = safe_segment(f"{base}{suffix}", "Mağaza", limit=100)

    entries: list[LayoutEntry] = []
    used: set[str] = set()
    seen_keys: set[str] = set()
    for raw in sorted(raws, key=lambda item: item.key):
        if raw.key in seen_keys:
            continue
        seen_keys.add(raw.key)
        name = _file_name(raw.name, raw.key)
        if raw.store_id:
            store = store_names.get(raw.store_id, "Mağaza bulunamadı")
            parts = [STORES, store, raw.category]
            if raw.sub:
                parts.append(safe_segment(raw.sub, "Genel"))
        else:
            store = ""
            when = raw.uploaded_at
            parts = [ARCHIVE, f"{when:%Y}", f"{when:%m}"] if when else [ARCHIVE, "Tarihsiz"]
        folder = "/".join(parts)
        path = f"{folder}/{name}"
        counter = 2
        while path.lower() in used:
            stem, dot, ext = name.rpartition(".")
            path = f"{folder}/{stem} ({counter}).{ext}" if dot else f"{folder}/{name} ({counter})"
            counter += 1
        used.add(path.lower())
        entries.append(LayoutEntry(
            key=raw.key,
            path=path,
            store=store,
            category=raw.category,
            name=path.rsplit("/", 1)[-1],
            uploaded_at=raw.uploaded_at.isoformat() if raw.uploaded_at else None,
        ))
    return entries


async def key_in_tenant(db: AsyncSession, key: str, tenant_id: Optional[UUID]) -> bool:
    """Tek dosya indirmede yetki: anahtar, firmaya ait bir kayda bağlı mı? (build_backup_layout ile aynı kapsam)"""
    params = {"tid": str(tenant_id) if tenant_id else None, "key": key}
    sql = f"""
        SELECT 1 FROM documents d
        LEFT JOIN projects p ON p.id = COALESCE(d.project_id, d.transferred_project_id)
        LEFT JOIN users u ON u.id = d.uploaded_by
        WHERE d.file_key = :key AND {_tenant_clause("COALESCE(p.tenant_id, u.tenant_id)")}
        UNION ALL
        SELECT 1 FROM installation_project_documents d
        JOIN installation_projects ip ON ip.id = d.project_id
        WHERE d.file_key = :key AND {_tenant_clause("ip.tenant_id")}
    """
    for table in ("work_order_photos", "work_order_service_forms", "work_order_report_photos"):
        sql += f"""
        UNION ALL
        SELECT 1 FROM {table} f
        JOIN work_orders w ON w.id = f.work_order_id
        LEFT JOIN projects p ON p.id = w.project_id
        WHERE f.file_key = :key AND {_tenant_clause("COALESCE(w.tenant_id, p.tenant_id)")}
        """
    result = await db.execute(text(f"SELECT EXISTS ({sql})"), params)
    return bool(result.scalar())
