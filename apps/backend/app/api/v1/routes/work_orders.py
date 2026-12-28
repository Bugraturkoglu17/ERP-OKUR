"""
İş Emirleri (Work Orders) API
Routes: /api/v1/work-orders/...
        /api/v1/public/work-orders/...
"""
from __future__ import annotations

import json
import secrets
import time
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from typing import Annotated, List, Literal, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, Field
from pydantic import Field as SchemaField
from sqlalchemy import and_, asc, case, delete, func, or_, select, desc, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, get_db, is_platform_admin
from app.core.notifications import notify
from app.services.alerts import notify_critical_report
from app.core.storage import storage, sanitize_filename
from app.db.models import (
    InstallationProject, InstallationProjectStage,
    Notification, PersonnelPayment, PersonnelPaymentChange, WorkOrderMaterialPriceChange,
    Document, Project, Region, User, WorkOrder, WorkOrderActivity, WorkOrderPhoto,
    WorkOrderPublicLink, WorkOrderReport, WorkOrderReportPhoto, WorkOrderServiceForm,
    WorkOrderStage, WorkOrderStatus, WorkOrderType,
    StoreActivity, StoreApprovalRequest, StoreServiceForm,
    RetailDepot, RetailMaterial, WorkOrderMaterial,
)
from app.services.currency import Currency, RatesPatch, apply_rates, foreign, rates_of, to_try
from app.services.retail_stock_service import (
    IssuedLine, format_quantity, has_stock_history, issue_planned_lines,
    notify_managers_of_issue, save_planned_lines, validate_work_order_depot,
)

router = APIRouter()


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _workflow_value(value) -> str:
    """Return the stable lowercase API value for legacy enum/string rows."""
    raw = getattr(value, "value", value)
    return str(raw).lower()


def _can_view_all_work_orders(user: User) -> bool:
    """Admin ve yönetici tüm tenant'ın iş emirlerini görür; diğerleri sadece kendine atananları."""
    role = user.default_role or ""
    return is_platform_admin(user) or "admin" in role or "manager" in role


WORK_TYPE_LABELS = {
    "maintenance":   "Bakım",
    "fault":         "Arıza",
    "repair":        "Onarım",
    "renovation":    "Tadilat",
    "manufacturing": "Yeni Yapım (eski)",
    "project":       "Proje",
    "other":         "Diğer",
}

DEFAULT_STAGES = [
    (1, "Hazırlık"),
    (2, "Uygulama / İmalat"),
    # "Kontrol / Test" (3) 18.12.2026 itibarıyla yok; Tamamlandı kod içinde 4 ile tanınır.
    (4, "Tamamlandı"),
]

SEVERITY_LABELS = {
    "normal":    "Normal",
    "important": "Önemli",
    "critical":  "Kritik",
}

STATUS_LABELS = {
    "planned":          "Planlanacak",
    "draft":            "Planlanacak",
    "sent":             "Planlanacak",
    "started":          "Devam Ediyor",
    "completed":        "Tamamlandı",
    "failed":           "Tamamlanmadı",
    "cancelled":        "İptal Edildi",
    "material_waiting": "Malzeme Bekliyor",
    "revisit":          "Tekrar Gidilecek",
    "approval_pending": "Onay Bekliyor",
    "approved":         "Onaylandı",
}

# DWG için saklanan tür (bkz. upload_admin_photo).
DWG_MIME_TYPE = "application/acad"

STAGE_STATUS_LABELS = {
    "planned": "Planlandı",
    "in_progress": "Devam Ediyor",
    "completed": "Tamamlandı",
    "cancelled": "İptal Edildi",
}


# ── Schemas ───────────────────────────────────────────────────────────────────

StockQuantity = Annotated[Decimal, SchemaField(gt=0, max_digits=14, decimal_places=1)]  # tam veya en fazla 1 ondalık


class WorkOrderMaterialLine(BaseModel):
    material_id: UUID
    quantity:    StockQuantity


class WorkOrderMaterialRead(BaseModel):
    id:            UUID
    material_id:   UUID
    sku:           str
    name:          str
    spec:          Optional[str] = None
    unit:          str
    quantity:      Decimal
    depot_id:      UUID
    depot_name:    str
    depot_plate:   Optional[str] = None
    status:        str                      # planned | issued
    issued_at:     Optional[datetime] = None


class WorkOrderMaterialsSave(BaseModel):
    materials: List[WorkOrderMaterialLine] = SchemaField(default_factory=list, max_length=200)


class WorkOrderServiceFormRead(BaseModel):
    id:               UUID
    file_name:        Optional[str] = None
    file_size_bytes:  Optional[int] = None
    uploaded_by_name: Optional[str] = None
    uploaded_at:      datetime
    year:             int
    month:            int
    url:              Optional[str] = None


ServiceType = Literal["warranty", "out_of_warranty", "periodic_general", "periodic_heavy"]
SERVICE_TYPE_LABELS = {
    "warranty": "Garantili",
    "out_of_warranty": "Garanti Dışı",
    "periodic_general": "Periyodik Genel Bakım",
    "periodic_heavy": "Periyodik Ağır Bakım",
}

NotificationMethod = Literal["phone", "email", "whatsapp", "sms", "miss_portal", "monitoring"]
NOTIFICATION_METHOD_LABELS = {
    "phone": "Telefon",
    "email": "Mail",
    "whatsapp": "WhatsApp",
    "sms": "SMS",
    "miss_portal": "Miss Portal",
    "monitoring": "İzleme",
}


class WorkOrderCreate(BaseModel):
    project_id:           UUID
    work_type:            str
    title:                str
    description:          Optional[str]  = None
    assigned_to_name:     Optional[str]  = None
    assigned_to_phone:    Optional[str]  = None
    # Malzeme, işin tamamlanmasıyla atanan çalışanın cep deposundan düşüldüğü
    # için çalışan ve onun cep deposu zorunludur.
    assigned_to_user_id:  UUID
    stock_depot_id:       UUID
    priority:             str = "normal"
    service_type:         Optional[ServiceType] = None
    notification_method:  Optional[NotificationMethod] = None
    location_url:         Optional[str]  = None
    due_date:             Optional[str]  = None
    # Kurulum projesine bağlı iş emri: mağaza ve depo projeden alınır.
    installation_project_id: Optional[UUID] = None


class WorkOrderRead(BaseModel):
    id:                    UUID
    project_id:            UUID
    project_name:          Optional[str] = None
    project_no:            Optional[str] = None
    project_region:        Optional[str] = None
    project_city:          Optional[str] = None
    project_address:       Optional[str] = None
    work_type:             str
    work_type_label:       str
    title:                 str
    description:           Optional[str] = None
    assigned_to_name:      Optional[str] = None
    assigned_to_phone:     Optional[str] = None
    assigned_to_user_id:   Optional[UUID] = None
    stock_depot_id:        Optional[UUID] = None
    priority:              str
    service_type:          Optional[str] = None
    service_type_label:    Optional[str] = None
    notification_method:   Optional[str] = None
    notification_method_label: Optional[str] = None
    status:                str
    status_label:          str
    location_url:          Optional[str] = None
    due_date:              Optional[datetime] = None
    created_by_name:       Optional[str] = None
    sent_at:               Optional[datetime] = None
    started_at:            Optional[datetime] = None
    completed_at:          Optional[datetime] = None
    completion_notes:      Optional[str] = None
    created_at:            datetime
    updated_at:            datetime
    photo_count:           int = 0
    has_service_form:      bool = False
    has_critical_report:   bool = False
    # Liste ilerleme çubuğu: tamamlanan aşama / toplam aşama (detaydaki "Aşamalar" ile aynı hesap).
    progress_pct:          int = 0
    installation_project_id:   Optional[UUID] = None
    installation_project_name: Optional[str] = None
    project_linked_at:     Optional[datetime] = None
    # Bağ kaldırılabilir mi: Proje tipi değil ve malzemesi proje deposundan düşülmemiş.
    project_link_removable: bool = False
    public_token:          Optional[str] = None
    # Muhasebe faturalandı işareti (yönetici yalnız görür).
    invoiced_at:           Optional[datetime] = None
    invoiced_by_name:      Optional[str] = None

    class Config:
        from_attributes = True


class WorkOrderReportPhotoRead(BaseModel):
    id:               UUID
    report_id:        UUID
    file_name:        Optional[str]
    file_size_bytes:  Optional[int]
    mime_type:        Optional[str]
    uploaded_by_name: Optional[str]
    uploaded_at:      datetime
    fresh_url:        Optional[str] = None
    is_added_to_inventory: bool = False


class WorkOrderReportRead(BaseModel):
    work_order_title: Optional[str] = None  # Raporlar ekranı (toplu liste) için
    store_name:       Optional[str] = None
    id:              UUID
    work_order_id:   UUID
    title:           str
    description:     Optional[str]
    severity:        str
    created_by_name: Optional[str]
    created_at:      datetime
    photo_count:     int = 0
    photos:          List[WorkOrderReportPhotoRead] = []


class WorkOrderStageRead(BaseModel):
    id:              UUID
    work_order_id:   UUID
    stage_order:     int
    stage_name:      str
    status:          str
    description:     Optional[str]
    updated_at:      Optional[datetime]
    updated_by_name: Optional[str]
    created_at:      datetime


class WorkOrderStageUpdate(BaseModel):
    status:      Optional[str] = None
    description: Optional[str] = None


class WorkOrderUpdate(BaseModel):
    title:             Optional[str] = None
    description:       Optional[str] = None
    assigned_to_name:  Optional[str] = None
    assigned_to_phone: Optional[str] = None
    assigned_to_user_id: Optional[UUID] = None
    stock_depot_id:    Optional[UUID] = None
    priority:          Optional[str] = None
    # Gönderilirse değişir; null servis türünü kaldırır. Gönderilmezse değişmez.
    service_type:      Optional[ServiceType] = None
    notification_method: Optional[NotificationMethod] = None
    due_date:          Optional[str] = None
    status:            Optional[str] = None


class WorkOrderPhotoRead(BaseModel):
    id:                    UUID
    work_order_id:         UUID
    file_key:              str
    file_name:             Optional[str]
    file_size_bytes:       Optional[int]
    mime_type:             Optional[str]
    photo_type:            str
    uploaded_by_name:      Optional[str]
    uploaded_at:           datetime
    is_added_to_inventory: bool
    vi_doc_id:             Optional[UUID]
    fresh_url:             Optional[str] = None


class AddPhotosToInventoryPayload(BaseModel):
    photo_ids: List[UUID]
    report_photo_ids: List[UUID] = Field(default_factory=list)
    category:  Optional[str] = "saha_gorseli"
    title:     Optional[str] = None


class PublicWorkOrderRead(BaseModel):
    id:                UUID
    project_id:        UUID
    project_name:      str
    project_no:        Optional[str] = None
    project_address:   Optional[str] = None
    project_phone:     Optional[str] = None
    work_type:         str
    work_type_label:   str
    title:             str
    description:       Optional[str] = None
    priority:          str
    status:            str
    location_url:      Optional[str] = None
    due_date:          Optional[datetime] = None
    photos:            List[dict] = []
    has_service_form:  bool = False


class PublicSubmit(BaseModel):
    status:            str   # started | completed | failed | cancelled | material_waiting | revisit
    completion_notes:  Optional[str] = None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _generate_token() -> str:
    return secrets.token_urlsafe(32)


def _parse_project_address(proj: Project) -> Optional[str]:
    if not proj or not proj.description:
        return None
    try:
        d = json.loads(proj.description)
        return d.get("adres") or None
    except Exception:
        return None


def _parse_project_phone(proj: Project) -> Optional[str]:
    if not proj or not proj.description:
        return None
    try:
        d = json.loads(proj.description)
        return d.get("tel1") or None
    except Exception:
        return None


def _parse_project_meta(proj: Project) -> dict:
    if not proj or not proj.description:
        return {}
    try:
        value = json.loads(proj.description)
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


async def _photo_inventory_refs(project_id: UUID, db: AsyncSession) -> tuple[dict[str, UUID], dict[str, UUID]]:
    """Görsel envanterdeki iş emri ve rapor fotoğrafı referanslarını döndürür."""
    # Eski/stamp edilmiş veritabanlarında görsel envanter kolonları bulunmayabilir.
    # Fotoğraf görüntüleme bu isteğe bağlı envanter kontrolü yüzünden tamamen bozulmasın.
    schema_check = await db.execute(text("""
        SELECT COUNT(*)
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'documents'
          AND column_name IN (
            'process_id', 'vi_meta', 'is_archive', 'archive_status',
            'transferred_project_id', 'transferred_category', 'transferred_at'
          )
    """))
    if schema_check.scalar_one() < 7:
        return {}, {}

    result = await db.execute(
        select(Document).where(
            Document.project_id == project_id,
            Document.doc_type == "visual_inventory",
        )
    )
    work_refs: dict[str, UUID] = {}
    report_refs: dict[str, UUID] = {}
    for document in result.scalars().all():
        try:
            meta = json.loads(document.vi_meta or "{}")
            if meta.get("source") == "work_order":
                work_refs[document.file_key] = document.id
            if meta.get("source") == "work_order_report":
                report_refs[document.file_key] = document.id
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
    return work_refs, report_refs


def _other_parties(wo: WorkOrder, actor: User) -> list[UUID]:
    """İşlemi yapan DIŞINDAKİ taraflar: iş emrini açan yönetici ve atanan
    kullanıcı. Kişi kendi yaptığı işlem için bildirim almaz."""
    parties = {wo.created_by, wo.assigned_to_user_id} - {None, actor.id}
    return list(parties)


def _ensure_work_order_access(wo: WorkOrder, user: User) -> None:
    if user.tenant_id and wo.tenant_id != user.tenant_id:
        raise HTTPException(403, "Bu iş emri şirket kapsamınız dışında.")
    if not _can_view_all_work_orders(user) and wo.assigned_to_user_id != user.id:
        raise HTTPException(403, "Bu iş emrine erişim yetkiniz yok.")


def _parse_date(d: Optional[str]) -> Optional[datetime]:
    if not d:
        return None
    try:
        parsed = datetime.fromisoformat(d.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        return None
    # Eksik yazılmış yıl (ör. 0002) termin olarak kaydedilmesin.
    if not 2000 <= parsed.year <= 2100:
        raise HTTPException(422, "Geçerli bir termin tarihi girin (yıl 2000 ile 2100 arasında olmalı).")
    return parsed


async def _get_active_link(work_order_id: UUID, db: AsyncSession) -> Optional[WorkOrderPublicLink]:
    result = await db.execute(
        select(WorkOrderPublicLink)
        .where(WorkOrderPublicLink.work_order_id == work_order_id, WorkOrderPublicLink.is_active == True)
        .order_by(desc(WorkOrderPublicLink.created_at))
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _log_activity(
    db: AsyncSession,
    work_order_id: UUID,
    project_id: UUID,
    activity_type: str,
    title: str,
    description: Optional[str] = None,
) -> None:
    """İş emri + mağaza kartı aktivite kaydı oluştur."""
    now = utc_now()
    db.add(WorkOrderActivity(
        id=uuid4(), work_order_id=work_order_id, project_id=project_id,
        activity_type=activity_type, title=title, description=description, created_at=now,
    ))
    db.add(StoreActivity(
        id=uuid4(), project_id=project_id,
        activity_type=f"work_order_{activity_type}",
        title=title, description=description, created_at=now,
    ))


_CLOSED_STATUSES = {"completed", "approved", "cancelled", "failed"}
# Saha bağlantısından (oturumsuz) verilebilen durumlar.
_PUBLIC_STATUSES = {"started", "completed", "failed", "material_waiting", "revisit"}
_VALID_STATUSES = {status.value for status in WorkOrderStatus}


def _ensure_status_change_allowed(wo: WorkOrder, new_status: str) -> None:
    """Tamamlanmış / iptal edilmiş iş emri yeniden açılamaz (stok düşülmüş, kayıt kapanmıştır).
    Aynı duruma tekrar istek (ör. ikinci kez "tamamlandı") zararsızdır ve izinlidir;
    tamamlanmış işin onaylanması (completed → approved) da izinlidir."""
    if new_status not in _VALID_STATUSES:
        raise HTTPException(400, "Geçersiz iş emri durumu.")
    current = _workflow_value(wo.status)
    if current in _CLOSED_STATUSES and new_status != current and not (current == "completed" and new_status == "approved"):
        raise HTTPException(409, "Tamamlanmış veya iptal edilmiş iş emrinin durumu değiştirilemez.")
    # Onay yalnız tamamlanmış işe verilir: aksi hâlde servis formu, nihai fotoğraf ve stok düşümü atlanırdı.
    if new_status == "approved" and current not in ("completed", "approved"):
        raise HTTPException(409, "Yalnızca tamamlanmış iş emri onaylanabilir.")


async def _require_service_form(db: AsyncSession, wo: WorkOrder) -> None:
    exists = await db.execute(
        select(WorkOrderServiceForm.id).where(WorkOrderServiceForm.work_order_id == wo.id).limit(1)
    )
    if exists.first() is None:
        raise HTTPException(400, "İşi tamamlamak için servis formunu yükleyin.")


async def _complete_stock(db: AsyncSession, wo: WorkOrder, actor: User) -> list[IssuedLine]:
    """Completion = the planned materials leave the cep depo, managers are told.

    A shortage aborts the whole completion (nothing is committed).
    """
    try:
        issued = await issue_planned_lines(db, work_order=wo, performed_by=actor.id)
    except HTTPException:
        await db.rollback()
        raise
    if issued:
        summary = ", ".join(f"{item.name} {format_quantity(item.quantity)} {item.unit}" for item in issued)
        await _log_activity(
            db, wo.id, wo.project_id, "stock_deducted",
            f"Cep depodan {len(issued)} kalem malzeme düşüldü", summary,
        )
        await notify_managers_of_issue(db, work_order=wo, actor=actor, issued=issued)
    return issued


async def _material_rows(db: AsyncSession, work_order_id: UUID) -> list[WorkOrderMaterialRead]:
    rows = (await db.execute(
        select(WorkOrderMaterial, RetailMaterial, RetailDepot)
        .join(RetailMaterial, RetailMaterial.id == WorkOrderMaterial.material_id)
        .join(RetailDepot, RetailDepot.id == WorkOrderMaterial.depot_id)
        .where(WorkOrderMaterial.work_order_id == work_order_id)
        .order_by(RetailMaterial.name)
    )).all()
    return [
        WorkOrderMaterialRead(
            id=line.id, material_id=material.id, sku=material.sku, name=material.name, spec=material.spec,
            unit=material.unit, quantity=line.quantity, depot_id=depot.id,
            depot_name=depot.name, depot_plate=depot.plate,
            status="issued" if line.movement_id else "planned", issued_at=line.issued_at,
        )
        for line, material, depot in rows
    ]


def _enrich(
    wo: WorkOrder,
    project: Project,
    photos: list,
    service_forms: list,
    link: Optional[WorkOrderPublicLink],
    reports: Optional[list] = None,
    region_name: Optional[str] = None,
    installation_project_name: Optional[str] = None,
) -> WorkOrderRead:
    project_meta = _parse_project_meta(project)
    work_type = _workflow_value(wo.work_type)
    priority = _workflow_value(wo.priority)
    status = _workflow_value(wo.status)
    return WorkOrderRead(
        id=wo.id,
        project_id=wo.project_id,
        project_name=project.name if project else None,
        project_no=project.project_no if project else None,
        project_region=project_meta.get("bolge") or project_meta.get("region") or region_name,
        project_city=project_meta.get("sehir") or project_meta.get("city"),
        project_address=project_meta.get("adres") or project_meta.get("address"),
        work_type=work_type,
        work_type_label=WORK_TYPE_LABELS.get(work_type, work_type),
        title=wo.title,
        description=wo.description,
        assigned_to_name=wo.assigned_to_name,
        assigned_to_phone=wo.assigned_to_phone,
        assigned_to_user_id=getattr(wo, "assigned_to_user_id", None),
        stock_depot_id=getattr(wo, "stock_depot_id", None),
        priority=priority,
        service_type=wo.service_type,
        service_type_label=SERVICE_TYPE_LABELS.get(wo.service_type) if wo.service_type else None,
        notification_method=wo.notification_method,
        notification_method_label=NOTIFICATION_METHOD_LABELS.get(wo.notification_method) if wo.notification_method else None,
        status=status,
        status_label=STATUS_LABELS.get(status, status),
        location_url=wo.location_url,
        due_date=wo.due_date,
        created_by_name=wo.created_by_name,
        sent_at=wo.sent_at,
        started_at=wo.started_at,
        completed_at=wo.completed_at,
        completion_notes=wo.completion_notes,
        created_at=wo.created_at,
        updated_at=wo.updated_at,
        photo_count=len(photos),
        has_service_form=len(service_forms) > 0,
        has_critical_report=any(report.severity == "critical" for report in (reports or [])),
        installation_project_id=wo.installation_project_id,
        installation_project_name=installation_project_name,
        project_linked_at=wo.project_linked_at,
        public_token=link.token if link else None,
        invoiced_at=wo.invoiced_at,
        invoiced_by_name=wo.invoiced_by_name,
    )


# ═══════════════════════════════════════════════════════════════════════════════
#  ADMIN ROUTES (JWT gerekli)
# ═══════════════════════════════════════════════════════════════════════════════

@router.post("", response_model=WorkOrderRead, status_code=201)
async def create_work_order(
    payload: WorkOrderCreate,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    proj = await db.get(Project, payload.project_id)
    if not proj:
        raise HTTPException(404, "Mağaza bulunamadı.")
    if not _can_view_all_work_orders(user):
        raise HTTPException(403, "İş emri oluşturma yetkiniz yok.")
    if user.tenant_id and proj.tenant_id != user.tenant_id:
        raise HTTPException(403, "Bu mağaza şirket kapsamınız dışında.")

    # Atanan çalışan zorunlu: stok onun cep deposundan düşülür.
    assigned_user = await db.get(User, payload.assigned_to_user_id)
    if not assigned_user or not assigned_user.is_active:
        raise HTTPException(400, "Atanacak aktif kullanıcı bulunamadı.")
    if proj.tenant_id and assigned_user.tenant_id != proj.tenant_id:
        raise HTTPException(403, "Kullanıcı mağazanın şirketi kapsamı dışında.")
    assigned_name  = assigned_user.full_name or assigned_user.email
    assigned_phone = assigned_user.phone or payload.assigned_to_phone
    installation = None
    if payload.installation_project_id:
        installation = await db.get(InstallationProject, payload.installation_project_id)
        if not installation or installation.tenant_id != proj.tenant_id or installation.status != "active":
            raise HTTPException(400, "Bağlanacak aktif proje bulunamadı.")
        if installation.store_id != proj.id:
            raise HTTPException(400, "İş emrinin mağazası projenin mağazasıyla aynı olmalıdır.")
        # Projeden açılan iş emri tipini korur (montaj = Proje, arıza = Arıza ...); malzeme cep depodan düşer.
        if payload.work_type not in WORK_TYPE_LABELS:
            raise HTTPException(400, "Geçersiz iş tipi.")
    elif payload.work_type == "project":
        raise HTTPException(400, "Proje iş emri bir projeye bağlı olmalıdır; projeyi Projeler ekranından açın.")
    # Projenin deposu yok (27.11.2026): projeye bağlı iş emrinde de malzeme çalışanın cep deposundan (araçtan) düşer.
    depot = await validate_work_order_depot(
        db, tenant_id=proj.tenant_id, depot_id=payload.stock_depot_id, assignee=assigned_user,
    )

    wo = WorkOrder(
        id=uuid4(),
        tenant_id=proj.tenant_id,
        project_id=payload.project_id,
        work_type=payload.work_type,
        title=payload.title,
        description=payload.description,
        assigned_to_name=assigned_name,
        assigned_to_phone=assigned_phone,
        assigned_to_user_id=payload.assigned_to_user_id,
        stock_depot_id=depot.id,
        installation_project_id=installation.id if installation else None,
        project_linked_at=utc_now() if installation else None,
        project_linked_by=user.id if installation else None,
        project_link_stage_id=(await _current_stage_id(db, installation.id)) if installation else None,
        priority=payload.priority or "normal",
        service_type=payload.service_type,
        notification_method=payload.notification_method,
        status=WorkOrderStatus.PLANNED.value,
        location_url=payload.location_url,
        due_date=_parse_date(payload.due_date),
        created_by=user.id,
        created_by_name=user.full_name,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(wo)

    # Public link oluştur
    token = _generate_token()
    link = WorkOrderPublicLink(
        id=uuid4(), work_order_id=wo.id, token=token,
        is_active=True, created_at=utc_now(),
    )
    db.add(link)

    await db.flush()  # wo.id kesinleşsin

    # Aşamaları otomatik oluştur (Hazırlık, Uygulama / İmalat, Tamamlandı)
    for order, name in DEFAULT_STAGES:
        db.add(WorkOrderStage(
            id=uuid4(), work_order_id=wo.id,
            stage_order=order, stage_name=name,
            status="planned", created_at=utc_now(),
        ))

    if wo.assigned_to_user_id:
        await notify(
            db, user_id=wo.assigned_to_user_id, tenant_id=wo.tenant_id, work_order_id=wo.id,
            category="work_order_assigned",
            title="Yeni iş emri atandı",
            body=f"{proj.name} — {wo.title}",
        )

    await db.commit()
    await db.refresh(wo)

    await _log_activity(db, wo.id, wo.project_id, "created", f"İş emri oluşturuldu: {wo.title}")
    await db.commit()

    return _enrich(wo, proj, [], [], link)


# ── Liste süzgeçleri (sunucu tarafı sayfalama, 27.11.2026) ─────────────────────
# Ekranlardaki durum grupları (services/managerWorkOrders.normalizeStatus ile birebir aynı).
_GROUP_STATUSES = {
    "in_progress": ("started", "material_waiting", "revisit"),
    "completed":   ("completed", "approved"),
    "cancelled":   ("cancelled", "failed"),
}
_NON_PLANNED = tuple(x for group in _GROUP_STATUSES.values() for x in group)
_CATEGORY_TYPES = {"ariza": ("fault", "repair"), "tadilat": ("renovation", "maintenance"),
                   "proje": ("project",), "yeni_yapim": ("manufacturing",)}
_PRIORITY_API = {"normal": "normal", "important": "urgent", "critical": "critical"}
_TR = ZoneInfo("Europe/Istanbul")


def _status_group_expr():
    return case(
        (WorkOrder.status.in_(_GROUP_STATUSES["in_progress"]), "in_progress"),
        (WorkOrder.status.in_(_GROUP_STATUSES["completed"]), "completed"),
        (WorkOrder.status.in_(_GROUP_STATUSES["cancelled"]), "cancelled"),
        else_="planned",
    )


def _overdue_expr():
    """Termini bugünden (Türkiye günü) önce olan, tamamlanmamış / iptal edilmemiş iş."""
    today = datetime.now(_TR).date()
    return and_(WorkOrder.status.not_in(_GROUP_STATUSES["completed"] + _GROUP_STATUSES["cancelled"]),
                WorkOrder.due_date.is_not(None), func.date(WorkOrder.due_date) < today)


def _tr_lower(value):
    """Türkçe büyük/küçük harf duyarsız arama. Veritabanı yerel ayarı Türkçe harfleri küçültmeyebilir;
    İ→i, I→ı ve Ğ Ü Ş Ö Ç açıkça çevrilir, kalan harfleri lower() küçültür."""
    return func.lower(func.translate(value, "İIĞÜŞÖÇ", "iığüşöç"))


def _scope_filters(user: User) -> list:
    filters = []
    if user.tenant_id:
        filters.append(WorkOrder.tenant_id == user.tenant_id)
    if not _can_view_all_work_orders(user):
        filters.append(WorkOrder.assigned_to_user_id == user.id)
    return filters


@router.get("/summary")
async def work_order_summary(
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
) -> dict:
    """Ekran sayıları tek sorguda: durum gruplarına göre adet, geciken ve kişi başı iş yükü."""
    group = _status_group_expr().label("grp")
    overdue = _overdue_expr().label("overdue")
    rows = (await db.execute(
        select(WorkOrder.assigned_to_user_id, group, overdue, func.count())
        .where(*_scope_filters(user)).group_by(WorkOrder.assigned_to_user_id, group, overdue)
    )).all()
    counts = {"planned": 0, "in_progress": 0, "completed": 0, "cancelled": 0, "overdue": 0}
    by_user: dict[str, dict[str, int]] = {}
    for user_id, grp, is_overdue, n in rows:
        counts[grp] += n
        mine = by_user.setdefault(str(user_id), {"planned": 0, "in_progress": 0, "completed": 0, "cancelled": 0, "overdue": 0}) if user_id else None
        if mine is not None:
            mine[grp] += n
        if is_overdue:
            counts["overdue"] += n
            if mine is not None:
                mine["overdue"] += n
    return {"counts": counts, "by_user": by_user}


@router.get("", response_model=List[WorkOrderRead])
async def list_work_orders(
    response: Response,
    project_id: Optional[UUID] = None,
    status:     Optional[str]  = None,
    work_type:  Optional[str]  = None,
    limit:      Optional[int]  = Query(None, ge=1, le=1000, description="Sayfa boyutu; verilmezse tüm kayıtlar"),
    offset:     int            = Query(0, ge=0),
    group:      Optional[str]  = Query(None, description="planned | in_progress | completed | cancelled"),
    overdue:    bool           = Query(False, description="Yalnız termini geçenler"),
    q:          Optional[str]  = Query(None, max_length=100, description="Başlık, mağaza adı/kodu veya çalışan"),
    category:   Optional[str]  = Query(None, description="ariza | tadilat | proje | yeni_yapim"),
    priority:   Optional[str]  = Query(None, description="normal | important | critical"),
    assignee:   Optional[UUID] = Query(None),
    assigned_only: bool        = Query(False),
    invoiced:   Optional[bool] = Query(None, description="Fatura durumu: true faturalandı, false faturalanmadı"),
    sort:       str            = Query("created", description="created | updated | priority_due"),
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    filters = _scope_filters(user)
    if group == "planned":
        filters.append(WorkOrder.status.not_in(_NON_PLANNED))
    elif group in _GROUP_STATUSES:
        filters.append(WorkOrder.status.in_(_GROUP_STATUSES[group]))
    if overdue:
        filters.append(_overdue_expr())
    if category in _CATEGORY_TYPES:
        filters.append(WorkOrder.work_type.in_(_CATEGORY_TYPES[category]))
    if priority in _PRIORITY_API:
        filters.append(WorkOrder.priority == _PRIORITY_API[priority])
    if assignee:
        filters.append(WorkOrder.assigned_to_user_id == assignee)
    if assigned_only:
        filters.append(WorkOrder.assigned_to_user_id.is_not(None))
    if invoiced is not None:
        filters.append(WorkOrder.invoiced_at.is_not(None) if invoiced else WorkOrder.invoiced_at.is_(None))
    needle = (q or "").strip().replace("İ", "i").replace("I", "ı").lower()
    if needle:
        pattern = f"%{needle}%"
        filters.append(or_(
            _tr_lower(WorkOrder.title).like(pattern), _tr_lower(func.coalesce(WorkOrder.assigned_to_name, "")).like(pattern),
            WorkOrder.project_id.in_(select(Project.id).where(or_(
                _tr_lower(Project.name).like(pattern), _tr_lower(func.coalesce(Project.project_no, "")).like(pattern)))),
        ))
    if project_id:
        filters.append(WorkOrder.project_id == project_id)
    if status:
        filters.append(WorkOrder.status == status)
    if work_type:
        filters.append(WorkOrder.work_type == work_type)

    # Eskiden en yeni 500 kayıtla sınırlıydı; sınır aşılınca listeler ve istatistikler sessizce eksik kalıyordu.
    total = (await db.execute(select(func.count()).select_from(WorkOrder).where(*filters))).scalar_one()
    response.headers["X-Total-Count"] = str(total)
    if sort == "updated":
        order = (desc(WorkOrder.updated_at), desc(WorkOrder.id))
    elif sort == "priority_due":
        rank = case((WorkOrder.priority == "critical", 0), (WorkOrder.priority == "urgent", 1), else_=2)
        order = (asc(rank), asc(WorkOrder.due_date).nulls_last(), desc(WorkOrder.created_at))
    else:
        order = (desc(WorkOrder.created_at), desc(WorkOrder.id))
    query = select(WorkOrder).where(*filters).order_by(*order).offset(offset)
    if limit is not None:
        query = query.limit(limit)
    result = await db.execute(query)
    wos = result.scalars().all()
    if not wos:
        return []

    wo_ids = [wo.id for wo in wos]
    project_ids = {wo.project_id for wo in wos if wo.project_id}

    projects_r = await db.execute(select(Project).where(Project.id.in_(project_ids)))
    projects_by_id = {p.id: p for p in projects_r.scalars().all()}
    # Meta alanında bölge yazmayan mağazalar için bölge adı region_id üzerinden gelir.
    region_ids = {p.region_id for p in projects_by_id.values() if p.region_id}
    region_names = {}
    if region_ids:
        regions_r = await db.execute(select(Region.id, Region.name).where(Region.id.in_(region_ids)))
        region_names = {row.id: row.name for row in regions_r}
    installation_ids = {wo.installation_project_id for wo in wos if wo.installation_project_id}
    installation_names = {}
    if installation_ids:
        inst_r = await db.execute(select(InstallationProject.id, InstallationProject.name).where(InstallationProject.id.in_(installation_ids)))
        installation_names = {row.id: row.name for row in inst_r}

    # Listede yalnız fotoğraf sayısı, "servis formu var mı" ve "kritik rapor var mı" gösterilir:
    # satırların tamamı yerine gruplu sayımlar çekilir (iş emri sayısı arttıkça yük artmasın).
    photo_counts = dict((await db.execute(
        select(WorkOrderPhoto.work_order_id, func.count()).where(WorkOrderPhoto.work_order_id.in_(wo_ids))
        .group_by(WorkOrderPhoto.work_order_id))).all())
    with_form = set((await db.execute(
        select(WorkOrderServiceForm.work_order_id).where(WorkOrderServiceForm.work_order_id.in_(wo_ids)).distinct())).scalars().all())
    with_critical = set((await db.execute(
        select(WorkOrderReport.work_order_id).where(WorkOrderReport.work_order_id.in_(wo_ids), WorkOrderReport.severity == "critical")
        .distinct())).scalars().all())

    # İlerleme yüzdesi aşamalardan hesaplanır: süreç başlatılınca ilk aşama "devam ediyor" olur
    # ama tamamlanan aşama yoksa ilerleme %0'dır. Son aşama (4) tamamlandıysa %100.
    stage_rows = (await db.execute(
        select(WorkOrderStage.work_order_id, WorkOrderStage.stage_order, WorkOrderStage.status)
        .where(WorkOrderStage.work_order_id.in_(wo_ids)))).all()
    stage_stats: dict = {}
    for wo_id, order_no, stage_status in stage_rows:
        total_done_final = stage_stats.setdefault(wo_id, [0, 0, False])
        total_done_final[0] += 1
        if stage_status == "completed":
            total_done_final[1] += 1
            if order_no == 4:
                total_done_final[2] = True

    # Aktif linkler: en yeni önce sıralanır, work_order başına ilkini alırız.
    links_by_wo: dict = {}
    links_r = await db.execute(
        select(WorkOrderPublicLink)
        .where(WorkOrderPublicLink.work_order_id.in_(wo_ids), WorkOrderPublicLink.is_active == True)
        .order_by(desc(WorkOrderPublicLink.created_at))
    )
    for link in links_r.scalars().all():
        links_by_wo.setdefault(link.work_order_id, link)

    out = []
    for wo in wos:
        item = _enrich(
            wo,
            projects_by_id.get(wo.project_id),
            [], [],
            links_by_wo.get(wo.id),
            [],
            region_names.get(getattr(projects_by_id.get(wo.project_id), "region_id", None)),
            installation_names.get(wo.installation_project_id),
        )
        item.photo_count = photo_counts.get(wo.id, 0)
        item.has_service_form = wo.id in with_form
        item.has_critical_report = wo.id in with_critical
        total, done, final_done = stage_stats.get(wo.id, (0, 0, False))
        if _workflow_value(wo.status) in ("completed", "approved") or final_done:
            item.progress_pct = 100
        else:
            item.progress_pct = round(done / total * 100) if total else 0
        out.append(item)
    return out


async def _report_reads(reports, db: AsyncSession, inventory_refs: Optional[dict] = None) -> list[WorkOrderReportRead]:
    """Raporları fotoğraflarıyla döndürür; fotoğraflar tek sorguda çekilir (rapor başına sorgu yok)."""
    if not reports:
        return []
    photos_r = await db.execute(
        select(WorkOrderReportPhoto)
        .where(WorkOrderReportPhoto.report_id.in_([rep.id for rep in reports]))
        .order_by(WorkOrderReportPhoto.uploaded_at)
    )
    photos_by_report: dict[UUID, list] = {}
    for p in photos_r.scalars().all():
        try:
            url = await storage.generate_presigned_url(p.file_key)
        except Exception:
            url = p.file_url
        photos_by_report.setdefault(p.report_id, []).append(WorkOrderReportPhotoRead(
            id=p.id, report_id=p.report_id,
            file_name=p.file_name, file_size_bytes=p.file_size_bytes,
            mime_type=p.mime_type, uploaded_by_name=p.uploaded_by_name,
            uploaded_at=p.uploaded_at, fresh_url=url,
            is_added_to_inventory=bool(inventory_refs) and p.file_key in inventory_refs,
        ))
    out = []
    for rep in reports:
        photo_reads = photos_by_report.get(rep.id, [])
        out.append(WorkOrderReportRead(
            id=rep.id, work_order_id=rep.work_order_id,
            title=rep.title, description=rep.description,
            severity=rep.severity, created_by_name=rep.created_by_name,
            created_at=rep.created_at,
            photo_count=len(photo_reads), photos=photo_reads,
        ))
    return out


@router.get("/reports", response_model=List[WorkOrderReportRead])
async def list_all_reports(
    limit: int = Query(1000, ge=1, le=5000),
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    """Raporlar ekranı: erişilebilen tüm iş emirlerinin saha raporları tek istekte."""
    query = select(WorkOrderReport).join(WorkOrder, WorkOrder.id == WorkOrderReport.work_order_id)
    if user.tenant_id:
        query = query.where(WorkOrder.tenant_id == user.tenant_id)
    if not _can_view_all_work_orders(user):
        query = query.where(WorkOrder.assigned_to_user_id == user.id)
    reports = (await db.execute(query.order_by(desc(WorkOrderReport.created_at)).limit(limit))).scalars().all()
    out = await _report_reads(reports, db)
    # Raporlar ekranı iş emri listesini çekmesin: başlık ve mağaza adı burada eklenir.
    wo_ids = {rep.work_order_id for rep in reports}
    if wo_ids:
        info = {row.id: row for row in (await db.execute(
            select(WorkOrder.id, WorkOrder.title, Project.name.label("store_name"))
            .outerjoin(Project, Project.id == WorkOrder.project_id).where(WorkOrder.id.in_(wo_ids))
        )).all()}
        for item in out:
            row = info.get(item.work_order_id)
            if row:
                item.work_order_title, item.store_name = row.title, row.store_name
    return out


@router.get("/{work_order_id}", response_model=WorkOrderRead)
async def get_work_order(
    work_order_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    proj = await db.get(Project, wo.project_id)
    photos_r = await db.execute(select(WorkOrderPhoto).where(WorkOrderPhoto.work_order_id == wo.id))
    forms_r  = await db.execute(select(WorkOrderServiceForm).where(WorkOrderServiceForm.work_order_id == wo.id))
    reports_r = await db.execute(select(WorkOrderReport).where(WorkOrderReport.work_order_id == wo.id))
    link = await _get_active_link(wo.id, db)
    installation = await db.get(InstallationProject, wo.installation_project_id) if wo.installation_project_id else None
    out = _enrich(wo, proj, photos_r.scalars().all(), forms_r.scalars().all(), link, reports_r.scalars().all(),
                  installation_project_name=installation.name if installation else None)
    if installation and _workflow_value(wo.work_type) != "project":
        out.project_link_removable = not await has_stock_history(db, wo.id)
    return out


# ── İş emri ↔ kurulum projesi isteğe bağlı köprüsü ───────────────────────────
# Bağlı iş emri tipini korur; malzemesi proje deposundan düşer ve bağlı arıza/bakım işlerinin malzeme
# tutarı projenin gerçekleşen maliyetine otomatik eklenir. Malzeme düşüldükten sonra bağ değişmez.

class ProjectLinkCreate(BaseModel):
    installation_project_id: UUID


async def _current_stage_id(db: AsyncSession, installation_project_id: UUID) -> Optional[UUID]:
    """Projenin o an yürüyen (ilk kapanmamış) aşaması."""
    row = await db.execute(
        select(InstallationProjectStage.id)
        .where(InstallationProjectStage.project_id == installation_project_id,
               InstallationProjectStage.status != "completed")
        .order_by(InstallationProjectStage.stage_order).limit(1))
    return row.scalar_one_or_none()


async def _managed_work_order(db: AsyncSession, user: User, work_order_id: UUID) -> WorkOrder:
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    if not _can_view_all_work_orders(user):
        raise HTTPException(403, "İş emrinin proje bağını yalnızca yöneticiler değiştirebilir.")
    return wo


@router.post("/{work_order_id}/project-link", response_model=WorkOrderRead)
async def link_work_order_to_project(
    work_order_id: UUID,
    payload: ProjectLinkCreate,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    """Var olan iş emrini aynı mağazadaki aktif kurulum projesine bağlar."""
    wo = await _managed_work_order(db, user, work_order_id)
    if wo.installation_project_id:
        raise HTTPException(409, "İş emri zaten bir projeye bağlı; önce mevcut bağı kaldırın.")
    if _workflow_value(wo.status) in _CLOSED_STATUSES:
        raise HTTPException(409, "Tamamlanan veya iptal edilen iş emri projeye bağlanamaz.")
    if await has_stock_history(db, wo.id):
        raise HTTPException(409, "Malzemesi düşülmüş iş emri projeye bağlanamaz.")
    installation = await db.get(InstallationProject, payload.installation_project_id)
    if not installation or installation.tenant_id != wo.tenant_id or installation.status != "active":
        raise HTTPException(400, "Bağlanacak aktif proje bulunamadı.")
    if installation.store_id != wo.project_id:
        raise HTTPException(400, "İş emrinin mağazası projenin mağazasıyla aynı olmalıdır.")
    # Deposu değişmez: malzeme çalışanın cep deposundan düşer, tutarı projenin maliyetine yazılır.
    stage_id = await _current_stage_id(db, installation.id)
    stage = await db.get(InstallationProjectStage, stage_id) if stage_id else None
    wo.installation_project_id = installation.id
    wo.project_linked_at, wo.project_linked_by, wo.project_link_stage_id = utc_now(), user.id, stage_id
    wo.updated_at = utc_now()
    await _log_activity(db, wo.id, wo.project_id, "project_linked", f"Projeye bağlandı: {installation.name}",
                        f"{user.full_name or user.email} bağladı" + (f"; proje {stage.name} aşamasındaydı." if stage else "."))
    await db.commit()
    return await get_work_order(wo.id, db, user)


@router.delete("/{work_order_id}/project-link", response_model=WorkOrderRead)
async def unlink_work_order_from_project(
    work_order_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    """Projeye sonradan bağlanmış iş emrinin bağını kaldırır; deposu (cep depo) değişmez."""
    wo = await _managed_work_order(db, user, work_order_id)
    if not wo.installation_project_id:
        raise HTTPException(409, "İş emri bir projeye bağlı değil.")
    if _workflow_value(wo.work_type) == "project":
        raise HTTPException(409, "Proje tipindeki iş emrinin bağı kaldırılamaz; gerekirse iş emrini iptal edin.")
    if await has_stock_history(db, wo.id):
        raise HTTPException(409, "Malzemesi düşülmüş iş emrinin bağı kaldırılamaz (tutarı proje maliyetine yazıldı).")
    installation = await db.get(InstallationProject, wo.installation_project_id)
    wo.installation_project_id = None
    wo.project_linked_at = wo.project_linked_by = wo.project_link_stage_id = None
    wo.updated_at = utc_now()
    await _log_activity(db, wo.id, wo.project_id, "project_unlinked",
                        f"Proje bağı kaldırıldı: {installation.name if installation else 'proje'}",
                        f"{user.full_name or user.email} kaldırdı.")
    await db.commit()
    return await get_work_order(wo.id, db, user)


@router.get("/{work_order_id}/materials", response_model=List[WorkOrderMaterialRead])
async def list_work_order_materials(
    work_order_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    return await _material_rows(db, wo.id)


@router.put("/{work_order_id}/materials", response_model=List[WorkOrderMaterialRead])
async def save_work_order_materials(
    work_order_id: UUID,
    payload: WorkOrderMaterialsSave,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    """Kullanılan malzeme listesini kaydet. Stok, iş tamamlanınca düşülür."""
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    if _workflow_value(wo.status) in _CLOSED_STATUSES:
        raise HTTPException(409, "Tamamlanan veya iptal edilen iş emrinde malzeme listesi değiştirilemez.")
    if not wo.stock_depot_id:
        raise HTTPException(409, "Bu iş emrine cep depo bağlı değil.")
    depot = await db.get(RetailDepot, wo.stock_depot_id)
    if not depot or not depot.is_active:
        raise HTTPException(409, "İş emrine bağlı cep depo pasif; yöneticiye başvurun.")
    await save_planned_lines(
        db, work_order=wo, depot=depot,
        lines=[(line.material_id, line.quantity) for line in payload.materials],
    )
    await db.commit()
    return await _material_rows(db, wo.id)


# ── İş emri malzeme fiyatları (yalnız yönetici) ──────────────────────────────
# Satırın fiyatı: elle girilmiş ya da iş tamamlanınca sabitlenmiş değer; yoksa malzeme
# kartının güncel fiyatı. Alış = malzemenin alış fiyatı, satış = birim fiyat.

PriceIn = Annotated[Decimal, SchemaField(ge=0, max_digits=14, decimal_places=4)]


class MaterialPricePatch(BaseModel):
    """Gönderilen alan değişir; null o işe özel fiyatı kaldırır ve katalog fiyatına döner."""
    purchase_price: Optional[PriceIn] = None
    sale_price: Optional[PriceIn] = None
    # Fiyatın para birimi; gönderilmezse satırdaki para birimi kalır.
    purchase_currency: Optional[Currency] = None
    sale_currency: Optional[Currency] = None


def _is_manager(user: User) -> bool:
    role = (user.default_role or "").lower()
    return is_platform_admin(user) or role in {"admin", "manager"}


def _catalog_price(material: RetailMaterial, field: str) -> tuple[Optional[Decimal], str]:
    """Malzeme kartındaki fiyat ve para birimi: "purchase" = alış, "sale" = birim fiyat."""
    if field == "purchase":
        return material.purchase_price, material.purchase_currency
    return material.unit_price, material.unit_currency


def _line_price(line: WorkOrderMaterial, material: RetailMaterial, field: str) -> tuple[Optional[Decimal], str]:
    """Satırda geçerli fiyat ve para birimi: işe özel / sabitlenmiş değer, yoksa malzeme kartı."""
    catalog, currency = _catalog_price(material, field)
    own = getattr(line, f"{field}_price")
    return (catalog, currency) if own is None else (own, getattr(line, f"{field}_currency") or currency)


async def _material_price_view(db: AsyncSession, wo: WorkOrder) -> dict:
    """Birim fiyatlar kendi para biriminde, toplamlar ve kâr TL. Kuru yazılmamış para birimi varsa
    ilgili toplam ve kâr None döner (missing_rates). Projeye bağlı işte projenin kuru kullanılır."""
    project = await db.get(InstallationProject, wo.installation_project_id) if wo.installation_project_id else None
    rates = rates_of(project or wo)
    used: set[str] = set()
    rows = (await db.execute(
        select(WorkOrderMaterial, RetailMaterial)
        .join(RetailMaterial, RetailMaterial.id == WorkOrderMaterial.material_id)
        .where(WorkOrderMaterial.work_order_id == wo.id)
        .order_by(RetailMaterial.name)
    )).all()
    lines = []
    totals: dict[str, Optional[Decimal]] = {"purchase": Decimal("0"), "sale": Decimal("0")}
    missing = {"purchase": 0, "sale": 0}
    for line, material in rows:
        out = {"id": line.id, "material_id": material.id, "sku": material.sku, "name": material.name,
               "spec": material.spec, "unit": material.unit, "quantity": line.quantity,
               "status": "issued" if line.movement_id else "planned", "issued_at": line.issued_at,
               "fixed": line.prices_fixed_at is not None}
        line_known = True
        for field, manual in (("purchase", line.purchase_price_manual), ("sale", line.sale_price_manual)):
            price, currency = _line_price(line, material, field)
            catalog, catalog_currency = _catalog_price(material, field)
            total = to_try(line.quantity * price, currency, rates) if price is not None else None
            out[f"{field}_price"] = price
            out[f"{field}_currency"] = currency
            out[f"{field}_catalog"] = catalog
            out[f"{field}_catalog_currency"] = catalog_currency
            out[f"{field}_manual"] = manual
            out[f"{field}_total"] = total
            if price is None:
                missing[field] += 1
                continue
            if price:
                used.add(currency)
            if total is None:
                line_known = False
                totals[field] = None
            elif totals[field] is not None:
                totals[field] += total
        out["profit"] = (out["sale_total"] or Decimal("0")) - (out["purchase_total"] or Decimal("0")) if line_known else None
        lines.append(out)
    profit = None if None in totals.values() else totals["sale"] - totals["purchase"]
    changes = (await db.execute(
        select(WorkOrderMaterialPriceChange, RetailMaterial.name, User.full_name)
        .join(RetailMaterial, RetailMaterial.id == WorkOrderMaterialPriceChange.material_id)
        .outerjoin(User, User.id == WorkOrderMaterialPriceChange.changed_by)
        .where(WorkOrderMaterialPriceChange.work_order_id == wo.id)
        .order_by(WorkOrderMaterialPriceChange.changed_at.desc()).limit(50)
    )).all()
    return {
        "lines": lines,
        "totals": {"purchase": totals["purchase"], "sale": totals["sale"], "profit": profit,
                   "margin_pct": round(float(profit / totals["sale"] * 100), 1) if profit is not None and totals["sale"] else None},
        "missing": missing,
        "rates": {"eur_rate": rates["EUR"], "usd_rate": rates["USD"],
                  "project_id": project.id if project else None, "project_name": project.name if project else None},
        "rate_currencies": foreign(used),
        "missing_rates": [code for code in foreign(used) if not rates[code]],
        "history": [{"material_name": name, "field": c.field, "old_price": c.old_price, "new_price": c.new_price,
                     "old_currency": c.old_currency, "new_currency": c.new_currency,
                     "reverted": c.reverted, "changed_by_name": who, "changed_at": c.changed_at}
                    for c, name, who in changes],
    }


async def _manager_work_order(db: AsyncSession, user: User, work_order_id: UUID) -> WorkOrder:
    if not _is_manager(user):
        raise HTTPException(403, "Malzeme fiyatlarını yalnız yönetici görür.")
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    return wo


@router.get("/{work_order_id}/material-prices")
async def get_material_prices(
    work_order_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """İş emrindeki malzemelerin alış/satış fiyatları, toplamlar ve kâr (yalnız yönetici)."""
    return await _material_price_view(db, await _manager_work_order(db, user, work_order_id))


@router.put("/{work_order_id}/rates")
async def set_work_order_rates(
    work_order_id: UUID, body: RatesPatch, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Malzeme toplamlarını TL'ye çeviren kur (yalnız yönetici). Projeye bağlı işte kur projeye yazılır."""
    wo = await _manager_work_order(db, user, work_order_id)
    if wo.installation_project_id:
        raise HTTPException(409, "Bu iş emri bir projeye bağlı; kuru projenin sayfasından yazın.")
    apply_rates(wo, body)
    wo.updated_at = utc_now()
    await db.commit()
    return await _material_price_view(db, wo)


@router.patch("/{work_order_id}/material-prices/{line_id}")
async def update_material_price(
    work_order_id: UUID, line_id: UUID, body: MaterialPricePatch,
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Bu iş emrine özel alış/satış fiyatı girer ya da kaldırır; malzeme kartı değişmez."""
    wo = await _manager_work_order(db, user, work_order_id)
    line = await db.get(WorkOrderMaterial, line_id)
    if line is None or line.work_order_id != wo.id:
        raise HTTPException(404, "Malzeme satırı bulunamadı.")
    material = await db.get(RetailMaterial, line.material_id)
    now = utc_now()
    for field in body.model_fields_set & {"purchase_price", "sale_price"}:
        key = field.removesuffix("_price")
        catalog, catalog_currency = _catalog_price(material, key)
        old, old_currency = _line_price(line, material, key)
        new = getattr(body, field)
        if new is None:
            # Katalog fiyatına dön: sabitlenmiş işte bugünkü katalog fiyatı, açık işte boş (güncel okunur).
            setattr(line, field, catalog if line.prices_fixed_at else None)
            setattr(line, f"{key}_currency", catalog_currency if line.prices_fixed_at else None)
            setattr(line, f"{field}_manual", False)
            new_value, new_currency, reverted = catalog, catalog_currency, True
        else:
            new_currency = getattr(body, f"{key}_currency") or old_currency
            setattr(line, field, new)
            setattr(line, f"{key}_currency", new_currency)
            setattr(line, f"{field}_manual", True)
            new_value, reverted = new, False
        if (old, old_currency) != (new_value, new_currency) or reverted:
            db.add(WorkOrderMaterialPriceChange(
                id=uuid4(), tenant_id=wo.tenant_id, work_order_id=wo.id, material_id=line.material_id,
                field=key, old_price=old, new_price=new_value, reverted=reverted,
                old_currency=old_currency if old is not None else None,
                new_currency=new_currency if new_value is not None else None, changed_by=user.id, changed_at=now,
            ))
    line.updated_at = now
    await db.commit()
    return await _material_price_view(db, wo)


@router.get("/{work_order_id}/service-forms", response_model=List[WorkOrderServiceFormRead])
async def list_service_forms(
    work_order_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    rows = (await db.execute(
        select(WorkOrderServiceForm)
        .where(WorkOrderServiceForm.work_order_id == wo.id)
        .order_by(WorkOrderServiceForm.uploaded_at)
    )).scalars().all()
    out = []
    for form in rows:
        try:
            url = await storage.generate_presigned_url(form.file_key)
        except Exception:
            url = form.file_url
        out.append(WorkOrderServiceFormRead(
            id=form.id, file_name=form.file_name, file_size_bytes=form.file_size_bytes,
            uploaded_by_name=form.uploaded_by_name, uploaded_at=form.uploaded_at,
            year=form.year, month=form.month, url=url,
        ))
    return out


class StoreServiceFormRead(WorkOrderServiceFormRead):
    work_order_id:     UUID
    work_order_title:  str
    work_order_status: str


@router.get("/store-service-forms/{store_id}", response_model=List[StoreServiceFormRead])
async def list_store_service_forms(
    store_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    """Mağaza kartı: bu mağazanın iş emirlerine yüklenen servis formları (yeniden eskiye).

    Tümünü görme yetkisi olmayan kullanıcı yalnız kendisine atanan iş emirlerinin formlarını görür.
    """
    query = (
        select(WorkOrderServiceForm, WorkOrder)
        .join(WorkOrder, WorkOrder.id == WorkOrderServiceForm.work_order_id)
        .where(WorkOrder.project_id == store_id)
        .order_by(desc(WorkOrderServiceForm.uploaded_at))
    )
    if user.tenant_id:
        query = query.where(WorkOrder.tenant_id == user.tenant_id)
    if not _can_view_all_work_orders(user):
        query = query.where(WorkOrder.assigned_to_user_id == user.id)
    out = []
    for form, wo in (await db.execute(query)).all():
        try:
            url = await storage.generate_presigned_url(form.file_key)
        except Exception:
            url = form.file_url
        out.append(StoreServiceFormRead(
            id=form.id, file_name=form.file_name, file_size_bytes=form.file_size_bytes,
            uploaded_by_name=form.uploaded_by_name, uploaded_at=form.uploaded_at,
            year=form.year, month=form.month, url=url,
            work_order_id=wo.id, work_order_title=wo.title,
            work_order_status=STATUS_LABELS.get(_workflow_value(wo.status), _workflow_value(wo.status)),
        ))
    return out


SERVICE_FORM_MAX_BYTES = 15 * 1024 * 1024
PHOTO_MAX_BYTES = 25 * 1024 * 1024


def _check_photo_size(content: bytes) -> None:
    if not content:
        raise HTTPException(400, "Boş dosya yüklenemez.")
    if len(content) > PHOTO_MAX_BYTES:
        raise HTTPException(413, "Dosya en fazla 25 MB olabilir.")


@router.post("/{work_order_id}/service-forms", response_model=WorkOrderServiceFormRead, status_code=201)
async def upload_service_form(
    work_order_id: UUID,
    file: UploadFile = File(...),
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    """Servis formu (fotoğrafı veya PDF) — yalnızca bu bölümden yüklenir."""
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    if _workflow_value(wo.status) in {"cancelled", "failed"}:
        raise HTTPException(409, "İptal edilen iş emrine servis formu eklenemez.")
    content_type = file.content_type or ""
    if not (content_type.startswith("image/") or content_type == "application/pdf"):
        raise HTTPException(400, "Servis formu JPG, PNG veya PDF olmalıdır.")
    content = await file.read()
    if not content:
        raise HTTPException(400, "Boş dosya yüklenemez.")
    if len(content) > SERVICE_FORM_MAX_BYTES:
        raise HTTPException(413, "Servis formu en fazla 15 MB olabilir.")

    safe_name = sanitize_filename(file.filename or "servis-formu.jpg")
    file_key = f"work-orders/{wo.id}/service-forms/{int(time.time())}_{safe_name}"
    uploaded_key = await storage.upload_file(file_content=content, file_key=file_key, content_type=content_type)
    file_url = await storage.generate_presigned_url(uploaded_key)

    now = utc_now()
    form = WorkOrderServiceForm(
        id=uuid4(), work_order_id=wo.id, project_id=wo.project_id,
        year=now.year, month=now.month,
        file_key=uploaded_key, file_url=file_url,
        file_name=file.filename, file_size_bytes=len(content),
        uploaded_by_name=user.full_name, uploaded_at=now,
    )
    db.add(form)
    await _log_activity(db, wo.id, wo.project_id, "service_form_uploaded", "Servis formu yüklendi")
    await db.commit()
    return WorkOrderServiceFormRead(
        id=form.id, file_name=form.file_name, file_size_bytes=form.file_size_bytes,
        uploaded_by_name=form.uploaded_by_name, uploaded_at=form.uploaded_at,
        year=form.year, month=form.month, url=file_url,
    )


@router.delete("/{work_order_id}/service-forms/{form_id}", status_code=204)
async def delete_service_form(
    work_order_id: UUID,
    form_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    form = await db.get(WorkOrderServiceForm, form_id)
    if not form or form.work_order_id != wo.id:
        raise HTTPException(404, "Servis formu bulunamadı.")
    if _workflow_value(wo.status) in {"completed", "approved"}:
        raise HTTPException(409, "Tamamlanan iş emrinin servis formu silinemez.")
    await db.delete(form)
    await db.commit()


@router.patch("/{work_order_id}", response_model=WorkOrderRead)
async def update_work_order(
    work_order_id: UUID,
    payload: WorkOrderUpdate,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    if not _can_view_all_work_orders(user):
        if not payload.model_fields_set.issubset({"status"}):
            raise HTTPException(403, "Bu iş emrinde yalnızca süreç durumu güncellenebilir.")
        if payload.status not in {"started", "completed"}:
            raise HTTPException(400, "Geçersiz süreç durumu.")
    if payload.status is not None:
        _ensure_status_change_allowed(wo, payload.status)

    if payload.title is not None:           wo.title = payload.title
    if payload.description is not None:     wo.description = payload.description
    if payload.assigned_to_name is not None: wo.assigned_to_name = payload.assigned_to_name
    if payload.assigned_to_phone is not None: wo.assigned_to_phone = payload.assigned_to_phone
    if payload.assigned_to_user_id is not None:
        assigned_user = await db.get(User, payload.assigned_to_user_id)
        if not assigned_user or not assigned_user.is_active:
            raise HTTPException(400, "Atanacak aktif kullanıcı bulunamadı.")
        if user.tenant_id and assigned_user.tenant_id != user.tenant_id:
            raise HTTPException(403, "Kullanıcı şirket kapsamınız dışında.")
        previous_assignee_id = wo.assigned_to_user_id
        if assigned_user.id != previous_assignee_id:
            # Stok yeni çalışanın cep deposundan düşeceği için depo da onunkine geçer.
            issued_row = await db.execute(select(WorkOrderMaterial.id).where(
                WorkOrderMaterial.work_order_id == wo.id, WorkOrderMaterial.movement_id.is_not(None)).limit(1))
            if issued_row.first() is not None or _workflow_value(wo.status) in _CLOSED_STATUSES:
                raise HTTPException(409, "Tamamlanan veya stok düşülmüş iş emri başka çalışana devredilemez.")
            owned = (await db.execute(select(RetailDepot).where(
                RetailDepot.assigned_user_id == assigned_user.id, RetailDepot.kind == "vehicle",
                RetailDepot.is_active == True))).scalars().all()
            if payload.stock_depot_id:
                new_depot = await validate_work_order_depot(
                    db, tenant_id=wo.tenant_id, depot_id=payload.stock_depot_id, assignee=assigned_user)
            elif len(owned) == 1:
                new_depot = owned[0]
            else:
                raise HTTPException(409, (
                    "Yeni çalışana zimmetli cep depo yok." if not owned
                    else "Yeni çalışanın birden fazla cep deposu var; depoyu seçin."))
            wo.stock_depot_id = new_depot.id
            await db.execute(update(WorkOrderMaterial).where(
                WorkOrderMaterial.work_order_id == wo.id, WorkOrderMaterial.movement_id.is_(None),
            ).values(depot_id=new_depot.id, updated_at=utc_now()))
        wo.assigned_to_user_id = assigned_user.id
        wo.assigned_to_name = assigned_user.full_name or assigned_user.email
        wo.assigned_to_phone = assigned_user.phone
        # İş emri başka birine devredildiyse yeni atanan kişiye haber ver.
        if assigned_user.id != previous_assignee_id and assigned_user.id != user.id:
            await notify(
                db, user_id=assigned_user.id, tenant_id=wo.tenant_id, work_order_id=wo.id,
                category="work_order_assigned",
                title="Yeni iş emri atandı",
                body=wo.title,
            )
    if payload.priority is not None:        wo.priority = payload.priority
    if "service_type" in payload.model_fields_set: wo.service_type = payload.service_type
    if "notification_method" in payload.model_fields_set: wo.notification_method = payload.notification_method
    if payload.due_date is not None:        wo.due_date = _parse_date(payload.due_date)
    if payload.status is not None:
        stages_r = await db.execute(
            select(WorkOrderStage)
            .where(WorkOrderStage.work_order_id == wo.id)
            .order_by(WorkOrderStage.stage_order)
        )
        order_stages = list(stages_r.scalars().all())
        if payload.status == "completed":
            completion_photos = await db.execute(
                select(WorkOrderPhoto).where(
                    WorkOrderPhoto.work_order_id == wo.id,
                    WorkOrderPhoto.photo_type == "completion",
                )
            )
            if not completion_photos.scalars().first():
                raise HTTPException(400, "İşi tamamlamak için en az bir nihai fotoğraf yükleyin.")
            if _workflow_value(wo.status) != "completed":
                await _require_service_form(db, wo)
                await _complete_stock(db, wo, user)
            completed_at = utc_now()
            wo.completed_at = completed_at
            for item in order_stages:
                item.status = "completed"
                item.updated_at = completed_at
                item.updated_by_name = user.full_name
        if payload.status == "started" and not wo.started_at:
            wo.started_at = utc_now()
        if payload.status == "started" and order_stages and all(item.status == "planned" for item in order_stages):
            order_stages[0].status = "in_progress"
            order_stages[0].updated_at = utc_now()
            order_stages[0].updated_by_name = user.full_name
        wo.status = payload.status
        await _log_activity(
            db, wo.id, wo.project_id, "status_updated",
            f"İş emri durumu güncellendi: {STATUS_LABELS.get(payload.status, payload.status)}",
        )
        # Süreci başlatan/tamamlayan kullanıcı, iş emrini oluşturan yöneticinin
        # kendisi değilse yöneticiye bildirim gönder.
        if wo.created_by and wo.created_by != user.id:
            if payload.status == "started":
                await notify(
                    db, user_id=wo.created_by, tenant_id=wo.tenant_id, work_order_id=wo.id,
                    category="work_order_started",
                    title="Süreç başlatıldı",
                    body=f"{user.full_name} — {wo.title}",
                )
            elif payload.status == "completed":
                await notify(
                    db, user_id=wo.created_by, tenant_id=wo.tenant_id, work_order_id=wo.id,
                    category="work_order_completed",
                    title="İş emri tamamlandı",
                    body=f"{user.full_name} — {wo.title}",
                )
        # İptal / onay karşı tarafa (atanan saha kullanıcısı) bildirilir: iptal edilen işe gidilmesin.
        if payload.status in ("cancelled", "approved"):
            for recipient_id in _other_parties(wo, user):
                await notify(
                    db, user_id=recipient_id, tenant_id=wo.tenant_id, work_order_id=wo.id,
                    category=f"work_order_{payload.status}",
                    title="İş emri iptal edildi" if payload.status == "cancelled" else "İş emri onaylandı",
                    body=f"{user.full_name} — {wo.title}",
                )
    wo.updated_at = utc_now()

    await db.commit()
    await db.refresh(wo)

    proj = await db.get(Project, wo.project_id)
    photos_r = await db.execute(select(WorkOrderPhoto).where(WorkOrderPhoto.work_order_id == wo.id))
    forms_r  = await db.execute(select(WorkOrderServiceForm).where(WorkOrderServiceForm.work_order_id == wo.id))
    reports_r = await db.execute(select(WorkOrderReport).where(WorkOrderReport.work_order_id == wo.id))
    link = await _get_active_link(wo.id, db)
    return _enrich(wo, proj, photos_r.scalars().all(), forms_r.scalars().all(), link, reports_r.scalars().all())


@router.delete("/{work_order_id}", status_code=204)
async def delete_work_order(
    work_order_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    if not _can_view_all_work_orders(user):
        raise HTTPException(403, "İş emri silme yetkiniz yok.")
    if await has_stock_history(db, wo.id):
        raise HTTPException(
            409,
            "Stok hareketi bulunan iş emri silinemez (denetim kaydı korunur). "
            "Bunun yerine iptal edin; işe başlanmadıysa stok otomatik iade edilir.",
        )

    # İş emri kalıcı olarak silindiği için bildirimde work_order_id
    # referansı tutmuyoruz (tıklanınca zaten 404 verir) — sadece başlığı kaydediyoruz.
    if wo.assigned_to_user_id and wo.assigned_to_user_id != user.id:
        await notify(
            db, user_id=wo.assigned_to_user_id, tenant_id=wo.tenant_id,
            category="work_order_deleted",
            title="İş emri silindi",
            body=wo.title,
        )

    # Mağaza kartına silme kaydı düş (iş emri silindikten sonra project_id kaybolur)
    db.add(StoreActivity(
        id=uuid4(), project_id=wo.project_id,
        activity_type="work_order_deleted",
        title=f"İş emri silindi: {wo.title}",
        created_at=utc_now(),
    ))

    # Personel ücretleri iş emrinden bağımsızdır: silinmez, hakedişte kalır. İş emri
    # kaybolacağı için başlık / mağaza / iş türü ücrete kopyalanır, bağlantı boşaltılır.
    store = await db.get(Project, wo.project_id) if wo.project_id else None
    work_type = getattr(wo.work_type, "value", wo.work_type)
    await db.execute(
        update(PersonnelPayment).where(PersonnelPayment.work_order_id == work_order_id).values(
            work_order_id=None, wo_title=(wo.title or "")[:300] or None,
            wo_store_name=(store.name if store else None), wo_work_type=work_type, wo_deleted_at=utc_now(),
        )
    )
    await db.execute(
        update(PersonnelPaymentChange).where(PersonnelPaymentChange.work_order_id == work_order_id)
        .values(work_order_id=None)
    )

    # Henüz stoktan düşülmemiş (planlı) malzeme satırları iş emriyle birlikte silinir;
    # stok hareketi olan iş emri yukarıda zaten reddedildi.
    await db.execute(delete(WorkOrderMaterial).where(
        WorkOrderMaterial.work_order_id == work_order_id, WorkOrderMaterial.movement_id.is_(None)))

    # Child tabloları FK kısıtı oluşturmadan önce sil.
    # R2/OCI objeleri FİZİKSEL olarak silinmez (yalnızca DB kayıtları) — dosya
    # depolamada kalır; yedekleme sistemi ve bucket-retention politikasıyla
    # uyum için mağaza kartı envanter referansına bakılmaksızın korunur.
    # Report photos önce silinmeli (report'lara FK var)
    reports_r = await db.execute(select(WorkOrderReport).where(WorkOrderReport.work_order_id == work_order_id))
    for rep in reports_r.scalars().all():
        rp_r = await db.execute(select(WorkOrderReportPhoto).where(WorkOrderReportPhoto.report_id == rep.id))
        for rp in rp_r.scalars().all():
            await db.delete(rp)
        await db.flush()
        await db.delete(rep)
    await db.flush()

    photos_r = await db.execute(select(WorkOrderPhoto).where(WorkOrderPhoto.work_order_id == work_order_id))
    for photo in photos_r.scalars().all():
        await db.delete(photo)
    await db.flush()

    for child_model in [
        WorkOrderActivity, WorkOrderServiceForm,
        WorkOrderPublicLink, WorkOrderStage, WorkOrderMaterialPriceChange,
    ]:
        rows = await db.execute(
            select(child_model).where(child_model.work_order_id == work_order_id)
        )
        for row in rows.scalars().all():
            await db.delete(row)

    # Bu iş emrine bağlı eski bildirimler (atandı / başlatıldı / aşama) silinmez,
    # yalnızca bağlantıları boşaltılır. Veritabanındaki FK kuralına (ON DELETE
    # SET NULL) güvenmiyoruz: tablo migration yerine create_all ile oluşmuşsa
    # o kural yoktur ve silme FK ihlaliyle 500 verir.
    await db.execute(
        update(Notification).where(Notification.work_order_id == work_order_id).values(work_order_id=None)
    )

    await db.flush()
    await db.delete(wo)
    await db.commit()


# ── Raporlar ─────────────────────────────────────────────────────────────────

@router.post("/{work_order_id}/reports", response_model=WorkOrderReportRead, status_code=201)
async def create_report(
    work_order_id: UUID,
    title:        str         = Form(...),
    description:  str         = Form(""),
    severity:     str         = Form("normal"),
    files:        List[UploadFile] = File(default=[]),
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    if _workflow_value(wo.status) in _CLOSED_STATUSES:
        raise HTTPException(409, "Kapanmış iş emrine rapor eklenemez.")
    if severity not in ("normal", "important", "critical"):
        raise HTTPException(422, "Önem derecesi Normal, Önemli veya Kritik olmalı.")
    if not title.strip():
        raise HTTPException(422, "Rapor başlığı boş olamaz.")

    report = WorkOrderReport(
        id=uuid4(), work_order_id=wo.id,
        title=title.strip(),
        description=description.strip() or None,
        severity=severity,
        created_by_name=user.full_name,
        created_by=user.id,
        created_at=utc_now(),
    )
    db.add(report)
    await db.flush()

    report_photos: list[WorkOrderReportPhotoRead] = []
    for upload in (files or []):
        if not upload.filename:
            continue
        content = await upload.read()
        if not content:
            continue
        safe_name = sanitize_filename(upload.filename)
        file_key  = f"work-orders/{work_order_id}/reports/{report.id}/{int(time.time())}_{safe_name}"
        uploaded_key = await storage.upload_file(
            file_content=content, file_key=file_key, content_type=upload.content_type,
        )
        file_url = await storage.generate_presigned_url(uploaded_key)
        rp = WorkOrderReportPhoto(
            id=uuid4(), report_id=report.id, work_order_id=wo.id,
            file_key=uploaded_key, file_url=file_url,
            file_name=upload.filename, file_size_bytes=len(content),
            mime_type=upload.content_type,
            uploaded_by_name=user.full_name, uploaded_at=utc_now(),
        )
        db.add(rp)
        report_photos.append(WorkOrderReportPhotoRead(
            id=rp.id, report_id=rp.report_id,
            file_name=rp.file_name, file_size_bytes=rp.file_size_bytes,
            mime_type=rp.mime_type, uploaded_by_name=rp.uploaded_by_name,
            uploaded_at=rp.uploaded_at, fresh_url=file_url,
            is_added_to_inventory=False,
        ))

    await _log_activity(db, wo.id, wo.project_id, "report_created", f"Rapor eklendi: {title}")
    for recipient_id in _other_parties(wo, user):
        await notify(
            db, user_id=recipient_id, tenant_id=wo.tenant_id, work_order_id=wo.id,
            category="work_order_report_added",
            title="Yeni saha raporu",
            body=f"{user.full_name} — {wo.title}: {report.title}",
        )
    if report.severity == "critical":
        await notify_critical_report(db, work_order=wo, actor=user, report_title=report.title,
                                     already_notified=set(_other_parties(wo, user)))
    await db.commit()

    return WorkOrderReportRead(
        id=report.id, work_order_id=report.work_order_id,
        title=report.title, description=report.description,
        severity=report.severity, created_by_name=report.created_by_name,
        created_at=report.created_at,
        photo_count=len(report_photos), photos=report_photos,
    )


@router.get("/{work_order_id}/reports", response_model=List[WorkOrderReportRead])
async def list_reports(
    work_order_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)

    reports_r = await db.execute(
        select(WorkOrderReport)
        .where(WorkOrderReport.work_order_id == work_order_id)
        .order_by(desc(WorkOrderReport.created_at))
    )
    reports = reports_r.scalars().all()
    _, inventory_refs = await _photo_inventory_refs(wo.project_id, db)
    return await _report_reads(reports, db, inventory_refs)


@router.delete("/{work_order_id}/reports/{report_id}", status_code=204)
async def delete_report(
    work_order_id: UUID,
    report_id:     UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    rep = await db.get(WorkOrderReport, report_id)
    if not rep or rep.work_order_id != work_order_id:
        raise HTTPException(404, "Rapor bulunamadı.")
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    # Oluşturulan saha raporunu yalnız yönetici siler (kullanıcı kararı, 27.11.2026).
    if not _can_view_all_work_orders(user):
        raise HTTPException(403, "Raporu yalnızca yönetici silebilir.")
    # R2/OCI objesi fiziksel olarak silinmez — yalnızca DB kaydı kaldırılır
    # (bkz. delete_work_order_photo üzerindeki aynı kural açıklaması).
    photos_r = await db.execute(
        select(WorkOrderReportPhoto).where(WorkOrderReportPhoto.report_id == report_id)
    )
    for p in photos_r.scalars().all():
        await db.delete(p)
    await db.flush()
    await db.delete(rep)
    await db.commit()


# ── Aşamalar ──────────────────────────────────────────────────────────────────

@router.get("/{work_order_id}/stages", response_model=List[WorkOrderStageRead])
async def list_stages(
    work_order_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)

    stages_r = await db.execute(
        select(WorkOrderStage)
        .where(WorkOrderStage.work_order_id == work_order_id)
        .order_by(WorkOrderStage.stage_order)
    )
    stages = stages_r.scalars().all()
    renamed = False
    for item in stages:
        if item.stage_name == "Tamamlama":
            item.stage_name = "Tamamlandı"
            renamed = True
    if renamed:
        await db.commit()

    # Eski iş emirleri için aşama yoksa otomatik oluştur
    if not stages:
        for order, name in DEFAULT_STAGES:
            s = WorkOrderStage(
                id=uuid4(), work_order_id=wo.id,
                stage_order=order, stage_name=name,
                status="planned", created_at=utc_now(),
            )
            db.add(s)
        await db.commit()
        stages_r2 = await db.execute(
            select(WorkOrderStage)
            .where(WorkOrderStage.work_order_id == work_order_id)
            .order_by(WorkOrderStage.stage_order)
        )
        stages = stages_r2.scalars().all()

    return [WorkOrderStageRead(
        id=s.id, work_order_id=s.work_order_id,
        stage_order=s.stage_order, stage_name=s.stage_name,
        status=s.status, description=s.description,
        updated_at=s.updated_at, updated_by_name=s.updated_by_name,
        created_at=s.created_at,
    ) for s in stages]


@router.patch("/{work_order_id}/stages/{stage_id}", response_model=WorkOrderStageRead)
async def update_stage(
    work_order_id: UUID,
    stage_id:      UUID,
    payload: WorkOrderStageUpdate,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    stage = await db.get(WorkOrderStage, stage_id)
    if not stage or stage.work_order_id != work_order_id:
        raise HTTPException(404, "Aşama bulunamadı.")

    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)

    # Aşamalar sırayla ilerler (18.12.2026): kullanıcı durum seçmez; sıradaki aşamayı
    # tamamlar ("completed") ya da son tamamladığı aşamayı geri alır ("in_progress").
    # Aynı durumun tekrar gönderilmesi yalnız not güncellemesidir.
    status_changed = payload.status is not None and payload.status != stage.status
    if status_changed:
        if _workflow_value(wo.status) in _CLOSED_STATUSES:
            raise HTTPException(409, "Tamamlanmış veya iptal edilmiş iş emrinin aşamaları değiştirilemez.")
        if _workflow_value(wo.status) in {"planned", "draft", "sent", "approval_pending"}:
            raise HTTPException(409, "Aşamaları güncellemeden önce süreci başlatmalısınız.")
        if payload.status not in {"in_progress", "completed"}:
            raise HTTPException(400, "Aşama yalnızca tamamlanabilir veya geri alınabilir.")
        ordered = list((await db.execute(
            select(WorkOrderStage)
            .where(WorkOrderStage.work_order_id == work_order_id)
            .order_by(WorkOrderStage.stage_order)
        )).scalars().all())
        position = next(i for i, item in enumerate(ordered) if item.id == stage.id)
        if payload.status == "completed":
            if any(item.status != "completed" for item in ordered[:position]):
                raise HTTPException(409, "Önce önceki aşamaları tamamlayın.")
        else:
            if stage.status != "completed" or any(item.status == "completed" for item in ordered[position + 1:]):
                raise HTTPException(409, "Yalnızca son tamamlanan aşama geri alınabilir.")
            for later in ordered[position + 1:]:
                if later.status == "in_progress":
                    later.status = "planned"
        if payload.status == "completed" and position + 1 < len(ordered) and ordered[position + 1].status == "planned":
            following = ordered[position + 1]
            following.status = "in_progress"
            following.updated_at = utc_now()
            following.updated_by_name = user.full_name
        if stage.stage_order == 4 and payload.status == "completed":
            completion_photos = await db.execute(
                select(WorkOrderPhoto).where(
                    WorkOrderPhoto.work_order_id == work_order_id,
                    WorkOrderPhoto.photo_type == "completion",
                )
            )
            if not completion_photos.scalars().first():
                raise HTTPException(400, "Tamamlandı aşaması için en az bir nihai fotoğraf yükleyin.")
            if _workflow_value(wo.status) != "completed":
                await _require_service_form(db, wo)
                await _complete_stock(db, wo, user)
        stage.status = payload.status
    if payload.description is not None:
        stage.description = payload.description or None
    stage.updated_at       = utc_now()
    stage.updated_by_name  = user.full_name

    stages_r = await db.execute(
        select(WorkOrderStage)
        .where(WorkOrderStage.work_order_id == work_order_id)
        .order_by(WorkOrderStage.stage_order)
    )
    all_stages = list(stages_r.scalars().all())
    # Yalnız not eklendiyse iş emrinin durumu yeniden hesaplanmaz (tamamlanma zamanı,
    # "iş tamamlandı" bildirimi tekrarlanmaz; başlamış iş "Planlanacak"a düşmez).
    if not status_changed:
        pass
    elif stage.stage_order == 4 and stage.status == "completed":
        completed_at = utc_now()
        for item in all_stages:
            item.status = "completed"
            item.updated_at = completed_at
            item.updated_by_name = user.full_name
        wo.status = WorkOrderStatus.COMPLETED.value
        wo.completed_at = completed_at
    elif all_stages and all(item.status == "cancelled" for item in all_stages):
        wo.status = WorkOrderStatus.CANCELLED.value
        wo.completed_at = None
    elif all_stages and all(item.status == "planned" for item in all_stages):
        wo.status = WorkOrderStatus.DRAFT.value
        wo.completed_at = None
    elif any(item.status in {"in_progress", "completed"} for item in all_stages):
        wo.status = WorkOrderStatus.STARTED.value
        wo.started_at = wo.started_at or utc_now()
        wo.completed_at = None
    wo.updated_at = utc_now()

    await _log_activity(
        db, wo.id, wo.project_id, "stage_updated",
        f"{stage.stage_name} aşaması: {STAGE_STATUS_LABELS.get(stage.status, stage.status)}"
        if status_changed else f"{stage.stage_name} aşamasına not eklendi",
        payload.description,
    )

    # Karşı tarafa haber ver: son aşama tamamlandıysa "iş emri tamamlandı",
    # aksi halde hangi aşamanın ne olduğunu söyleyen bir güncelleme.
    finished = status_changed and stage.stage_order == 4 and stage.status == "completed"
    for recipient_id in _other_parties(wo, user):
        await notify(
            db, user_id=recipient_id, tenant_id=wo.tenant_id, work_order_id=wo.id,
            category="work_order_completed" if finished else "work_order_stage_updated",
            title="İş emri tamamlandı" if finished else "Aşama güncellendi",
            body=(
                f"{user.full_name} — {wo.title}" if finished
                else f"{user.full_name} — {wo.title}: {stage.stage_name} aşamasına not eklendi" if not status_changed
                else f"{user.full_name} — {wo.title}: {stage.stage_name} → {STAGE_STATUS_LABELS.get(stage.status, stage.status)}"
            ),
        )

    await db.commit()
    await db.refresh(stage)

    return WorkOrderStageRead(
        id=stage.id, work_order_id=stage.work_order_id,
        stage_order=stage.stage_order, stage_name=stage.stage_name,
        status=stage.status, description=stage.description,
        updated_at=stage.updated_at, updated_by_name=stage.updated_by_name,
        created_at=stage.created_at,
    )


# ── Admin: fotoğraf yükle ─────────────────────────────────────────────────────

@router.post("/{work_order_id}/photos", status_code=201)
async def upload_admin_photo(
    work_order_id: UUID,
    photo_type: str = Form("completion"),
    file: UploadFile = File(...),
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    if _workflow_value(wo.status) in _CLOSED_STATUSES:
        raise HTTPException(409, "Kapanmış iş emrine dosya eklenemez.")
    if photo_type not in {"before", "after", "completion"}:
        raise HTTPException(400, "Geçersiz fotoğraf kaynağı.")
    # DWG (AutoCAD çizimi) uzantıya göre tanınır: tarayıcılar DWG için tür
    # bilgisini boş, "application/octet-stream" ya da "image/vnd.dwg" gönderir.
    # Saklanan tür her zaman "application/acad" yapılır — "image/…" kalırsa
    # arayüz çizimi fotoğraf sanıp bozuk resim gösterir ve görsel envantere
    # eklenebilir sayar.
    is_dwg = (file.filename or "").lower().endswith(".dwg")
    content_type = DWG_MIME_TYPE if is_dwg else file.content_type
    if is_dwg:
        allowed_file = photo_type == "before"
    else:
        allowed_file = bool(content_type and (
            content_type.startswith("image/")
            or (photo_type == "before" and content_type == "application/pdf")
        ))
    if not allowed_file:
        raise HTTPException(400, "Yalnızca JPG, JPEG, PNG veya başlangıç eki olarak PDF ya da DWG yükleyebilirsiniz.")

    content = await file.read()
    _check_photo_size(content)
    safe_name = sanitize_filename(file.filename or "photo.jpg")
    file_key = f"work-orders/{work_order_id}/photos/{int(time.time())}_{safe_name}"

    uploaded_key = await storage.upload_file(
        file_content=content, file_key=file_key, content_type=content_type
    )
    file_url = await storage.generate_presigned_url(uploaded_key)

    photo = WorkOrderPhoto(
        id=uuid4(), work_order_id=wo.id,
        file_key=uploaded_key, file_url=file_url,
        file_name=file.filename, file_size_bytes=len(content),
        mime_type=content_type, photo_type=photo_type,
        uploaded_by_name=user.full_name, uploaded_at=utc_now(),
    )
    db.add(photo)
    await db.commit()
    return {"id": str(photo.id), "file_url": file_url, "photo_type": photo_type}


# ── İş emri fotoğraflarını listele ───────────────────────────────────────────

@router.get("/{work_order_id}/photos", response_model=List[WorkOrderPhotoRead])
async def list_work_order_photos(
    work_order_id: UUID,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)

    photos_r = await db.execute(
        select(WorkOrderPhoto)
        .where(WorkOrderPhoto.work_order_id == work_order_id)
        .order_by(WorkOrderPhoto.uploaded_at)
    )
    photos = photos_r.scalars().all()
    inventory_refs, _ = await _photo_inventory_refs(wo.project_id, db)

    result = []
    for p in photos:
        try:
            url = await storage.generate_presigned_url(p.file_key)
        except Exception:
            url = p.file_url
        result.append(WorkOrderPhotoRead(
            id=p.id,
            work_order_id=p.work_order_id,
            file_key=p.file_key,
            file_name=p.file_name,
            file_size_bytes=p.file_size_bytes,
            mime_type=p.mime_type,
            photo_type=p.photo_type,
            uploaded_by_name=p.uploaded_by_name,
            uploaded_at=p.uploaded_at,
            is_added_to_inventory=p.file_key in inventory_refs,
            vi_doc_id=inventory_refs.get(p.file_key),
            fresh_url=url,
        ))
    return result


@router.delete("/{work_order_id}/photos/{photo_id}", status_code=204)
async def delete_work_order_photo(
    work_order_id: UUID,
    photo_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)

    photo = await db.get(WorkOrderPhoto, photo_id)
    if not photo or photo.work_order_id != work_order_id:
        raise HTTPException(404, "Saha görseli bulunamadı.")
    # Kapanmış işin fotoğrafları kanıttır (ör. nihai fotoğraf): yalnız yönetici siler.
    if _workflow_value(wo.status) in _CLOSED_STATUSES and not _can_view_all_work_orders(user):
        raise HTTPException(403, "Kapanmış iş emrinin fotoğrafını yalnızca yönetici silebilir.")

    inventory_refs, _ = await _photo_inventory_refs(wo.project_id, db)
    if photo.file_key in inventory_refs:
        raise HTTPException(409, "Mağaza kartına eklenmiş saha görseli silinemez.")

    # R2/OCI objesi FİZİKSEL olarak silinmez — yalnızca ERP kaydı (DB satırı)
    # kaldırılır. Depolamadaki dosya, yedekleme sisteminin görebilmesi ve
    # bucket-retention (Cloudflare R2 Lock) politikasıyla uyum için korunur.
    await db.delete(photo)
    await _log_activity(
        db,
        wo.id,
        wo.project_id,
        "photo_deleted",
        f"Saha görseli silindi: {photo.file_name or 'Dosya'}",
    )
    await db.commit()


# ── Fotoğrafları Görsel Envanter'e aktar ─────────────────────────────────────

@router.post("/{work_order_id}/add-photos-to-inventory")
async def add_photos_to_inventory(
    work_order_id: UUID,
    payload: AddPhotosToInventoryPayload,
    db:   AsyncSession = Depends(get_db),
    user: User         = Depends(get_current_user),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")
    _ensure_work_order_access(wo, user)
    if not _can_view_all_work_orders(user):
        raise HTTPException(403, "Fotoğrafları mağaza kartına ekleme yetkiniz yok.")

    added: list[str] = []
    skipped: list[str] = []
    work_inventory_refs, report_inventory_refs = await _photo_inventory_refs(wo.project_id, db)

    for photo_id in payload.photo_ids:
        photo_r = await db.execute(
            select(WorkOrderPhoto).where(
                WorkOrderPhoto.id == photo_id,
                WorkOrderPhoto.work_order_id == work_order_id,
            )
        )
        photo = photo_r.scalar_one_or_none()
        if not photo:
            continue
        # Görsel Envanter yalnızca resim alır; başlangıç eki olarak yüklenen
        # PDF/DWG oraya aktarılmaz.
        if not (photo.mime_type or "").startswith("image/"):
            skipped.append(str(photo_id))
            continue
        if photo.file_key in work_inventory_refs:
            skipped.append(str(photo_id))
            continue

        vi_meta = {
            "c":        payload.category or "saha_gorseli",
            "t":        payload.title or photo.file_name or "Saha Görseli",
            "source":   "work_order",
            "work_order_photo_id": str(photo.id),
            "wo_id":    str(wo.id),
            "wo_title": wo.title,
            "reporter": photo.uploaded_by_name,
            "wo_date":  photo.uploaded_at.strftime("%Y-%m-%d"),
        }

        doc = Document(
            id=uuid4(),
            project_id=wo.project_id,
            doc_type="visual_inventory",
            original_name=photo.file_name or "saha-fotografi.jpg",
            file_key=photo.file_key,
            bucket_name=storage.bucket_name,
            file_size_bytes=photo.file_size_bytes,
            mime_type=photo.mime_type,
            revision_note=None,
            vi_meta=json.dumps(vi_meta, ensure_ascii=False),
            version=1,
            uploaded_by=user.id,
            created_at=utc_now(),
        )
        db.add(doc)
        await db.flush()

        work_inventory_refs[photo.file_key] = doc.id
        added.append(str(photo_id))

    for photo_id in payload.report_photo_ids:
        photo_r = await db.execute(
            select(WorkOrderReportPhoto).where(
                WorkOrderReportPhoto.id == photo_id,
                WorkOrderReportPhoto.work_order_id == work_order_id,
            )
        )
        photo = photo_r.scalar_one_or_none()
        if not photo:
            continue
        if photo.file_key in report_inventory_refs:
            skipped.append(str(photo_id))
            continue

        doc = Document(
            id=uuid4(),
            project_id=wo.project_id,
            doc_type="visual_inventory",
            original_name=photo.file_name or "rapor-gorseli.jpg",
            file_key=photo.file_key,
            bucket_name=storage.bucket_name,
            file_size_bytes=photo.file_size_bytes,
            mime_type=photo.mime_type,
            revision_note=None,
            vi_meta=json.dumps({
                "c": payload.category or "saha_gorseli",
                "t": payload.title or photo.file_name or "Rapor Görseli",
                "source": "work_order_report",
                "report_photo_id": str(photo.id),
                "wo_id": str(wo.id),
                "wo_title": wo.title,
                "reporter": photo.uploaded_by_name,
                "wo_date": photo.uploaded_at.strftime("%Y-%m-%d"),
            }, ensure_ascii=False),
            version=1,
            uploaded_by=user.id,
            created_at=utc_now(),
        )
        db.add(doc)
        await db.flush()
        report_inventory_refs[photo.file_key] = doc.id
        added.append(str(photo_id))

    if added:
        await _log_activity(
            db, wo.id, wo.project_id,
            "photos_added_to_inventory",
            f"İş emrinden {len(added)} saha görseli Görsel Envanter'e eklendi",
            f"İş emri: {wo.title}",
        )

    await db.commit()
    return {"added": added, "skipped": skipped, "total_added": len(added)}


# ═══════════════════════════════════════════════════════════════════════════════
#  PUBLIC ROUTES (token korumalı, login gerektirmez)
# ═══════════════════════════════════════════════════════════════════════════════

public_router = APIRouter()


async def _resolve_token(token: str, db: AsyncSession) -> tuple[WorkOrderPublicLink, WorkOrder, Project]:
    link_r = await db.execute(
        select(WorkOrderPublicLink).where(
            WorkOrderPublicLink.token == token,
            WorkOrderPublicLink.is_active == True,
        )
    )
    link = link_r.scalar_one_or_none()
    if not link:
        raise HTTPException(404, "Geçersiz veya süresi dolmuş iş emri linki.")

    wo = await db.get(WorkOrder, link.work_order_id)
    if not wo:
        raise HTTPException(404, "İş emri bulunamadı.")

    proj = await db.get(Project, wo.project_id)
    return link, wo, proj


@public_router.get("/work-orders/{token}", response_model=PublicWorkOrderRead)
async def public_get_work_order(token: str, db: AsyncSession = Depends(get_db)):
    link, wo, proj = await _resolve_token(token, db)
    work_type = _workflow_value(wo.work_type)

    photos_r = await db.execute(select(WorkOrderPhoto).where(WorkOrderPhoto.work_order_id == wo.id))
    photos = [
        {"id": str(p.id), "file_url": p.file_url, "photo_type": p.photo_type, "file_name": p.file_name}
        for p in photos_r.scalars().all()
    ]
    forms_r = await db.execute(select(WorkOrderServiceForm).where(WorkOrderServiceForm.work_order_id == wo.id))
    has_form = forms_r.scalars().first() is not None

    return PublicWorkOrderRead(
        id=wo.id,
        project_id=wo.project_id,
        project_name=proj.name if proj else "—",
        project_no=proj.project_no if proj else None,
        project_address=_parse_project_address(proj),
        project_phone=_parse_project_phone(proj),
        work_type=work_type,
        work_type_label=WORK_TYPE_LABELS.get(work_type, work_type),
        title=wo.title,
        description=wo.description,
        priority=_workflow_value(wo.priority),
        status=_workflow_value(wo.status),
        location_url=wo.location_url,
        due_date=wo.due_date,
        photos=photos,
        has_service_form=has_form,
    )


@public_router.post("/work-orders/{token}/submit")
async def public_submit_work_order(
    token: str,
    payload: PublicSubmit,
    db: AsyncSession = Depends(get_db),
):
    link, wo, proj = await _resolve_token(token, db)

    new_status = payload.status
    # Saha bağlantısı iptal / onay veremez (yönetici işi); kapanmış iş bağlantıdan yeniden açılamaz.
    if new_status not in _PUBLIC_STATUSES:
        raise HTTPException(400, "Bu bağlantıdan bu durum verilemez.")
    _ensure_status_change_allowed(wo, new_status)

    # Zorunluluk kontrolleri (uygulamadaki tamamlama kurallarıyla aynı: nihai fotoğraf + servis formu)
    if new_status == "completed" and _workflow_value(wo.status) != "completed":
        photo = (await db.execute(select(WorkOrderPhoto.id).where(
            WorkOrderPhoto.work_order_id == wo.id, WorkOrderPhoto.photo_type == "completion").limit(1))).first()
        if photo is None:
            raise HTTPException(400, "İşi tamamlandı olarak kapatmak için en az bir nihai fotoğraf yüklemelisiniz.")
        await _require_service_form(db, wo)

    if new_status == "completed" and _workflow_value(wo.status) != "completed" and wo.assigned_to_user_id:
        field_user = await db.get(User, wo.assigned_to_user_id)
        if field_user:
            await _complete_stock(db, wo, field_user)

    wo.status = new_status
    if payload.completion_notes:
        wo.completion_notes = payload.completion_notes
    if new_status == "started" and not wo.started_at:
        wo.started_at = utc_now()
    if new_status in ("completed", "failed"):
        wo.completed_at = utc_now()

    status_labels = {
        "started":          "İşe başlandı",
        "completed":        "İş tamamlandı",
        "failed":           "İş tamamlanamadı olarak bildirildi",
        "cancelled":        "İş iptal edildi",
        "material_waiting": "Malzeme bekleniyor",
        "revisit":          "Tekrar gidilecek olarak işaretlendi",
    }
    activity_title = status_labels.get(new_status, f"Durum güncellendi: {new_status}")

    await _log_activity(db, wo.id, wo.project_id, new_status, activity_title, payload.completion_notes)

    # "İş Tamamlandı" ise Onay Süreçleri'ne kayıt düş (is_tamamlandi onayı)
    if new_status == "completed":
        existing_approval = await db.execute(
            select(StoreApprovalRequest).where(
                StoreApprovalRequest.approval_type == "is_tamamlandi",
                StoreApprovalRequest.description == str(wo.id),  # work_order_id referansı
            )
        )
        if not existing_approval.scalar_one_or_none():
            db.add(StoreApprovalRequest(
                id=uuid4(),
                tenant_id=wo.tenant_id,
                project_id=wo.project_id,
                approval_type="is_tamamlandi",
                title=f"İş Tamamlandı: {wo.title}",
                description=str(wo.id),   # work_order_id sakla, duplicate kontrolü için
                amount=None,
                status="bekliyor",
                requested_by_name=wo.assigned_to_name or "Saha",
                requested_at=utc_now(),
                created_at=utc_now(),
                updated_at=utc_now(),
            ))

    await db.commit()

    return {"success": True, "status": new_status}


@public_router.post("/work-orders/{token}/photos", status_code=201)
async def public_upload_photo(
    token: str,
    photo_type: str = Form("completion"),
    uploaded_by_name: str = Form(""),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    link, wo, proj = await _resolve_token(token, db)
    # Oturumsuz uç: uygulamadaki kurallar aynen geçerli (kapalı iş, tür, boyut).
    if _workflow_value(wo.status) in _CLOSED_STATUSES:
        raise HTTPException(409, "Kapanmış iş emrine dosya eklenemez.")
    if photo_type not in {"before", "after", "completion"}:
        raise HTTPException(400, "Geçersiz fotoğraf kaynağı.")
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(400, "Yalnızca JPG, JPEG veya PNG fotoğraf yükleyebilirsiniz.")
    content = await file.read()
    _check_photo_size(content)
    safe_name = sanitize_filename(file.filename or "photo.jpg")
    file_key = f"work-orders/{wo.id}/photos/{int(time.time())}_{safe_name}"

    uploaded_key = await storage.upload_file(
        file_content=content, file_key=file_key, content_type=file.content_type
    )
    file_url = await storage.generate_presigned_url(uploaded_key)

    photo = WorkOrderPhoto(
        id=uuid4(), work_order_id=wo.id,
        file_key=uploaded_key, file_url=file_url,
        file_name=file.filename, file_size_bytes=len(content),
        mime_type=file.content_type, photo_type=photo_type,
        uploaded_by_name=uploaded_by_name or None, uploaded_at=utc_now(),
    )
    db.add(photo)

    await _log_activity(db, wo.id, wo.project_id, "photo_uploaded", "Fotoğraf yüklendi")
    await db.commit()

    return {"id": str(photo.id), "file_url": file_url}


@public_router.post("/work-orders/{token}/service-form", status_code=201)
async def public_upload_service_form(
    token: str,
    uploaded_by_name: str = Form(""),
    year:  int = Form(...),
    month: int = Form(...),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    link, wo, proj = await _resolve_token(token, db)
    if _workflow_value(wo.status) in _CLOSED_STATUSES:
        raise HTTPException(409, "Kapanmış iş emrine servis formu eklenemez.")
    content_type = file.content_type or ""
    if not (content_type.startswith("image/") or content_type == "application/pdf"):
        raise HTTPException(400, "Servis formu JPG, PNG veya PDF olmalıdır.")
    content = await file.read()
    if not content:
        raise HTTPException(400, "Boş dosya yüklenemez.")
    if len(content) > SERVICE_FORM_MAX_BYTES:
        raise HTTPException(413, "Servis formu en fazla 15 MB olabilir.")
    safe_name = sanitize_filename(file.filename or "servis-formu.pdf")
    file_key = f"work-orders/{wo.id}/service-forms/{int(time.time())}_{safe_name}"

    uploaded_key = await storage.upload_file(
        file_content=content, file_key=file_key, content_type=file.content_type
    )
    file_url = await storage.generate_presigned_url(uploaded_key)

    form = WorkOrderServiceForm(
        id=uuid4(), work_order_id=wo.id, project_id=wo.project_id,
        year=year, month=month,
        file_key=uploaded_key, file_url=file_url,
        file_name=file.filename, file_size_bytes=len(content),
        uploaded_by_name=uploaded_by_name or None, uploaded_at=utc_now(),
    )
    db.add(form)

    # Bakım & Onarım > Servis Formları ekranına da düş
    # (StoreServiceForm tablosuna da yaz, böylece bakim/servis-formlari sayfası görebilir)
    existing_store_form = await db.execute(
        select(StoreServiceForm).where(
            StoreServiceForm.project_id == wo.project_id,
            StoreServiceForm.year == year,
            StoreServiceForm.month == month,
        )
    )
    if not existing_store_form.scalar_one_or_none():
        db.add(StoreServiceForm(
            id=uuid4(),
            tenant_id=wo.tenant_id,
            project_id=wo.project_id,
            year=year, month=month,
            file_url=file_url,
            file_name=file.filename,
            file_size_bytes=len(content),
            uploaded_by_name=uploaded_by_name or "Saha (İş Emri)",
            description=f"İş emri #{wo.id} üzerinden yüklendi",
            status="uploaded",
            created_at=utc_now(),
            updated_at=utc_now(),
        ))

    await _log_activity(db, wo.id, wo.project_id, "service_form_uploaded", "Servis formu yüklendi")
    await db.commit()

    return {"id": str(form.id), "file_url": file_url}
