"""Bot uchun ixcham, faqat o‘qishga mo‘ljallangan tahlillar."""

from collections import defaultdict
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.db import today
from app.deps import ServiceDep, Session
from app.models import Purchase, Supplier, SupplyOrder
from app.routers import business
from app.routers.procurement import status_of

router = APIRouter(prefix="/service", tags=["service"], dependencies=[ServiceDep])
View = Literal["trend", "need", "risk", "demand", "cash", "orders"]
SIZE = 6


def paged(rows: list, page: int, **totals) -> dict:
    pages = max(1, (len(rows) + SIZE - 1) // SIZE)
    page = min(page, pages)
    return dict(items=rows[(page - 1) * SIZE : page * SIZE], page=page, pages=pages, count=len(rows), **totals)


@router.get("/brief/{view}")
async def brief(
    view: View, session: Session, days: int = Query(30, ge=7, le=90), page: int = Query(1, ge=1, le=1000000)
):
    d = today()
    if view == "trend":
        data = await business.intelligence(session, days)
        return paged([], page, **{k: data[k] for k in ("current", "previous", "missed", "potential", "overdue")})
    if view == "cash":
        data = await business.finance(session)
        rows = []
        opening = data["cash"] + data["bank"]
        budget = 0
        daily = defaultdict(int)
        for p in data["plans"]:
            day = p["day"]
            if p["kind"] == "budget":
                if day == d.replace(day=1):
                    budget += p["amount"]
            elif day < d + timedelta(days=days):
                amount = p["amount"] if p["kind"] in ("debt", "receipt") else -p["amount"]
                if day >= d:
                    daily[day] += amount
                rows.append(dict(day=day, late=day < d, name=p["label"], amount=amount))
        closing, first_short = opening, None
        for i in range(days):
            day = d + timedelta(days=i)
            closing += daily[day]
            if closing < 0 and first_short is None:
                first_short = day
        return paged(
            rows,
            page,
            opening=opening,
            closing=closing,
            firstShort=first_short,
            budget=budget,
            spent=sum(r["amount"] for r in data["expenses"]),
            transit=data["transit"],
        )
    if view == "orders":
        rows = []
        for order, vendor, purchase_status, number in await session.execute(
            select(SupplyOrder, Supplier.name, Purchase.status, Purchase.number)
            .select_from(SupplyOrder)
            .join(Supplier)
            .outerjoin(Purchase, Purchase.id == SupplyOrder.purchase_id)
            .where(SupplyOrder.status.in_(("ordered", "receiving")))
            .order_by(SupplyOrder.due, SupplyOrder.id)
        ):
            state = status_of(order, purchase_status)
            if state in ("ordered", "receiving"):
                rows.append(
                    dict(
                        id=order.id,
                        name=vendor,
                        day=order.due,
                        late=order.due < d,
                        draft=number,
                        amount=sum(r["qty"] * r["cost"] for r in order.lines),
                    )
                )
        return paged(rows, page, late=sum(r["late"] for r in rows), total=sum(r["amount"] for r in rows))
    data = await business.inventory(session, days=days, horizon=14, lead=3)
    if view == "demand":
        rows = data["missed"]
        return paged(rows, page, potential=sum(r["amount"] for r in rows), requests=sum(r["count"] for r in rows))
    if view == "risk":
        rows = [dict(name=r["name"], unit=r["unit"], **b) for r in data["rows"] for b in r["risk"]]
        rows.sort(key=lambda b: (b["expiry"], -b["value"]))
        return paged(
            rows, page, total=sum(r["value"] for r in rows), unassessed=sum(r["unassessed"] for r in data["rows"])
        )
    rows = [
        {k: r[k] for k in ("name", "unit", "have", "incoming", "need", "left", "available")}
        for r in data["rows"]
        if r["need"]
    ]
    rows.sort(key=lambda r: (r["have"] > 0, r["left"] if r["left"] is not None else float("inf"), r["name"]))
    return paged(rows, page)
