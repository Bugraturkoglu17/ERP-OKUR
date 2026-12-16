"""Zimmet: çalışana teslim edilen demirbaşlar ve zimmet belgesi verisi.

Kurallar (kullanıcı kararı, 16.12.2026):
  - Zimmet depo stoğundan düşmez; demirbaşlar ayrı bir listede (D-0001…) tutulur.
  - Kişi programdaki kullanıcı ya da hesabı olmayan personeldir ("user" / "worker").
  - İade edilen kalem silinmez; iade tarihiyle listede ve yazdırılan belgede kalır.
  - Yalnız yönetici/admin görür ve düzenler.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field as SchemaField, field_validator
from sqlalchemy import case, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.routes.personnel_payments import Kind, _key, _name, _tenant_worker
from app.api.v1.routes.retail_stock import _require_manager, _tenant_id
from app.core.database import get_db
from app.core.dependencies import get_current_user, is_platform_admin
from app.core.text import normalize_phone, upper_tr
from app.db.models import (
    AssetAssignment, AssetDocument, AssetHolderProfile, AssetItem, PersonnelWorker, User, utc_now,
)

router = APIRouter()


def _clean(value: str | None) -> str | None:
    return " ".join((value or "").split()) or None


class ItemIn(BaseModel):
    name: str = SchemaField(min_length=2, max_length=200)
    unit: str = SchemaField(default="Adet", min_length=1, max_length=20)


class ItemPatch(BaseModel):
    code: str | None = SchemaField(default=None, min_length=1, max_length=20)
    name: str | None = SchemaField(default=None, min_length=2, max_length=200)
    unit: str | None = SchemaField(default=None, min_length=1, max_length=20)
    is_active: bool | None = None


class ProfileIn(BaseModel):
    position: str | None = SchemaField(default=None, max_length=100)
    department: str | None = SchemaField(default=None, max_length=100)
    phone: str | None = SchemaField(default=None, max_length=30)
    hire_date: date | None = None
    depot_name: str | None = SchemaField(default=None, max_length=100)


class AssignmentIn(BaseModel):
    item_id: UUID
    serial_no: str | None = SchemaField(default=None, max_length=100)
    quantity: int = SchemaField(default=1, ge=1, le=100000)
    assigned_on: date
    note: str | None = SchemaField(default=None, max_length=300)

    @field_validator("serial_no", "note")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return _clean(value)


class AssignmentPatch(BaseModel):
    serial_no: str | None = SchemaField(default=None, max_length=100)
    quantity: int | None = SchemaField(default=None, ge=1, le=100000)
    assigned_on: date | None = None
    note: str | None = SchemaField(default=None, max_length=300)
    returned_on: date | None = None
    return_note: str | None = SchemaField(default=None, max_length=300)


# ── Yardımcılar ─────────────────────────────────────────────────────────────

def _person_filter(model, kind: str, person_id: UUID):
    return (model.worker_id if kind == "worker" else model.user_id) == person_id


def _person_ids(kind: str, person_id: UUID) -> dict:
    return {"user_id": None, "worker_id": person_id} if kind == "worker" else {"user_id": person_id, "worker_id": None}


async def _person(db: AsyncSession, tenant_id: UUID, kind: str, person_id: UUID) -> dict:
    """Kişinin adı ve varsayılan telefonu; firmada değilse 404."""
    if kind == "worker":
        w = await _tenant_worker(db, tenant_id, person_id)
        return {"key": _key(kind, w.id), "kind": kind, "id": w.id, "name": w.full_name, "phone": w.phone, "is_active": w.is_active}
    u = await db.get(User, person_id)
    if u is None or u.tenant_id != tenant_id or is_platform_admin(u):
        raise HTTPException(status_code=404, detail="Personel bulunamadı.")
    return {"key": _key(kind, u.id), "kind": kind, "id": u.id, "name": _name(u), "phone": u.phone, "is_active": u.is_active}


async def _tenant_item(db: AsyncSession, tenant_id: UUID, item_id: UUID) -> AssetItem:
    item = await db.get(AssetItem, item_id)
    if item is None or item.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Demirbaş bulunamadı.")
    return item


async def _tenant_assignment(db: AsyncSession, tenant_id: UUID, assignment_id: UUID) -> AssetAssignment:
    row = await db.get(AssetAssignment, assignment_id)
    if row is None or row.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="Zimmet kaydı bulunamadı.")
    return row


async def _next_code(db: AsyncSession, tenant_id: UUID) -> str:
    codes = (await db.execute(select(AssetItem.code).where(AssetItem.tenant_id == tenant_id))).scalars().all()
    numbers = [int(m.group(1)) for c in codes if (m := re.fullmatch(r"D-(\d+)", c or ""))]
    return f"D-{(max(numbers) if numbers else 0) + 1:04d}"


async def _ensure_unique_code(db: AsyncSession, tenant_id: UUID, code: str, exclude: UUID | None = None) -> None:
    q = select(AssetItem.id).where(AssetItem.tenant_id == tenant_id, func.upper(AssetItem.code) == code.upper())
    if exclude:
        q = q.where(AssetItem.id != exclude)
    if (await db.execute(q.limit(1))).first():
        raise HTTPException(status_code=409, detail=f"{code} numaralı demirbaş zaten var.")


def _item_view(item: AssetItem, in_use: int = 0, used_ever: bool = False) -> dict:
    return {"id": item.id, "code": item.code, "name": item.name, "unit": item.unit, "is_active": item.is_active,
            "in_use": in_use, "deletable": not used_ever}


def _assignment_view(row: AssetAssignment, item: AssetItem | None) -> dict:
    return {
        "id": row.id, "item_id": row.item_id, "item_code": item.code if item else "—",
        "item_name": item.name if item else "Silinmiş demirbaş", "unit": item.unit if item else "Adet",
        "serial_no": row.serial_no, "quantity": row.quantity, "assigned_on": row.assigned_on, "note": row.note,
        "returned_on": row.returned_on, "return_note": row.return_note,
    }


# ── Demirbaş listesi ────────────────────────────────────────────────────────

@router.get("/items")
async def list_items(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict]:
    """Demirbaş listesi (pasifler dahil); zimmette olan adet ve silinebilirlik bilgisiyle."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    items = (await db.execute(
        select(AssetItem).where(AssetItem.tenant_id == tenant_id).order_by(AssetItem.is_active.desc(), AssetItem.code)
    )).scalars().all()
    usage = {r[0]: (r[1], r[2]) for r in (await db.execute(
        select(AssetAssignment.item_id,
               func.coalesce(func.sum(case((AssetAssignment.returned_on.is_(None), AssetAssignment.quantity), else_=0)), 0),
               func.count())
        .where(AssetAssignment.tenant_id == tenant_id).group_by(AssetAssignment.item_id)
    )).all()}
    return [_item_view(i, int(usage.get(i.id, (0, 0))[0]), i.id in usage) for i in items]


@router.post("/items", status_code=201)
async def create_item(body: ItemIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    name = upper_tr(_clean(body.name) or "")
    exists = (await db.execute(select(AssetItem.code).where(
        AssetItem.tenant_id == tenant_id, AssetItem.name == name).limit(1))).scalar()
    if exists:
        raise HTTPException(status_code=409, detail=f"Bu isimde demirbaş zaten var ({exists}).")
    item = AssetItem(id=uuid4(), tenant_id=tenant_id, code=await _next_code(db, tenant_id), name=name,
                     unit=_clean(body.unit) or "Adet", is_active=True, created_by=user.id, created_at=utc_now())
    db.add(item)
    await db.commit()
    return _item_view(item)


@router.patch("/items/{item_id}")
async def update_item(item_id: UUID, body: ItemPatch, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_current_user)) -> dict:
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    item = await _tenant_item(db, tenant_id, item_id)
    if body.code is not None:
        code = (_clean(body.code) or "").upper()
        await _ensure_unique_code(db, tenant_id, code, exclude=item.id)
        item.code = code
    if body.name is not None:
        item.name = upper_tr(_clean(body.name) or item.name)
    if body.unit is not None:
        item.unit = _clean(body.unit) or item.unit
    if body.is_active is not None:
        item.is_active = body.is_active
    await db.commit()
    return _item_view(item)


@router.delete("/items/{item_id}")
async def delete_item(item_id: UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    """Hiç zimmetlenmemiş (yanlış eklenmiş) demirbaşı siler; diğerleri pasife alınır."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    item = await _tenant_item(db, tenant_id, item_id)
    if (await db.execute(select(AssetAssignment.id).where(AssetAssignment.item_id == item.id).limit(1))).first():
        raise HTTPException(status_code=409, detail="Bu demirbaş zimmetlendiği için silinemez; pasife alabilirsiniz.")
    await db.delete(item)
    await db.commit()
    return {"deleted": True}


# ── Personel ────────────────────────────────────────────────────────────────

@router.get("/people")
async def list_people(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict]:
    """Zimmet verilebilecek kişiler (aktif olanlar ve zimmeti olanlar) ve zimmet özetleri."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    summary = {}
    for uid, wid, active_items, active_qty, returned, last in (await db.execute(
        select(AssetAssignment.user_id, AssetAssignment.worker_id,
               func.count().filter(AssetAssignment.returned_on.is_(None)),
               func.coalesce(func.sum(AssetAssignment.quantity).filter(AssetAssignment.returned_on.is_(None)), 0),
               func.count().filter(AssetAssignment.returned_on.is_not(None)),
               func.max(AssetAssignment.assigned_on))
        .where(AssetAssignment.tenant_id == tenant_id)
        .group_by(AssetAssignment.user_id, AssetAssignment.worker_id)
    )).all():
        summary[("worker", wid) if wid else ("user", uid)] = {
            "active_items": active_items, "active_qty": int(active_qty), "returned_items": returned, "last_assigned_on": last}
    positions = {("worker", p.worker_id) if p.worker_id else ("user", p.user_id): p.position for p in (await db.execute(
        select(AssetHolderProfile).where(AssetHolderProfile.tenant_id == tenant_id))).scalars().all()}

    users = (await db.execute(select(User).where(User.tenant_id == tenant_id))).scalars().all()
    workers = (await db.execute(select(PersonnelWorker).where(PersonnelWorker.tenant_id == tenant_id))).scalars().all()
    empty = {"active_items": 0, "active_qty": 0, "returned_items": 0, "last_assigned_on": None}
    people = []
    for kind, pid, name, active in [("user", u.id, _name(u), u.is_active) for u in users if not is_platform_admin(u)] + \
                                   [("worker", w.id, w.full_name, w.is_active) for w in workers]:
        stats = summary.get((kind, pid))
        if not active and not stats:
            continue
        people.append({"key": _key(kind, pid), "kind": kind, "id": pid, "name": name, "is_active": active,
                       "position": positions.get((kind, pid)), **(stats or empty)})
    people.sort(key=lambda p: (p["active_items"] == 0, p["name"].casefold()))
    return people


async def _card(db: AsyncSession, tenant_id: UUID, kind: str, person_id: UUID) -> dict:
    person = await _person(db, tenant_id, kind, person_id)
    profile = (await db.execute(select(AssetHolderProfile).where(
        AssetHolderProfile.tenant_id == tenant_id, _person_filter(AssetHolderProfile, kind, person_id)))).scalars().first()
    rows = (await db.execute(
        select(AssetAssignment, AssetItem).join(AssetItem, AssetItem.id == AssetAssignment.item_id)
        .where(AssetAssignment.tenant_id == tenant_id, _person_filter(AssetAssignment, kind, person_id))
        .order_by(AssetAssignment.assigned_on, AssetAssignment.created_at)
    )).all()
    return {
        "person": {k: person[k] for k in ("key", "kind", "id", "name", "is_active")},
        "profile": {
            "position": profile.position if profile else None,
            "department": profile.department if profile else None,
            "phone": (profile.phone if profile and profile.phone else person["phone"]),
            "hire_date": profile.hire_date if profile else None,
            "depot_name": profile.depot_name if profile else None,
        },
        "assignments": [_assignment_view(a, i) for a, i in rows],
    }


@router.get("/people/{kind}/{person_id}")
async def get_person(kind: Kind, person_id: UUID, db: AsyncSession = Depends(get_db),
                     user: User = Depends(get_current_user)) -> dict:
    """Kişinin zimmet kartı: personel bilgileri ve tüm zimmet kayıtları (iade edilenler dahil)."""
    _require_manager(user)
    return await _card(db, await _tenant_id(db, user), kind, person_id)


# ── Zimmet belgesi numarası ─────────────────────────────────────────────────
# OKRZ-AAYY-0001: AAYY belgenin ilk yazdırıldığı ay/yıl (Türkiye saati), sıra firma
# içinde hiç sıfırlanmaz. İçerik değişmeden yeniden yazdırılırsa aynı numara verilir.

def _fingerprint(card: dict) -> str:
    content = {"name": card["person"]["name"], "profile": card["profile"], "rows": card["assignments"]}
    return hashlib.sha256(json.dumps(content, sort_keys=True, default=str).encode()).hexdigest()


def _document_view(doc: AssetDocument | None) -> dict:
    if doc is None:
        return {"number": None, "issued_on": None}
    local = doc.issued_at + timedelta(hours=3)
    return {"number": f"OKRZ-{local:%m%y}-{doc.seq:04d}", "issued_on": local.date()}


async def _matching_document(db: AsyncSession, tenant_id: UUID, kind: str, person_id: UUID,
                             fingerprint: str) -> AssetDocument | None:
    """Kişinin son belgesi bugünkü içerikle aynıysa onu döndürür."""
    last = (await db.execute(
        select(AssetDocument).where(AssetDocument.tenant_id == tenant_id, _person_filter(AssetDocument, kind, person_id))
        .order_by(AssetDocument.seq.desc()).limit(1)
    )).scalars().first()
    return last if last is not None and last.fingerprint == fingerprint else None


@router.get("/people/{kind}/{person_id}/document")
async def get_document_number(kind: Kind, person_id: UUID, db: AsyncSession = Depends(get_db),
                              user: User = Depends(get_current_user)) -> dict:
    """Önizleme için: içerik son yazdırılan belgeyle aynıysa onun numarası, değilse boş."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    card = await _card(db, tenant_id, kind, person_id)
    return _document_view(await _matching_document(db, tenant_id, kind, person_id, _fingerprint(card)))


@router.post("/people/{kind}/{person_id}/document")
async def issue_document_number(kind: Kind, person_id: UUID, db: AsyncSession = Depends(get_db),
                                user: User = Depends(get_current_user)) -> dict:
    """Yazdır'a basınca: içerik değişmediyse mevcut numara, değiştiyse sıradaki yeni numara."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    card = await _card(db, tenant_id, kind, person_id)
    if not card["assignments"]:
        raise HTTPException(status_code=409, detail="Zimmet kaydı olmayan kişiye belge çıkarılamaz.")
    fingerprint = _fingerprint(card)
    # Aynı anda iki yazdırmada aynı sıranın verilmemesi için firma bazında kilit.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"asset_documents:{tenant_id}"})
    existing = await _matching_document(db, tenant_id, kind, person_id, fingerprint)
    if existing is not None:
        return _document_view(existing)
    last_seq = (await db.execute(
        select(func.max(AssetDocument.seq)).where(AssetDocument.tenant_id == tenant_id))).scalar_one()
    doc = AssetDocument(id=uuid4(), tenant_id=tenant_id, seq=(last_seq or 0) + 1, **_person_ids(kind, person_id),
                        fingerprint=fingerprint, issued_at=utc_now(), created_by=user.id)
    db.add(doc)
    await db.commit()
    return _document_view(doc)


@router.put("/people/{kind}/{person_id}/profile")
async def save_profile(kind: Kind, person_id: UUID, body: ProfileIn, db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_current_user)) -> dict:
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    await _person(db, tenant_id, kind, person_id)
    profile = (await db.execute(select(AssetHolderProfile).where(
        AssetHolderProfile.tenant_id == tenant_id, _person_filter(AssetHolderProfile, kind, person_id)))).scalars().first()
    if profile is None:
        profile = AssetHolderProfile(id=uuid4(), tenant_id=tenant_id, **_person_ids(kind, person_id))
        db.add(profile)
    phone = _clean(body.phone)
    profile.position = upper_tr(_clean(body.position)) if _clean(body.position) else None
    profile.department = _clean(body.department)
    profile.phone = normalize_phone(phone) if phone else None
    profile.hire_date = body.hire_date
    profile.depot_name = _clean(body.depot_name)
    profile.updated_by, profile.updated_at = user.id, utc_now()
    await db.commit()
    return await get_person(kind, person_id, db, user)


@router.post("/people/{kind}/{person_id}/assignments", status_code=201)
async def create_assignment(kind: Kind, person_id: UUID, body: AssignmentIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user)) -> dict:
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    await _person(db, tenant_id, kind, person_id)
    item = await _tenant_item(db, tenant_id, body.item_id)
    if not item.is_active:
        raise HTTPException(status_code=409, detail="Pasif demirbaş zimmetlenemez.")
    now = utc_now()
    db.add(AssetAssignment(
        id=uuid4(), tenant_id=tenant_id, **_person_ids(kind, person_id), item_id=item.id, serial_no=body.serial_no,
        quantity=body.quantity, assigned_on=body.assigned_on, note=body.note, created_by=user.id, created_at=now, updated_at=now,
    ))
    await db.commit()
    return await get_person(kind, person_id, db, user)


@router.patch("/assignments/{assignment_id}")
async def update_assignment(assignment_id: UUID, body: AssignmentPatch, db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user)) -> dict:
    """Zimmet kaydını düzeltir; returned_on verilirse iade alınır. İade alınan kalem geri alınamaz."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    row = await _tenant_assignment(db, tenant_id, assignment_id)
    fields = body.model_fields_set
    if "serial_no" in fields:
        row.serial_no = _clean(body.serial_no)
    if "quantity" in fields and body.quantity is not None:
        row.quantity = body.quantity
    if "assigned_on" in fields and body.assigned_on is not None:
        row.assigned_on = body.assigned_on
    if "note" in fields:
        row.note = _clean(body.note)
    if "returned_on" in fields:
        if body.returned_on is None:
            if row.returned_on is not None:
                raise HTTPException(status_code=409, detail="İade alınan kalem yeniden zimmete alınamaz; gerekirse yeni zimmet ekleyin.")
        else:
            row.returned_on = body.returned_on
    if "return_note" in fields and row.returned_on is not None:
        row.return_note = _clean(body.return_note)
    if row.returned_on is not None and row.returned_on < row.assigned_on:
        raise HTTPException(status_code=422, detail="İade tarihi zimmet tarihinden önce olamaz.")
    row.updated_at = utc_now()
    kind, pid = ("worker", row.worker_id) if row.worker_id else ("user", row.user_id)
    await db.commit()
    return await get_person(kind, pid, db, user)


@router.delete("/assignments/{assignment_id}")
async def delete_assignment(assignment_id: UUID, db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user)) -> dict:
    """Yanlış girilmiş zimmet kaydını siler (iade için silme değil, iade alma kullanılır)."""
    _require_manager(user)
    tenant_id = await _tenant_id(db, user)
    row = await _tenant_assignment(db, tenant_id, assignment_id)
    kind, pid = ("worker", row.worker_id) if row.worker_id else ("user", row.user_id)
    await db.delete(row)
    await db.commit()
    return await get_person(kind, pid, db, user)
