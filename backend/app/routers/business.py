"""Amaldagi operatsiyalar va rejalashtirish orasidagi chegara."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from math import ceil
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, select

from app import store
from app.audit import record
from app.cashflow import INTERNAL
from app.db import today
from app.deps import COSTS, Me, Session, UserDep
from app.models import (
    Batch,
    CashMovement,
    CashPlan,
    Customer,
    ExpenseCategory,
    MissedDemand,
    Product,
    ProductUnit,
    Purchase,
    PurchaseLine,
    Sale,
    SaleReturn,
    StockMove,
    Supplier,
    SupplyOrder,
)
from app.routers.cash import KIND_LABELS, balances
from app.routers.dashboard import day_summary
from app.schemas import MAX_MONEY, Day, Id, In, Money, Price, Qty
from app.stock import levels

router = APIRouter(prefix="/api/business", tags=["business"], dependencies=[UserDep])


@router.get("/notices")
async def notices(session: Session, me: Me):
    """Faqat ruxsat etilgan yozuvlar. Bosh sahifaning kesilgan ro‘yxatidan sanamaymiz."""
    d = today()
    limit = d + timedelta(days=(await store.get(session, "stock"))["expiryWarnDays"])
    items = []

    def push(group, key, title, detail, href, urgent=False):
        items.append(dict(group=group, key=key, title=title, detail=detail, href=href, urgent=urgent))

    for bid, name, qty, unit, exp, no in await session.execute(
        select(Batch.id, Product.name, Batch.qty_left, Product.base_unit, Batch.expiry, Batch.batch_no)
        .join(Product, Batch.product_id == Product.id)
        .where(Batch.qty_left > 0, Batch.expiry <= limit)
        .order_by(Batch.expiry, Batch.id)
    ):
        days = (exp - d).days
        tab = "expired" if days < 0 else "expiring"
        when = "Muddati o‘tgan" if days < 0 else f"Muddatga {days} kun"
        push(
            "stock",
            f"{tab}-{bid}-{qty}-{exp}",
            name,
            f"{when} · {no or bid} · {qty} {unit}",
            f"/stock?tab={tab}&batch={bid}",
            days <= 7,
        )
    lv = levels()
    have = func.coalesce(lv.c.sellable, 0)
    for pid, name, unit, minimum, qty in await session.execute(
        select(Product.id, Product.name, Product.base_unit, Product.min_stock, have)
        .outerjoin(lv, lv.c.product_id == Product.id)
        .where(Product.is_active, Product.min_stock > have)
        .order_by(have, Product.name)
    ):
        push(
            "stock",
            f"low-{pid}-{qty}-{minimum}",
            name,
            f"Qoldiq {qty} {unit} · minimum {minimum}",
            f"/stock?tab=reorder&product={pid}",
            not qty,
        )
    if me.role != "storekeeper":
        cutoff = d - timedelta(days=(await store.get(session, "customers"))["overdueDays"])
        for cid, name, debt, since in await session.execute(
            select(Customer.id, Customer.name, Customer.debt, Customer.debt_since)
            .where(Customer.debt > 0, Customer.debt_since <= cutoff)
            .order_by(Customer.debt.desc())
        ):
            push(
                "credit",
                f"debt-{cid}-{debt}-{since}",
                name,
                f"Nasiya · {(d - since).days} kun · {debt:,} so‘m".replace(",", " "),
                f"/customers?overdue=1&customer={cid}",
            )
        for model, tab, label in [(Sale, "sales", "Chek"), (SaleReturn, "returns", "Qaytarish")]:
            stmt = select(model.id, model.number, model.fiscal_status).where(
                model.fiscal_status.in_(("pending", "error"))
            )
            if model is Sale:
                stmt = stmt.where(Sale.status != "void")
            for sid, number, state in await session.execute(stmt.order_by(model.id.desc())):
                push(
                    "era",
                    f"{tab}-{sid}-{state}",
                    f"{label} {number}",
                    "ERA · xatolik" if state == "error" else "ERA cheki kutilmoqda",
                    f"/sales?tab={tab}&fiscal=pending&item={sid}",
                    True,
                )
    if me.role in COSTS:
        for oid, due, vendor in await session.execute(
            select(SupplyOrder.id, SupplyOrder.due, Supplier.name)
            .join(Supplier)
            .where(SupplyOrder.status == "ordered", SupplyOrder.due <= d)
        ):
            push(
                "stock",
                f"supply-{oid}-{due}",
                vendor,
                f"Buyurtma №{oid} · {due:%d.%m.%Y}",
                f"/procurement?tab=orders&id={oid}",
                due < d,
            )
    return sorted(items, key=lambda item: not item["urgent"])


@router.get("/intelligence")
async def intelligence(session: Session, days: int = Query(30, ge=7, le=90)):
    d = today()
    end = datetime.combine(d + timedelta(days=1), time.min)
    start = end - timedelta(days=days)
    current = await day_summary(session, start, end)
    previous = await day_summary(session, start - timedelta(days=days), start)
    # Qaytarishlar amalga oshirilgan kunga tushadi. Bekor qilingan chek ham teskari yozuvga ega.
    months = defaultdict(int)
    daily = defaultdict(int)
    profile = [0] * 6
    for model, sign in ((Sale, 1), (SaleReturn, -1)):
        stamp = func.date(model.created_at)
        for day, amount in await session.execute(
            select(stamp, func.sum(model.total))
            .where(model.created_at >= datetime(d.year - 2, 1, 1), model.created_at < end)
            .group_by(stamp)
        ):
            months[str(day)[:7]] += sign * int(amount)
            daily[str(day)] += sign * int(amount)
    for total in await session.scalars(
        select(Sale.total).where(Sale.created_at >= start, Sale.created_at < end, Sale.status != "void")
    ):
        profile[sum(total >= cut for cut in (25000, 50000, 100000, 250000, 500000))] += 1
    missed = await session.execute(
        select(func.count(), func.sum(MissedDemand.price * MissedDemand.qty)).where(MissedDemand.created_at >= start)
    )
    count, potential = missed.one()
    debt_days = (await store.get(session, "customers"))["overdueDays"]
    late = await session.scalar(
        select(func.sum(Customer.debt)).where(Customer.debt > 0, Customer.debt_since <= d - timedelta(days=debt_days))
    )
    return dict(
        current=current,
        previous=previous,
        months=months,
        today=d,
        profile=profile,
        daily=[daily[str(start.date() + timedelta(days=i))] for i in range(days)],
        missed=count,
        potential=potential or 0,
        overdue=late or 0,
    )


class DemandIn(In):
    name: str = Field(min_length=1, max_length=200)
    product_id: Id | None = None
    qty: Qty = 1
    price: Price = 0


@router.post("/demand")
async def demand(data: DemandIn, session: Session, me: Me, request: Request):
    if data.qty * data.price > MAX_MONEY:
        raise HTTPException(422, "Talabning jami summasi ruxsat etilgan chegaradan oshdi")
    if data.product_id:
        p = await session.get(Product, data.product_id)
        if not p:
            raise HTTPException(404, "Tovar topilmadi")
        data.name = p.name
    session.add(MissedDemand(**data.model_dump(), user_id=me.id))
    record(session, request, "plan.demand", data.name, {"qty": data.qty})
    await session.commit()
    return {"ok": True}


def expiry_exposure(batches, rate, d):
    """FEFO. Bitta kunning talabi bir nechta partiyaga takroran yozilmaydi."""
    used = 0
    risk = []
    for b in batches:
        if b.expiry is None or b.expiry < d:
            continue
        capacity = max(0, int(round(((b.expiry - d).days + 1) * rate, 9)) - used)
        take = min(b.qty_left, capacity)
        used += take
        if take < b.qty_left:
            n = b.qty_left - take
            risk.append(dict(batch=b.batch_no or str(b.id), expiry=b.expiry, qty=n, value=round(n * b.unit_cost)))
    return risk


@router.get("/inventory")
async def inventory(
    session: Session,
    days: int = Query(30, ge=7, le=365),
    horizon: int = Query(14, ge=1, le=180),
    lead: int = Query(3, ge=0, le=90),
):
    d = today()
    start = d - timedelta(days=days - 1)
    stock = defaultdict(list)
    for b in await session.execute(
        select(Batch.id, Batch.product_id, Batch.expiry, Batch.qty_left, Batch.unit_cost, Batch.batch_no)
        .where(Batch.qty_left > 0)
        .order_by(Batch.expiry, Batch.received_at, Batch.id)
    ):
        stock[b.product_id].append(b)
    sold = defaultdict(lambda: defaultdict(int))
    movements = defaultdict(lambda: defaultdict(int))
    # Orqaga hisoblaganda partiya tugagan kunning oxiridagi sotiladigan qoldiqni tiklaymiz.
    expired = defaultdict(lambda: defaultdict(int))
    for pid, batches in stock.items():
        for batch in batches:
            if batch.expiry and start <= batch.expiry < d:
                expired[pid][str(batch.expiry)] += batch.qty_left
    date_expr = func.date(StockMove.created_at)
    for pid, day, kind, expiry, qty in await session.execute(
        select(StockMove.product_id, date_expr, StockMove.kind, Batch.expiry, func.sum(StockMove.qty))
        .join(Batch, StockMove.batch_id == Batch.id)
        .where(StockMove.created_at >= datetime.combine(start, time.min))
        .group_by(StockMove.product_id, date_expr, StockMove.kind, Batch.expiry)
    ):
        if kind in ("sale", "return"):
            sold[pid][str(day)] -= qty
        if expiry and str(expiry) < str(day):
            expired[pid][str(expiry)] -= qty
            continue
        movements[pid][str(day)] += qty
    last = dict(
        (
            await session.execute(
                select(StockMove.product_id, func.max(StockMove.created_at))
                .where(StockMove.kind == "sale")
                .group_by(StockMove.product_id)
            )
        ).all()
    )
    packs = {}
    for pid, unit, factor in await session.execute(
        select(ProductUnit.product_id, ProductUnit.name, ProductUnit.factor).order_by(
            ProductUnit.factor, ProductUnit.id
        )
    ):
        packs[pid] = (unit, factor)
    incoming = defaultdict(int)
    for lines in await session.scalars(select(SupplyOrder.lines).where(SupplyOrder.status == "ordered")):
        for line in lines:
            incoming[line["productId"]] += line["factor"] * line["qty"]
    # Qabul paytida miqdor yoki qadoq tuzatilsa, endi qoralamadagi haqiqiy satrlar kutiladi.
    for product_id, qty in await session.execute(
        select(PurchaseLine.product_id, func.sum(PurchaseLine.factor * PurchaseLine.qty))
        .select_from(PurchaseLine)
        .join(Purchase)
        .join(SupplyOrder, SupplyOrder.purchase_id == Purchase.id)
        .where(SupplyOrder.status == "receiving", Purchase.status == "draft")
        .group_by(PurchaseLine.product_id)
    ):
        incoming[product_id] += int(qty)
    rows = []
    dates = [str(d - timedelta(days=i)) for i in range(days)]
    for pid, name, unit, minimum, created in await session.execute(
        select(Product.id, Product.name, Product.base_unit, Product.min_stock, Product.created_at)
        .where(Product.is_active)
        .order_by(Product.name)
    ):
        batches = stock[pid]
        good = [b for b in batches if not b.expiry or b.expiry >= d]
        have = sum(b.qty_left for b in good)
        value = sum(round(b.qty_left * b.unit_cost) for b in good)
        # Sotuv bo‘lmagan, kun boshida ham oxirida ham qoldiqsiz kunlarni bazaga kiritmaymiz.
        closing = have
        available = 0
        for day in dates:
            closing += expired[pid].get(day, 0)
            opening = closing - movements[pid].get(day, 0)
            available += int(max(opening, closing, sold[pid].get(day, 0)) > 0)
            closing = opening
        n = max(0, sum(sold[pid].values()))
        rate = n / available if available else 0
        age = (d - (last.get(pid) or created).date()).days
        risk = expiry_exposure(good, rate, d) if available >= 7 else []
        waste = sum(r["qty"] for r in risk if (r["expiry"] - d).days < horizon + lead)
        forecast = (n * (horizon + lead) + available - 1) // available if available else 0
        need = max(0, max(minimum, forecast) - have + waste - incoming[pid])
        pack, factor = packs.get(pid, (unit, 1))
        rows.append(
            dict(
                id=pid,
                name=name,
                unit=unit,
                have=have,
                value=value,
                sold=n,
                available=available,
                unassessed=available < 7 and any(b.expiry for b in good),
                rate=round(rate, 3),
                left=round(have / rate, 1) if rate else None,
                risk=risk,
                riskValue=sum(r["value"] for r in risk),
                age=age,
                incoming=incoming[pid],
                need=need,
                packs=ceil(need / factor),
                pack=pack,
                factor=factor,
                trend=[sold[pid].get(day, 0) for day in reversed(dates[:30])],
            )
        )
    missed = []
    for pid, name, count, qty, amount in await session.execute(
        select(
            MissedDemand.product_id,
            MissedDemand.name,
            func.count(),
            func.sum(MissedDemand.qty),
            func.sum(MissedDemand.qty * MissedDemand.price),
        )
        .where(MissedDemand.created_at >= datetime.combine(start, time.min))
        .group_by(MissedDemand.product_id, MissedDemand.name)
        .order_by(func.count().desc(), MissedDemand.name, MissedDemand.product_id)
    ):
        missed.append(dict(productId=pid, name=name, count=count, qty=qty, amount=amount))
    return dict(rows=rows, missed=missed)


class PlanIn(In):
    day: Day
    kind: Literal["receipt", "debt", "supplier", "expense", "budget"]
    label: str = Field(min_length=1, max_length=120)
    amount: Money = Field(gt=0)


@router.post("/finance")
async def add_plan(data: PlanIn, session: Session, request: Request):
    if data.kind == "budget":
        data.day = data.day.replace(day=1)
        if data.day < today().replace(day=1):
            raise HTTPException(422, "Joriy yoki kelgusi oyni tanlang")
    elif data.day < today():
        raise HTTPException(422, "Bugun yoki kelgusi sanani tanlang")
    plan = CashPlan(**data.model_dump())
    session.add(plan)
    await session.flush()
    record(session, request, "plan.cash", str(plan.id), data.model_dump(mode="json"))
    await session.commit()
    return {"id": plan.id}


@router.post("/finance/{pid}/close")
async def close_plan(pid: Id, session: Session, request: Request):
    plan = await session.get(CashPlan, pid)
    if not plan:
        raise HTTPException(404, "Reja topilmadi")
    plan.closed = True
    record(session, request, "plan.cash", str(pid), {"closed": True})
    await session.commit()
    return {"ok": True}


@router.get("/finance")
async def finance(session: Session):
    d = today()
    start = d.replace(day=1)
    cash = await balances(session)
    plans = list(
        await session.scalars(
            select(CashPlan)
            .where(CashPlan.closed.is_(False), (CashPlan.kind != "budget") | (CashPlan.day >= start))
            .order_by(CashPlan.day, CashPlan.id)
        )
    )
    expenses = await session.execute(
        select(ExpenseCategory.name, func.sum(-CashMovement.amount))
        .select_from(CashMovement)
        .outerjoin(ExpenseCategory, CashMovement.category_id == ExpenseCategory.id)
        .where(CashMovement.created_at >= datetime.combine(start, time.min), CashMovement.kind == "expense")
        .group_by(ExpenseCategory.name)
        .order_by(func.sum(-CashMovement.amount).desc())
    )
    mix = [dict(name=name or "Boshqa", amount=amount) for name, amount in expenses if amount > 0]
    kinds = await session.execute(
        select(CashMovement.kind, func.sum(CashMovement.amount))
        .where(CashMovement.created_at >= datetime.combine(start, time.min), CashMovement.kind.not_in(INTERNAL))
        .group_by(CashMovement.kind)
    )
    # Bir xil turdagi hisoblararo harakatlar yig‘indida bekor bo‘ladi.
    flows = [dict(kind=KIND_LABELS.get(kind, kind), amount=int(amount)) for kind, amount in kinds if amount]
    history = await day_summary(
        session, datetime.combine(d - timedelta(days=30), time.min), datetime.combine(d, time.min)
    )
    return dict(
        today=d,
        cash=cash["cash"],
        bank=cash["bank"],
        transit=cash["transit"],
        flows=flows,
        expenses=mix,
        history=history,
        plans=[dict(id=p.id, label=p.label, kind=p.kind, day=p.day, amount=p.amount) for p in plans],
        receivable=await session.scalar(select(func.sum(Customer.debt)).where(Customer.debt > 0)) or 0,
        payable=await session.scalar(select(func.sum(Supplier.debt)).where(Supplier.debt > 0)) or 0,
    )
