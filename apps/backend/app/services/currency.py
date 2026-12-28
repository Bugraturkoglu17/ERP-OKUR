"""Malzeme fiyatlarının para birimi ve TL karşılığı (26.12.2026 kararı).

Her malzemenin alış ve birim (satış) fiyatı kendi para biriminde tutulur. Toplamlar ve kâr yalnız TL
gösterilir: yönetici kuru iş emrine ya da projeye elle yazar, otomatik kur çekilmez. Kuru yazılmamış
para birimi varsa toplam None döner; ekranda "Kur girin" görünür (tutar 0 sayılmaz, çevrilmeden eklenmez).
Projeye bağlı iş emrinde projenin kuru kullanılır.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Iterable, Literal, Mapping, Optional
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import InstallationProject, WorkOrder

Currency = Literal["EUR", "USD", "TRY"]
DEFAULT_CURRENCY = "EUR"  # Kayıtlı liste (Migros) euro fiyatlıdır.
FOREIGN = ("EUR", "USD")
Rates = Mapping[str, Optional[Decimal]]
RateIn = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=4)]
CENT = Decimal("0.01")


class RatesPatch(BaseModel):
    """Gönderilen kur değişir; null kuru siler. 1 birim yabancı paranın TL karşılığı."""
    eur_rate: Optional[RateIn] = None
    usd_rate: Optional[RateIn] = None


def rates_of(owner: InstallationProject | WorkOrder) -> dict[str, Optional[Decimal]]:
    return {"TRY": Decimal("1"), "EUR": owner.eur_rate, "USD": owner.usd_rate}


def apply_rates(owner: InstallationProject | WorkOrder, body: RatesPatch) -> None:
    for field in body.model_fields_set & {"eur_rate", "usd_rate"}:
        setattr(owner, field, getattr(body, field))


def to_try(amount: Decimal, currency: str, rates: Rates) -> Optional[Decimal]:
    """Tutarın TL karşılığı (kuruşa yuvarlı); kur yazılmamışsa None. Sıfır tutar kur gerektirmez."""
    if not amount:
        return Decimal("0.00")
    rate = rates.get(currency)
    return (amount * rate).quantize(CENT) if rate else None


def sum_try(amounts: Mapping[str, Decimal], rates: Rates) -> Optional[Decimal]:
    """Para birimi → tutar sözlüğünün TL toplamı; birinin bile kuru eksikse None."""
    parts = [to_try(amount, currency, rates) for currency, amount in amounts.items()]
    return None if any(part is None for part in parts) else sum(parts, Decimal("0.00"))


def foreign(currencies: Iterable[str]) -> list[str]:
    """Kur gerektiren para birimleri, sabit sırayla."""
    used = set(currencies)
    return [code for code in FOREIGN if code in used]


async def work_order_rates(db: AsyncSession, wos: Iterable[WorkOrder]) -> dict[UUID, dict[str, Optional[Decimal]]]:
    """İş emri başına geçerli kur: projeye bağlıysa projenin, değilse iş emrinin kendi kuru."""
    wos = list(wos)
    ids = {wo.installation_project_id for wo in wos if wo.installation_project_id}
    projects = {p.id: p for p in (await db.execute(select(InstallationProject).where(
        InstallationProject.id.in_(ids)))).scalars()} if ids else {}
    return {wo.id: rates_of(projects.get(wo.installation_project_id) or wo) for wo in wos}
