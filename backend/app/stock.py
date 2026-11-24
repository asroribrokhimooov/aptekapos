"""Ombor mantig'i: partiyalar, FEFO bo'yicha ayirish, qoldiq va muddat."""

from dataclasses import dataclass
from datetime import date

from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from app.db import today
from app.models import Batch, StockMove


@dataclass
class Taken:
    batch: Batch
    qty: int
    cost: int


def value_of(qty: int, unit_cost: float) -> int:
    """Partiya qoldig'ining tannarxdagi qiymati (butun so'm)."""
    return round(qty * unit_cost)


def change_cost(batch: Batch, before: int, after: int) -> int:
    """Qoldiq `before` dan `after` ga o'zgarganda qiymat o'zgarishi (musbat son).

    "Teleskopik" hisob: har bir harakat qiymati = qiymat(oldin) − qiymat(keyin). Shuning uchun
    partiya bo'yicha barcha harakatlar yig'indisi doim qiymat(qoldiq) ga teng bo'ladi va
    buxgalteriyadagi 2900 hisobi ombor qiymatidan bir so'm ham farq qilmaydi.
    """
    return abs(value_of(before, batch.unit_cost) - value_of(after, batch.unit_cost))


def sellable(on: date | None = None):
    d = on or today()
    return and_(Batch.qty_left > 0, or_(Batch.expiry.is_(None), Batch.expiry >= d))


async def allocate(session: AsyncSession, product_id: int, qty: int, *, name: str = "") -> list[Taken]:
    """Muddati eng yaqin partiyadan boshlab ayiradi (FEFO). Muddati o'tganlar sotilmaydi."""
    batches = (
        await session.scalars(
            select(Batch)
            .where(Batch.product_id == product_id, sellable())
            .order_by(Batch.expiry.is_(None), Batch.expiry, Batch.received_at, Batch.id)
            .options(lazyload(Batch.product))  # tovar kartochkasi bu yerda kerak emas
            .with_for_update()
        )
    ).all()
    available = sum(b.qty_left for b in batches)
    if available < qty:
        raise HTTPException(409, f"«{name or product_id}» yetarli emas: omborda {available}, kerak {qty}")
    out: list[Taken] = []
    left = qty
    for b in batches:
        if left <= 0:
            break
        take = min(b.qty_left, left)
        before = b.qty_left
        b.qty_left -= take
        left -= take
        out.append(Taken(b, take, change_cost(b, before, b.qty_left)))
    return out


def move(
    session: AsyncSession,
    batch: Batch,
    qty: int,
    cost: int,
    kind: str,
    ref_type: str,
    ref_id: int | None,
    user_id: int | None,
) -> None:
    session.add(
        StockMove(
            product_id=batch.product_id,
            batch_id=batch.id,
            kind=kind,
            qty=qty,
            cost=cost,
            ref_type=ref_type,
            ref_id=ref_id,
            user_id=user_id,
        )
    )


async def quantities(session: AsyncSession, product_ids: list[int] | None = None) -> dict[int, dict]:
    """{product_id: {total, sellable, expired, value, nearestExpiry}}"""
    d = today()
    stmt = select(Batch.product_id, Batch.qty_left, Batch.unit_cost, Batch.expiry).where(Batch.qty_left > 0)
    if product_ids is not None:
        if not product_ids:
            return {}
        if len(product_ids) <= 1000:  # juda uzun ro'yxat — SQLite cheklovi; bunda hammasini olish ham tezroq
            stmt = stmt.where(Batch.product_id.in_(product_ids))
    out: dict[int, dict] = {}
    for pid, left, cost, exp in (await session.execute(stmt)).all():
        row = out.setdefault(pid, {"total": 0, "sellable": 0, "expired": 0, "value": 0, "nearestExpiry": None})
        row["total"] += left
        row["value"] += value_of(left, cost)
        if exp is not None and exp < d:
            row["expired"] += left
        else:
            row["sellable"] += left
            if exp is not None and (row["nearestExpiry"] is None or exp < row["nearestExpiry"]):
                row["nearestExpiry"] = exp
    return out


def levels(on: date | None = None):
    """Tovar bo'yicha qoldiq (SQL): product_id, sellable — sotiladigan, expired — muddati o'tgan."""
    d = on or today()
    return (
        select(
            Batch.product_id.label("product_id"),
            func.sum(case((or_(Batch.expiry.is_(None), Batch.expiry >= d), Batch.qty_left), else_=0)).label("sellable"),
            func.sum(case((Batch.expiry < d, Batch.qty_left), else_=0)).label("expired"),
        )
        .where(Batch.qty_left > 0)
        .group_by(Batch.product_id)
        .subquery()
    )
