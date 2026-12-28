"""Muhasebe: tamamlanan iş emirlerinin fatura durumu.

Kurallar (kullanıcı kararı, 17.12.2026):
  - Muhasebe yalnız tamamlanan (completed / approved) iş emirlerini görür.
  - İş emrinde fiyatlarla ilgili her şeyi görür: malzeme alış/satış fiyatları, kâr ve personel ücretleri.
  - Yalnız "faturalandı" bilgisi tutulur (fatura no / tarih yok); kim ve ne zaman işaretlediği kaydedilir.
  - Muhasebe işareti geri alabilir; işaretleme ve geri alma iş emri geçmişine yazılır.
  - Yönetici fatura durumunu yalnız görür, işaretleyemez.
  - Muhasebe hesabı diğer API'lere giremez (bkz. core/dependencies.py: accounting_may_access).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.routes.personnel_payments import _work_order_view as _personnel_view
from app.api.v1.routes.retail_stock import _manager, _tenant_id
from app.api.v1.routes.work_orders import (
    SERVICE_TYPE_LABELS, STATUS_LABELS, WORK_TYPE_LABELS, _line_price, _material_price_view, _parse_project_meta, _tr_lower,
    _workflow_value,
)
from app.core.database import get_db
from app.core.dependencies import get_current_user, is_accounting
from app.services.currency import to_try, work_order_rates
from app.db.models import (
    Customer, Project, Region, RetailMaterial, StoreSubgroup, Subcontractor, User, WorkOrder, WorkOrderActivity,
    WorkOrderMaterial, utc_now,
)

router = APIRouter()

COMPLETED = ("completed", "approved")
TR_OFFSET = timedelta(hours=3)  # Türkiye UTC+3; tarihler UTC saklanır.
InvoiceFilter = Literal["pending", "invoiced", "all"]


class InvoiceIn(BaseModel):
    invoiced: bool


def _require_viewer(user: User) -> None:
    if not (is_accounting(user) or _manager(user)):
        raise HTTPException(status_code=403, detail="Fatura bilgisini yalnız muhasebe ve yönetici görür.")


def _day_start(value: date) -> datetime:
    """Türkiye saatiyle günün başlangıcı (UTC)."""
    return datetime(value.year, value.month, value.day) - TR_OFFSET


def _base_filters(tenant_id: UUID, q: Optional[str], date_from: Optional[date], date_to: Optional[date]) -> list:
    filters = [WorkOrder.tenant_id == tenant_id, WorkOrder.status.in_(COMPLETED)]
    if date_from:
        filters.append(WorkOrder.completed_at >= _day_start(date_from))
    if date_to:
        filters.append(WorkOrder.completed_at < _day_start(date_to + timedelta(days=1)))
    needle = (q or "").strip().replace("İ", "i").replace("I", "ı").lower()
    if needle:
        pattern = f"%{needle}%"
        filters.append(or_(
            _tr_lower(WorkOrder.title).like(pattern),
            _tr_lower(func.coalesce(WorkOrder.assigned_to_name, "")).like(pattern),
            WorkOrder.project_id.in_(select(Project.id).where(or_(
                _tr_lower(Project.name).like(pattern), _tr_lower(func.coalesce(Project.project_no, "")).like(pattern)))),
        ))
    return filters


async def _completed_work_order(db: AsyncSession, tenant_id: UUID, work_order_id: UUID) -> WorkOrder:
    wo = await db.get(WorkOrder, work_order_id)
    if wo is None or wo.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="İş emri bulunamadı.")
    if _workflow_value(wo.status) not in COMPLETED:
        raise HTTPException(status_code=404, detail="Bu iş emri tamamlanmamış; muhasebe yalnız tamamlanan işleri görür.")
    return wo


async def _sale_totals(db: AsyncSession, wos: list[WorkOrder]) -> dict[UUID, tuple[Optional[Decimal], int]]:
    """İş emri başına malzeme satış toplamı (TL; kur yazılmamışsa None) ve satış fiyatı girilmemiş malzeme sayısı."""
    if not wos:
        return {}
    rates = await work_order_rates(db, wos)
    rows = (await db.execute(
        select(WorkOrderMaterial, RetailMaterial)
        .join(RetailMaterial, RetailMaterial.id == WorkOrderMaterial.material_id)
        .where(WorkOrderMaterial.work_order_id.in_(rates))
    )).all()
    out: dict[UUID, tuple[Optional[Decimal], int]] = {}
    for line, material in rows:
        total, missing = out.get(line.work_order_id, (Decimal("0"), 0))
        price, currency = _line_price(line, material, "sale")
        if price is None:
            missing += 1
        elif total is not None:
            amount = to_try(line.quantity * price, currency, rates[line.work_order_id])
            total = None if amount is None else total + amount
        out[line.work_order_id] = (total, missing)
    return out


def _item(wo: WorkOrder, project: Optional[Project], chain: Optional[str], subgroup: Optional[str],
          subcontractor: Optional[str], sale: tuple[Optional[Decimal], int] | None) -> dict:
    work_type = _workflow_value(wo.work_type)
    return {
        "id": wo.id, "title": wo.title,
        "work_type_label": WORK_TYPE_LABELS.get(work_type, work_type),
        "store_name": project.name if project else None,
        "store_code": project.project_no if project else None,
        "chain_name": chain, "subgroup_name": subgroup,
        "assigned_to_name": wo.assigned_to_name, "subcontractor_name": subcontractor,
        "completed_at": wo.completed_at,
        "invoiced": wo.invoiced_at is not None,
        "invoiced_at": wo.invoiced_at, "invoiced_by_name": wo.invoiced_by_name,
        "sale_total": sale[0] if sale else Decimal("0"),
        "material_count_unpriced": sale[1] if sale else 0,
    }


async def _items(db: AsyncSession, wos: list[WorkOrder]) -> list[dict]:
    project_ids = {wo.project_id for wo in wos}
    projects = {p.id: p for p in (await db.execute(select(Project).where(Project.id.in_(project_ids)))).scalars()} if project_ids else {}
    customer_ids = {p.customer_id for p in projects.values() if p.customer_id}
    chains = dict((await db.execute(select(Customer.id, Customer.name).where(Customer.id.in_(customer_ids)))).all()) if customer_ids else {}
    subgroup_ids = {p.subgroup_id for p in projects.values() if p.subgroup_id}
    subgroups = dict((await db.execute(select(StoreSubgroup.id, StoreSubgroup.name).where(StoreSubgroup.id.in_(subgroup_ids)))).all()) if subgroup_ids else {}
    sub_ids = {wo.subcontractor_id for wo in wos if wo.subcontractor_id}
    subs = dict((await db.execute(select(Subcontractor.id, Subcontractor.company_name).where(Subcontractor.id.in_(sub_ids)))).all()) if sub_ids else {}
    sales = await _sale_totals(db, wos)
    out = []
    for wo in wos:
        project = projects.get(wo.project_id)
        out.append(_item(
            wo, project,
            chains.get(project.customer_id) if project else None,
            subgroups.get(project.subgroup_id) if project and project.subgroup_id else None,
            subs.get(wo.subcontractor_id) if wo.subcontractor_id else None,
            sales.get(wo.id),
        ))
    return out


@router.get("/work-orders")
async def list_completed_work_orders(
    invoice: InvoiceFilter = Query("pending"),
    q: Optional[str] = Query(None, max_length=100),
    date_from: Optional[date] = Query(None, description="Tamamlanma tarihi başlangıcı (YYYY-AA-GG)"),
    date_to: Optional[date] = Query(None, description="Tamamlanma tarihi bitişi (YYYY-AA-GG, dahil)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Tamamlanan iş emirleri; fatura durumuna göre süzülür. Sekme sayıları aynı arama/tarih süzgeciyle sayılır."""
    _require_viewer(user)
    tenant_id = await _tenant_id(db, user)
    filters = _base_filters(tenant_id, q, date_from, date_to)
    counts = dict((await db.execute(
        select(WorkOrder.invoiced_at.is_not(None), func.count()).where(*filters).group_by(WorkOrder.invoiced_at.is_not(None))
    )).all())
    if invoice == "pending":
        filters.append(WorkOrder.invoiced_at.is_(None))
    elif invoice == "invoiced":
        filters.append(WorkOrder.invoiced_at.is_not(None))
    order = (desc(WorkOrder.invoiced_at), desc(WorkOrder.completed_at)) if invoice == "invoiced" else (desc(WorkOrder.completed_at),)
    wos = (await db.execute(
        select(WorkOrder).where(*filters).order_by(*order, desc(WorkOrder.id)).offset(offset).limit(limit)
    )).scalars().all()
    return {
        "items": await _items(db, list(wos)),
        "counts": {"pending": counts.get(False, 0), "invoiced": counts.get(True, 0),
                   "all": counts.get(False, 0) + counts.get(True, 0)},
        "can_mark": is_accounting(user),
    }


@router.get("/work-orders/{work_order_id}")
async def get_completed_work_order(
    work_order_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Tamamlanan iş emrinin özeti, malzeme fiyatları (alış/satış/kâr) ve personel ücretleri."""
    _require_viewer(user)
    tenant_id = await _tenant_id(db, user)
    wo = await _completed_work_order(db, tenant_id, work_order_id)
    item = (await _items(db, [wo]))[0]
    project = await db.get(Project, wo.project_id)
    region = await db.get(Region, project.region_id) if project and project.region_id else None
    meta = _parse_project_meta(project)
    status = _workflow_value(wo.status)
    personnel = await _personnel_view(db, wo)
    item.update({
        "description": wo.description,
        "completion_notes": wo.completion_notes,
        "status_label": STATUS_LABELS.get(status, status),
        "service_type_label": SERVICE_TYPE_LABELS.get(wo.service_type) if wo.service_type else None,
        "region_name": region.name if region else (meta.get("bolge") or meta.get("region")),
        "city": meta.get("sehir") or meta.get("city"),
        "district": meta.get("ilce"),
        "created_at": wo.created_at, "started_at": wo.started_at,
    })
    return {
        "work_order": item,
        "materials": await _material_price_view(db, wo),
        "personnel": {"entries": personnel["entries"], "total": personnel["total"], "history": personnel["history"]},
        "can_mark": is_accounting(user),
    }


@router.post("/work-orders/{work_order_id}/invoice")
async def set_invoiced(
    work_order_id: UUID, body: InvoiceIn,
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Faturalandı olarak işaretler ya da işareti geri alır (yalnız muhasebe)."""
    if not is_accounting(user):
        raise HTTPException(status_code=403, detail="Faturalandı bilgisini yalnız muhasebe girer.")
    tenant_id = await _tenant_id(db, user)
    wo = await _completed_work_order(db, tenant_id, work_order_id)
    if body.invoiced == (wo.invoiced_at is not None):
        raise HTTPException(status_code=409, detail="Bu iş emri zaten faturalandı." if body.invoiced else "Bu iş emri zaten faturalanmadı durumunda.")
    name = user.full_name or user.email
    now = utc_now()
    if body.invoiced:
        wo.invoiced_at, wo.invoiced_by, wo.invoiced_by_name = now, user.id, name
        title = f"Faturalandı olarak işaretlendi — {name}"
    else:
        wo.invoiced_at = wo.invoiced_by = wo.invoiced_by_name = None
        title = f"Faturalandı işareti geri alındı — {name}"
    db.add(WorkOrderActivity(id=uuid4(), work_order_id=wo.id, project_id=wo.project_id,
                             activity_type="invoice", title=title, created_at=now))
    await db.commit()
    await db.refresh(wo)
    return (await _items(db, [wo]))[0]
