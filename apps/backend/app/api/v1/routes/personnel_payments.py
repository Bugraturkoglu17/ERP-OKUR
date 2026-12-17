"""Personel hakediş: tamamlanan iş emrinde personel başına servis ücreti.

Kurallar (kullanıcı kararı, 16.12.2026):
  - Ücret yalnız tamamlanan (completed / approved) iş emrine girilir.
  - Taşerona verilmiş iş emirleri hakediş dışındadır.
  - Bir işe birden fazla personel eklenebilir; 0 ₺ "ücret yok" anlamında geçerlidir.
  - Ay, işin tamamlandığı güne (Türkiye saati) göre belirlenir; bu tarih ücret girildiği
    anda ücrete sabitlenir (work_completed_at). Ücret iş emrinden bağımsızdır: iş emri
    silinse, yeniden açılsa ya da taşerona verilse de ücret kaybolmaz ve hakedişte
    uyarı etiketiyle görünmeye devam eder (17.12.2026 kararı).
  - Yalnız yönetici/admin görür ve girer; saha kullanıcısı göremez. Muhasebe aylık hakedişi
    yalnız görür (17.12.2026 kararı).
  - Kişi ya programdaki kullanıcıdır ya da giriş hesabı olmayan personeldir
    (personnel_workers); ikisi "user:<id>" / "worker:<id>" anahtarıyla ayrılır.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field as SchemaField, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.routes.retail_stock import _require_manager, _tenant_id
from app.api.v1.routes.work_orders import WORK_TYPE_LABELS
from app.core.database import get_db
from app.core.dependencies import get_current_user, is_accounting, is_platform_admin
from app.core.text import normalize_phone, upper_tr
from app.db.models import (
    AssetAssignment, AssetDocument, AssetHolderProfile, PersonnelPayment, PersonnelPaymentChange, PersonnelWorker, Project, User, WorkOrder, utc_now,
)

router = APIRouter()


def _require_viewer(user: User) -> None:
    """Aylık hakedişi yönetici ve muhasebe görür; ücreti yalnız yönetici girer."""
    if not is_accounting(user):
        _require_manager(user)

COMPLETED = ("completed", "approved")
TR_OFFSET = timedelta(hours=3)  # Türkiye UTC+3, yaz saati yok; tarihler UTC saklanır.
Amount = Annotated[Decimal, SchemaField(ge=0, max_digits=12, decimal_places=2)]


Kind = Literal["user", "worker"]


class EntryIn(BaseModel):
    kind: Kind = "user"
    person_id: UUID
    amount: Amount
    note: str | None = SchemaField(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        return (value or "").strip() or None


class EntriesIn(BaseModel):
    entries: list[EntryIn] = SchemaField(default_factory=list, max_length=20)


class WorkerIn(BaseModel):
    full_name: str = SchemaField(min_length=2, max_length=200)
    phone: str | None = SchemaField(default=None, max_length=30)
    note: str | None = SchemaField(default=None, max_length=300)


class WorkerPatch(BaseModel):
    full_name: str | None = SchemaField(default=None, min_length=2, max_length=200)
    phone: str | None = SchemaField(default=None, max_length=30)
    note: str | None = SchemaField(default=None, max_length=300)
    is_active: bool | None = None


def _name(user: User | None) -> str:
    return (user.full_name or user.email) if user else "Silinmiş kullanıcı"


def _key(kind: str, person_id: UUID) -> str:
    return f"{kind}:{person_id}"


def _row_person(row) -> tuple[str, UUID]:
    """Ücret/geçmiş satırının kişisi: (tür, id)."""
    return ("worker", row.worker_id) if row.worker_id else ("user", row.user_id)


class _Names:
    """Kullanıcı ve hesapsız personel adlarını toplu okur."""

    def __init__(self, users: dict[UUID, User], workers: dict[UUID, PersonnelWorker]):
        self.users, self.workers = users, workers

    @classmethod
    async def load(cls, db: AsyncSession, user_ids, worker_ids=()) -> "_Names":
        return cls(await _users(db, user_ids), await _workers(db, worker_ids))

    def user(self, user_id: UUID | None) -> str | None:
        return _name(self.users.get(user_id)) if user_id else None

    def person(self, kind: str, person_id: UUID) -> str:
        if kind == "worker":
            w = self.workers.get(person_id)
            return w.full_name if w else "Silinmiş personel"
        return _name(self.users.get(person_id))


def _clean_name(value: str) -> str:
    name = upper_tr(" ".join(value.split()))
    if len(name) < 2:
        raise HTTPException(status_code=422, detail="Personel adı en az 2 karakter olmalıdır.")
    return name


def _clean_optional(value: str | None, phone: bool = False) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    return normalize_phone(value) if phone else value


def _worker_view(w: PersonnelWorker) -> dict:
    return {"id": w.id, "key": _key("worker", w.id), "name": w.full_name, "phone": w.phone,
            "note": w.note, "is_active": w.is_active, "created_at": w.created_at}


def _month_bounds(month: str) -> tuple[datetime, datetime]:
    try:
        start_local = datetime.strptime(month, "%Y-%m")
    except ValueError:
        raise HTTPException(status_code=422, detail="Ay YYYY-AA biçiminde olmalıdır (örn. 2026-12).")
    end_local = (start_local.replace(day=28) + timedelta(days=4)).replace(day=1)
    return start_local - TR_OFFSET, end_local - TR_OFFSET


def _ineligible_reason(wo: WorkOrder) -> str | None:
    if wo.status not in COMPLETED:
        return "Personel ücreti iş emri tamamlandıktan sonra girilir."
    if wo.subcontractor_id:
        return "Taşerona verilen işler personel hakedişine dahil edilmez."
    return None


async def _work_order(db: AsyncSession, tenant_id: UUID, work_order_id: UUID) -> WorkOrder:
    wo = await db.get(WorkOrder, work_order_id)
    if wo is None or wo.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="İş emri bulunamadı.")
    return wo


async def _users(db: AsyncSession, ids) -> dict[UUID, User]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u for u in (await db.execute(select(User).where(User.id.in_(ids)))).scalars().all()}


async def _workers(db: AsyncSession, ids) -> dict[UUID, PersonnelWorker]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {w.id: w for w in (await db.execute(
        select(PersonnelWorker).where(PersonnelWorker.id.in_(ids)))).scalars().all()}


async def _tenant_worker(db: AsyncSession, tenant_id: UUID, worker_id: UUID) -> PersonnelWorker:
    w = await db.get(PersonnelWorker, worker_id)
    if w is None or w.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Personel bulunamadı.")
    return w


async def _ensure_unique_worker_name(db: AsyncSession, tenant_id: UUID, name: str, exclude: UUID | None = None) -> None:
    q = select(PersonnelWorker).where(PersonnelWorker.tenant_id == tenant_id, PersonnelWorker.full_name == name)
    if exclude:
        q = q.where(PersonnelWorker.id != exclude)
    other = (await db.execute(q.limit(1))).scalars().first()
    if other is not None:
        detail = "Bu isimde bir personel zaten var." if other.is_active else \
            "Bu isimde pasif bir personel var; Personel listesinden aktifleştirebilirsiniz."
        raise HTTPException(status_code=409, detail=detail)


async def _work_order_view(db: AsyncSession, wo: WorkOrder) -> dict:
    rows = (await db.execute(
        select(PersonnelPayment).where(PersonnelPayment.work_order_id == wo.id).order_by(PersonnelPayment.created_at)
    )).scalars().all()
    changes = (await db.execute(
        select(PersonnelPaymentChange).where(PersonnelPaymentChange.work_order_id == wo.id)
        .order_by(PersonnelPaymentChange.changed_at.desc()).limit(30)
    )).scalars().all()
    names = await _Names.load(
        db,
        [r.user_id for r in rows] + [r.updated_by for r in rows] + [c.user_id for c in changes]
        + [c.changed_by for c in changes] + [wo.assigned_to_user_id],
        [r.worker_id for r in rows] + [c.worker_id for c in changes],
    )

    def entry(r: PersonnelPayment) -> dict:
        kind, pid = _row_person(r)
        return {"key": _key(kind, pid), "kind": kind, "person_id": pid, "name": names.person(kind, pid),
                "amount": r.amount, "note": r.note, "updated_at": r.updated_at,
                "updated_by_name": names.user(r.updated_by)}

    return {
        "eligible": _ineligible_reason(wo) is None,
        "reason": _ineligible_reason(wo),
        "warning": _warning(wo) if rows else None,
        "assigned_user": {"key": _key("user", wo.assigned_to_user_id), "kind": "user",
                          "id": wo.assigned_to_user_id, "name": names.user(wo.assigned_to_user_id)}
        if wo.assigned_to_user_id else None,
        "entries": [entry(r) for r in rows],
        "total": sum((r.amount for r in rows), Decimal("0")),
        "history": [{
            "name": names.person(*_row_person(c)), "old_amount": c.old_amount, "new_amount": c.new_amount,
            "changed_by_name": names.user(c.changed_by), "changed_at": c.changed_at,
        } for c in changes],
    }


@router.get("/staff")
async def list_staff(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict]:
    """Ücret girilebilecek kişiler: aktif kullanıcılar ve aktif hesapsız personel."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    users = (await db.execute(
        select(User).where(User.tenant_id == tenant_id, User.is_active == True).order_by(User.full_name)
    )).scalars().all()
    workers = (await db.execute(
        select(PersonnelWorker).where(PersonnelWorker.tenant_id == tenant_id, PersonnelWorker.is_active == True)
        .order_by(PersonnelWorker.full_name)
    )).scalars().all()
    return [{"key": _key("user", u.id), "kind": "user", "id": u.id, "name": _name(u)}
            for u in users if not is_platform_admin(u) and not is_accounting(u)] + \
           [{"key": _key("worker", w.id), "kind": "worker", "id": w.id, "name": w.full_name} for w in workers]


@router.get("/workers")
async def list_workers(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict]:
    """Hesapsız personel listesi (pasifler dahil), toplam ücret girilen iş sayısıyla."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    workers = (await db.execute(
        select(PersonnelWorker).where(PersonnelWorker.tenant_id == tenant_id)
        .order_by(PersonnelWorker.is_active.desc(), PersonnelWorker.full_name)
    )).scalars().all()
    counts = dict((await db.execute(
        select(PersonnelPayment.worker_id, func.count()).where(
            PersonnelPayment.tenant_id == tenant_id, PersonnelPayment.worker_id.is_not(None))
        .group_by(PersonnelPayment.worker_id)
    )).all())
    with_history = set((await db.execute(
        select(PersonnelPaymentChange.worker_id).where(
            PersonnelPaymentChange.tenant_id == tenant_id, PersonnelPaymentChange.worker_id.is_not(None)).distinct()
    )).scalars().all()) | set((await db.execute(
        select(AssetAssignment.worker_id).where(
            AssetAssignment.tenant_id == tenant_id, AssetAssignment.worker_id.is_not(None)).distinct()
    )).scalars().all())
    return [{**_worker_view(w), "job_count": counts.get(w.id, 0),
             "deletable": w.id not in counts and w.id not in with_history} for w in workers]


@router.post("/workers", status_code=201)
async def create_worker(body: WorkerIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Programa giriş hesabı olmayan personel ekler."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    name = _clean_name(body.full_name)
    await _ensure_unique_worker_name(db, tenant_id, name)
    now = utc_now()
    w = PersonnelWorker(id=uuid4(), tenant_id=tenant_id, full_name=name, phone=_clean_optional(body.phone, phone=True),
                        note=_clean_optional(body.note), is_active=True, created_by=user.id, created_at=now, updated_at=now)
    db.add(w)
    await db.commit()
    return _worker_view(w)


@router.patch("/workers/{worker_id}")
async def update_worker(
    worker_id: UUID, body: WorkerPatch, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Ad/telefon/not düzeltir veya pasife alır; geçmiş ücretler korunur."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    w = await _tenant_worker(db, tenant_id, worker_id)
    fields = body.model_fields_set
    if "full_name" in fields and body.full_name is not None:
        name = _clean_name(body.full_name)
        await _ensure_unique_worker_name(db, tenant_id, name, exclude=w.id)
        w.full_name = name
    if "phone" in fields:
        w.phone = _clean_optional(body.phone, phone=True)
    if "note" in fields:
        w.note = _clean_optional(body.note)
    if body.is_active is not None:
        w.is_active = body.is_active
    w.updated_at = utc_now()
    await db.commit()
    return _worker_view(w)


@router.delete("/workers/{worker_id}")
async def delete_worker(
    worker_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Hiç ücret kaydı ve geçmişi olmayan (yanlış eklenmiş) personeli siler; diğerleri yalnız pasife alınır."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    w = await _tenant_worker(db, tenant_id, worker_id)
    used = (await db.execute(select(PersonnelPayment.id).where(PersonnelPayment.worker_id == w.id).limit(1))).first() \
        or (await db.execute(select(PersonnelPaymentChange.id).where(PersonnelPaymentChange.worker_id == w.id).limit(1))).first()
    if used:
        raise HTTPException(status_code=409, detail="Bu kişinin ücret kaydı veya geçmişi var; silinemez, pasife alabilirsiniz.")
    if (await db.execute(select(AssetAssignment.id).where(AssetAssignment.worker_id == w.id).limit(1))).first() \
            or (await db.execute(select(AssetDocument.id).where(AssetDocument.worker_id == w.id).limit(1))).first():
        raise HTTPException(status_code=409, detail="Bu kişinin zimmet kaydı var; silinemez, pasife alabilirsiniz.")
    await db.execute(delete(AssetHolderProfile).where(AssetHolderProfile.worker_id == w.id))
    await db.delete(w)
    await db.commit()
    return {"deleted": True}


@router.get("/work-orders/{work_order_id}")
async def get_work_order_payments(
    work_order_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    return await _work_order_view(db, await _work_order(db, tenant_id, work_order_id))


@router.put("/work-orders/{work_order_id}")
async def save_work_order_payments(
    work_order_id: UUID, body: EntriesIn,
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """İş emrinin personel ücret listesini kaydeder (listede olmayan kişinin kaydı silinir)."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    wo = await _work_order(db, tenant_id, work_order_id)
    reason = _ineligible_reason(wo)

    wanted = {(e.kind, e.person_id): e for e in body.entries}
    if len(wanted) != len(body.entries):
        raise HTTPException(status_code=422, detail="Aynı personel listede birden fazla kez yer alamaz.")
    users = await _users(db, [pid for kind, pid in wanted if kind == "user"])
    workers = await _workers(db, [pid for kind, pid in wanted if kind == "worker"])
    for kind, pid in wanted:
        if kind == "user":
            person = users.get(pid)
            ok = person is not None and person.tenant_id == tenant_id and not is_platform_admin(person)
        else:
            person = workers.get(pid)
            ok = person is not None and person.tenant_id == tenant_id
        if not ok:
            raise HTTPException(status_code=404, detail="Personel bulunamadı.")

    existing = {_row_person(r): r for r in (await db.execute(
        select(PersonnelPayment).where(PersonnelPayment.work_order_id == wo.id).with_for_update()
    )).scalars().all()}
    # Tamamlanmamış / taşerona verilmiş işte yeni kişi eklenemez; mevcut ücretler
    # ise kaybolmasın diye düzeltilebilir veya bilerek kaldırılabilir.
    if reason and any(person not in existing for person in wanted):
        raise HTTPException(status_code=409, detail=reason)
    now = utc_now()

    def ids(kind: str, pid: UUID) -> dict:
        return {"user_id": pid, "worker_id": None} if kind == "user" else {"user_id": None, "worker_id": pid}

    def log(person: tuple[str, UUID], old: Decimal | None, new: Decimal | None) -> None:
        db.add(PersonnelPaymentChange(
            id=uuid4(), tenant_id=tenant_id, work_order_id=wo.id, **ids(*person),
            old_amount=old, new_amount=new, changed_by=user.id, changed_at=now,
        ))

    for person, row in existing.items():
        if person not in wanted:
            log(person, row.amount, None)
            await db.execute(delete(PersonnelPayment).where(PersonnelPayment.id == row.id))
    for person, entry in wanted.items():
        row = existing.get(person)
        if row is None:
            db.add(PersonnelPayment(
                id=uuid4(), tenant_id=tenant_id, work_order_id=wo.id, **ids(*person), amount=entry.amount,
                note=entry.note, work_completed_at=wo.completed_at or now, created_by=user.id, created_at=now, updated_by=user.id, updated_at=now,
            ))
            log(person, None, entry.amount)
        elif row.amount != entry.amount or row.note != entry.note:
            if row.amount != entry.amount:
                log(person, row.amount, entry.amount)
            row.amount, row.note, row.updated_by, row.updated_at = entry.amount, entry.note, user.id, now
    await db.commit()
    return await _work_order_view(db, wo)


def _month_filters(tenant_id: UUID, start: datetime, end: datetime) -> list:
    """Ücreti girilmemiş işleri bulmak için: ayın tamamlanan, taşeronsuz iş emirleri."""
    return [
        WorkOrder.tenant_id == tenant_id, WorkOrder.status.in_(COMPLETED),
        WorkOrder.subcontractor_id.is_(None),
        WorkOrder.completed_at >= start, WorkOrder.completed_at < end,
    ]


def _fee_filters(tenant_id: UUID, start: datetime, end: datetime) -> list:
    """Ayın ücretleri: iş emrinin bugünkü durumuna değil, ücrete sabitlenen tarihe bakılır."""
    return [
        PersonnelPayment.tenant_id == tenant_id,
        PersonnelPayment.work_completed_at >= start, PersonnelPayment.work_completed_at < end,
    ]


def _warning(wo: WorkOrder | None) -> str | None:
    """Ücret sayılmaya devam eder; yönetici kontrol etsin diye iş emrindeki değişikliği söyler."""
    if wo is None:
        return "İş emri silindi"
    if wo.subcontractor_id:
        return "Taşerona verildi"
    if wo.status == "cancelled":
        return "İş emri iptal edildi"
    if wo.status not in COMPLETED:
        return "İş emri yeniden açıldı"
    return None


def _warning_sql():
    """_warning'in SQL karşılığı: uyarılı ücretleri saymak için (outer join'li WorkOrder üzerinde)."""
    return (WorkOrder.id.is_(None)) | (WorkOrder.subcontractor_id.is_not(None)) | (WorkOrder.status.not_in(COMPLETED))


@router.get("/monthly")
async def monthly_summary(
    month: str = Query(..., description="YYYY-AA"),
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Ayın personel toplamları ve ücreti girilmemiş tamamlanan işler."""
    _require_viewer(user)
    tenant_id = await _tenant_id(db, user)
    start, end = _month_bounds(month)
    fees = _fee_filters(tenant_id, start, end)

    rows = (await db.execute(
        select(PersonnelPayment.user_id, PersonnelPayment.worker_id, func.count(), func.sum(PersonnelPayment.amount),
               func.count().filter(_warning_sql()))
        .outerjoin(WorkOrder, WorkOrder.id == PersonnelPayment.work_order_id)
        .where(*fees).group_by(PersonnelPayment.user_id, PersonnelPayment.worker_id)
    )).all()
    names = await _Names.load(db, [r[0] for r in rows], [r[1] for r in rows])
    people = []
    for user_id, worker_id, count, total, warnings in rows:
        kind, pid = ("worker", worker_id) if worker_id else ("user", user_id)
        people.append({"key": _key(kind, pid), "kind": kind, "person_id": pid,
                       "name": names.person(kind, pid), "job_count": count, "total": total,
                       "warning_count": warnings})
    people.sort(key=lambda p: p["name"].casefold())

    has_payment = select(PersonnelPayment.id).where(PersonnelPayment.work_order_id == WorkOrder.id).exists()
    missing = (await db.execute(
        select(WorkOrder.id, WorkOrder.title, WorkOrder.completed_at, WorkOrder.assigned_to_name, Project.name)
        .join(Project, Project.id == WorkOrder.project_id)
        .where(*_month_filters(tenant_id, start, end), ~has_payment).order_by(WorkOrder.completed_at)
    )).all()

    return {
        "month": month,
        "total": sum((p["total"] for p in people), Decimal("0")),
        "paid_job_count": (await db.execute(
            select(func.count(func.distinct(func.coalesce(PersonnelPayment.work_order_id, PersonnelPayment.id))))
            .where(*fees)
        )).scalar_one(),
        "warning_count": sum(p["warning_count"] for p in people),
        "people": people,
        "missing": [{
            "work_order_id": r[0], "title": r[1], "completed_at": r[2],
            "assigned_to_name": r[3], "store_name": r[4],
        } for r in missing],
    }


@router.get("/monthly/{kind}/{person_id}")
async def monthly_person(
    kind: Kind, person_id: UUID, month: str = Query(..., description="YYYY-AA"),
    db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user),
) -> dict:
    """Bir kişinin (kullanıcı veya hesapsız personel) o ayki iş bazında ücret listesi."""
    _require_viewer(user)
    tenant_id = await _tenant_id(db, user)
    start, end = _month_bounds(month)
    if kind == "worker":
        name = (await _tenant_worker(db, tenant_id, person_id)).full_name
        person_filter = PersonnelPayment.worker_id == person_id
    else:
        person = await db.get(User, person_id)
        if person is None or person.tenant_id != tenant_id:
            raise HTTPException(status_code=404, detail="Personel bulunamadı.")
        name = _name(person)
        person_filter = PersonnelPayment.user_id == person_id
    rows = (await db.execute(
        select(PersonnelPayment, WorkOrder, Project.name)
        .outerjoin(WorkOrder, WorkOrder.id == PersonnelPayment.work_order_id)
        .outerjoin(Project, Project.id == WorkOrder.project_id)
        .where(person_filter, *_fee_filters(tenant_id, start, end))
        .order_by(PersonnelPayment.work_completed_at)
    )).all()
    items = []
    for pay, wo, store in rows:
        key = getattr(wo.work_type, "value", wo.work_type) if wo else pay.wo_work_type
        items.append({
            "id": pay.id, "work_order_id": pay.work_order_id,
            "title": wo.title if wo else (pay.wo_title or "Silinmiş iş emri"),
            "store_name": store if wo else pay.wo_store_name,
            "work_type_label": WORK_TYPE_LABELS.get(key, key) if key else None,
            "completed_at": pay.work_completed_at,
            "amount": pay.amount, "note": pay.note, "warning": _warning(wo),
        })
    return {
        "person": {"key": _key(kind, person_id), "kind": kind, "id": person_id, "name": name}, "month": month,
        "total": sum((i["amount"] for i in items), Decimal("0")), "items": items,
    }
