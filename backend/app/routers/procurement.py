"""Yetkazib beruvchi taklifidan kirim qoralamasigacha."""

import asyncio
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, UploadFile
from pydantic import Field, ValidationError
from sqlalchemy import select

from app import store, xlsx
from app.audit import record
from app.db import now, today
from app.deps import Me, Session, UserDep
from app.models import Product, ProductUnit, Purchase, PurchaseLine, Supplier, SupplyOrder, VendorOffer
from app.routers.purchases import LineIn, PurchaseIn, _lines
from app.schemas import MAX_MONEY, Id, In, Price, Qty

router = APIRouter(prefix="/api/business/procurement", tags=["procurement"], dependencies=[UserDep])


class Quote(In):
    unit_id: Id
    cost: Price = Field(gt=0)
    lead: int = Field(default=1, ge=0, le=365)
    term: int = Field(default=0, ge=0, le=365)


async def save_quotes(supplier_id, quotes, session, request):
    vendor = await session.get(Supplier, supplier_id)
    if not vendor or not vendor.is_active:
        raise HTTPException(422, "Faol yetkazib beruvchi tanlang")
    units = {q.unit_id for q in quotes}
    active = set(
        await session.scalars(select(ProductUnit.id).join(Product).where(Product.is_active, ProductUnit.id.in_(units)))
    )
    if not units or len(units) != len(quotes) or active != units:
        raise HTTPException(422, "Takrorlangan yoki topilmagan qadoq bor")
    old = {
        o.unit_id: o
        for o in await session.scalars(
            select(VendorOffer).where(VendorOffer.supplier_id == supplier_id, VendorOffer.unit_id.in_(units))
        )
    }
    for q in quotes:
        item = old.get(q.unit_id) or VendorOffer(unit_id=q.unit_id, supplier_id=supplier_id)
        item.cost, item.lead, item.term, item.updated_at = q.cost, q.lead, q.term, now()
        session.add(item)
    record(session, request, "plan.quote", str(supplier_id), {"rows": len(quotes)})
    await session.commit()
    return {"count": len(quotes)}


@router.post("/offer/{supplier_id}")
async def offer(supplier_id: Id, quote: Quote, session: Session, request: Request):
    return await save_quotes(supplier_id, [quote], session, request)


@router.get("/template")
async def template(session: Session):
    rows = await session.execute(
        select(Product.code, Product.name, ProductUnit.name, ProductUnit.factor)
        .join(ProductUnit)
        .where(Product.is_active)
        .order_by(Product.name)
    )
    return await xlsx.download(
        "narxlar.xlsx",
        "Narxlar · narxi yo‘q qatorlar tashlab ketiladi",
        ["Kod", "Tovar", "Birlik", "Koeffitsiyent", "Narx", "Yetkazish", "Nasiya"],
        [(*r, None, 1, 0) for r in rows],
    )


@router.post("/import/{supplier_id}")
async def import_quotes(supplier_id: Id, file: UploadFile, session: Session, request: Request):
    try:
        rows = await asyncio.to_thread(xlsx.read_rows, await file.read())
    except xlsx.BadFile as e:
        raise HTTPException(422, str(e)) from e
    mapping = {}
    for code, name, unit, factor, uid in await session.execute(
        select(Product.code, Product.name, ProductUnit.name, ProductUnit.factor, ProductUnit.id)
        .join(ProductUnit)
        .where(Product.is_active)
    ):
        for key in [("name", name), ("code", code)]:
            if key[1]:
                k = (key[0], key[1].strip().casefold(), unit.strip().casefold())
                mapping[k] = (uid, factor) if k not in mapping else None
    quotes = []
    for row in rows:
        if row.get("narx") in (None, ""):
            continue
        code = str(row.get("kod") or "").strip()
        key = (
            "code" if code else "name",
            (code or str(row.get("tovar") or "")).strip().casefold(),
            str(row.get("birlik") or "").strip().casefold(),
        )
        match = mapping.get(key)
        if not match or (row.get("koeffitsiyent") is not None and str(row["koeffitsiyent"]) != str(match[1])):
            raise HTTPException(422, f"{row['#']}-qator. Tovar yoki birlikni aniq moslab bo‘lmadi")
        try:
            quotes.append(
                Quote(unit_id=match[0], cost=row["narx"], lead=row.get("yetkazish") or 0, term=row.get("nasiya") or 0)
            )
        except ValidationError as e:
            raise HTTPException(422, f"{row['#']}-qator. Narx yoki kun noto‘g‘ri") from e
    if not quotes:
        raise HTTPException(422, "Namunadagi Narx ustunini to‘ldiring")
    return await save_quotes(supplier_id, quotes, session, request)


def status_of(order, state):
    if order.status != "receiving":
        return order.status
    return {"posted": "received", "draft": "receiving"}.get(state, "cancelled")


@router.get("")
async def overview(session: Session):
    offers = []
    for o, v, pid, name, base, unit, factor in await session.execute(
        select(
            VendorOffer,
            Supplier.name,
            Product.id,
            Product.name,
            Product.base_unit,
            ProductUnit.name,
            ProductUnit.factor,
        )
        .select_from(VendorOffer)
        .join(Supplier)
        .join(ProductUnit, VendorOffer.unit_id == ProductUnit.id)
        .join(Product, ProductUnit.product_id == Product.id)
        .where(Product.is_active, Supplier.is_active)
        .order_by(Product.name, Supplier.name)
    ):
        offers.append(
            dict(
                id=o.id,
                supplierId=o.supplier_id,
                supplier=v,
                productId=pid,
                product=name,
                base=base,
                unitId=o.unit_id,
                unit=unit,
                factor=factor,
                cost=o.cost,
                lead=o.lead,
                term=o.term,
                date=o.updated_at.date(),
            )
        )
    orders = []
    for o, v, s, number, total, posted in await session.execute(
        select(SupplyOrder, Supplier.name, Purchase.status, Purchase.number, Purchase.total, Purchase.posted_at)
        .select_from(SupplyOrder)
        .join(Supplier)
        .outerjoin(Purchase, SupplyOrder.purchase_id == Purchase.id)
        .order_by(SupplyOrder.id.desc())
    ):
        orders.append(
            dict(
                id=o.id,
                supplier=v,
                supplierId=o.supplier_id,
                lines=o.lines,
                due=o.due,
                day=o.created_at.date(),
                status=status_of(o, s),
                purchaseId=o.purchase_id,
                number=number,
                total=total,
                received=posted.date() if posted else None,
            )
        )
    # Narx tarixida faqat omborga o‘tkazilgan haqiqiy kirimlar.
    recent = await session.execute(
        select(PurchaseLine.product_id, Supplier.name, PurchaseLine.factor, PurchaseLine.cost, Purchase.posted_at)
        .select_from(PurchaseLine)
        .join(Purchase)
        .join(Supplier, Purchase.supplier_id == Supplier.id)
        .where(Purchase.status == "posted", Purchase.kind == "purchase")
        .order_by(Purchase.posted_at.desc())
        .limit(1000)
    )
    return dict(
        offers=offers,
        orders=orders,
        history=[dict(productId=p, supplier=s, factor=f, cost=c, day=t.date()) for p, s, f, c, t in recent if t],
    )


class OrderLine(In):
    offer_id: Id
    qty: Qty
    cost: Price
    factor: int = Field(gt=0)
    lead: int
    term: int


class OrderIn(In):
    ref: str = Field(min_length=10, max_length=64)
    lines: list[OrderLine] = Field(min_length=1, max_length=200)


@router.post("/order")
async def create_order(data: OrderIn, request: Request, session: Session):
    previous = await session.scalar(select(SupplyOrder).where(SupplyOrder.ref == data.ref))
    if previous:
        if any("offerId" in r for r in previous.lines):
            expected = {r["offerId"]: (r["qty"], r["cost"], r["factor"], r["lead"], r["term"]) for r in previous.lines}
            actual = {r.offer_id: (r.qty, r.cost, r.factor, r.lead, r.term) for r in data.lines}
            if expected != actual or len(actual) != len(data.lines):
                raise HTTPException(409, "Bu so‘rov raqami bilan boshqa buyurtma saqlangan")
        return {"id": previous.id}
    selected = {r.offer_id: r for r in data.lines}
    lines = []
    suppliers = set()
    products = set()
    for o, pid, name, unit, factor in await session.execute(
        select(VendorOffer, Product.id, Product.name, ProductUnit.name, ProductUnit.factor)
        .select_from(VendorOffer)
        .join(Supplier)
        .join(ProductUnit, VendorOffer.unit_id == ProductUnit.id)
        .join(Product, ProductUnit.product_id == Product.id)
        .where(VendorOffer.id.in_(selected), Supplier.is_active, Product.is_active)
    ):
        r = selected[o.id]
        if (o.cost, o.lead, o.term, factor) != (r.cost, r.lead, r.term, r.factor):
            raise HTTPException(409, "Taklif o‘zgardi, ro‘yxatni yangilang")
        suppliers.add(o.supplier_id)
        products.add(pid)
        lines.append(
            dict(
                offerId=o.id,
                productId=pid,
                name=name,
                unitId=o.unit_id,
                unit=unit,
                factor=factor,
                cost=o.cost,
                qty=r.qty,
                term=o.term,
                lead=o.lead,
            )
        )
    if len(suppliers) != 1 or len(products) != len(data.lines) or sum(r["cost"] * r["qty"] for r in lines) > MAX_MONEY:
        raise HTTPException(422, "Bitta yetkazib beruvchini, tovarlar va jami summani tekshiring")
    order = SupplyOrder(
        supplier_id=suppliers.pop(),
        ref=data.ref,
        lines=lines,
        due=today() + timedelta(days=max(r["lead"] for r in lines)),
    )
    session.add(order)
    await session.flush()
    record(session, request, "plan.order", str(order.id), {"status": "ordered"})
    await session.commit()
    return {"id": order.id}


@router.get("/order/{oid}/export")
async def export_order(oid: Id, session: Session):
    order = await session.get(SupplyOrder, oid)
    if not order:
        raise HTTPException(404, "Buyurtma topilmadi")
    vendor = await session.get(Supplier, order.supplier_id)
    return await xlsx.download(
        f"buyurtma-{oid}.xlsx",
        f"Buyurtma №{oid} · {vendor.name} · {order.due:%d.%m.%Y}",
        ["Tovar", "Birlik", "Miqdor", "Narx", "Jami", "Nasiya (kun)"],
        [(r["name"], r["unit"], r["qty"], r["cost"], r["qty"] * r["cost"], r["term"]) for r in order.lines],
    )


@router.post("/order/{oid}/{action}")
async def transition(oid: Id, action: Literal["receive", "cancel"], me: Me, session: Session, request: Request):
    order = await session.get(SupplyOrder, oid)
    if not order or order.status != "ordered":
        raise HTTPException(409, "Buyurtma allaqachon o‘zgargan")
    if action == "cancel":
        order.status = "cancelled"
    else:
        data = PurchaseIn(
            supplier_id=order.supplier_id,
            lines=[
                LineIn(product_id=r["productId"], unit_id=r["unitId"], cost=r["cost"], qty=r["qty"])
                for r in order.lines
            ],
        )
        lines = await _lines(session, data)
        if any(line.factor != r["factor"] for line, r in zip(lines, order.lines, strict=True)):
            raise HTTPException(409, "Qadoq o‘zgargan. Buyurtmani tekshiring.")
        draft = Purchase(
            number=await store.next_number(session, "purchase", "K-"),
            supplier_id=order.supplier_id,
            user_id=me.id,
            note=f"Buyurtma №{oid}",
            lines=lines,
        )
        session.add(draft)
        await session.flush()
        order.purchase_id = draft.id
        order.status = "receiving"
        record(session, request, "purchase.create", draft.number, {"order": oid})
    record(session, request, "plan.order", str(oid), {"status": order.status})
    await session.commit()
    return {"purchaseId": order.purchase_id}
