"""Ombor: partiyalar, harakatlar tarixi, muddat nazorati, hisobdan chiqarish, inventarizatsiya, buyurtma ro'yxati."""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, select

from app import ops, store, xlsx
from app.audit import record
from app.db import today
from app.deps import Me, Session, UserDep
from app.models import Batch, Product, Sale, SaleLine, StockCount, StockCountLine, StockMove, Supplier, Writeoff
from app.schemas import In, iso, period
from app.stock import quantities

router = APIRouter(prefix="/api", tags=["inventory"], dependencies=[UserDep])

MOVE_LABELS = {
    "purchase": "Kirim",
    "opening": "Boshlang'ich qoldiq",
    "sale": "Sotuv",
    "return": "Mijoz qaytardi",
    "writeoff": "Hisobdan chiqarildi",
    "supplier_return": "Yetkazib beruvchiga qaytarildi",
    "count": "Inventarizatsiya",
    "cancel": "Kirim bekor qilindi",
    "adjust": "Qoldiq qo'lda tuzatildi",
}


def batch_out(b: Batch, suppliers: dict[int, str] | None = None) -> dict:
    days = (b.expiry - today()).days if b.expiry else None
    return {
        "id": b.id,
        "productId": b.product_id,
        "product": b.product.name if b.product else "",
        "baseUnit": b.product.base_unit if b.product else "",
        "batchNo": b.batch_no,
        "expiry": iso(b.expiry),
        "daysLeft": days,
        "expired": days is not None and days < 0,
        "qtyIn": b.qty_in,
        "qtyLeft": b.qty_left,
        "unitCost": round(b.unit_cost, 2),
        "value": round(b.qty_left * b.unit_cost),
        "supplier": (suppliers or {}).get(b.supplier_id or 0),
        "receivedAt": iso(b.received_at),
    }


async def _suppliers(session) -> dict[int, str]:
    return dict((await session.execute(select(Supplier.id, Supplier.name))).all())


@router.get("/batches")
async def batches(session: Session, product_id: int | None = Query(None, alias="productId"), all: bool = False):
    stmt = select(Batch)
    if product_id:
        stmt = stmt.where(Batch.product_id == product_id)
    if not all:
        stmt = stmt.where(Batch.qty_left > 0)
    rows = await session.scalars(stmt.order_by(Batch.expiry.is_(None), Batch.expiry, Batch.id).limit(1000))
    sup = await _suppliers(session)
    return [batch_out(b, sup) for b in rows]


@router.get("/stock/summary")
async def stock_summary(session: Session):
    cfg = await store.get(session, "stock")
    warn = today() + timedelta(days=int(cfg["expiryWarnDays"]))
    products = list(await session.scalars(select(Product).where(Product.is_active.is_(True))))
    q = await quantities(session)
    value = sum(r["value"] for r in q.values())
    expired_value = round(
        await session.scalar(
            select(func.coalesce(func.sum(Batch.qty_left * Batch.unit_cost), 0)).where(
                Batch.qty_left > 0, Batch.expiry < today()
            )
        )
        or 0
    )
    expiring = await session.scalar(
        select(func.count()).select_from(Batch).where(Batch.qty_left > 0, Batch.expiry >= today(), Batch.expiry <= warn)
    )
    low = sum(1 for p in products if p.min_stock > 0 and q.get(p.id, {}).get("sellable", 0) < p.min_stock)
    out = sum(1 for p in products if q.get(p.id, {}).get("sellable", 0) == 0)
    return {
        "products": len(products),
        "value": value,
        "expiredValue": expired_value,
        "expiringBatches": expiring,
        "lowStock": low,
        "outOfStock": out,
        "warnDays": int(cfg["expiryWarnDays"]),
    }


@router.get("/stock/expiring")
async def expiring(session: Session, days: int | None = None, expired: bool = False, format: str = "json"):
    cfg = await store.get(session, "stock")
    limit = today() + timedelta(days=days if days is not None else int(cfg["expiryWarnDays"]))
    stmt = select(Batch).where(Batch.qty_left > 0, Batch.expiry.is_not(None))
    stmt = stmt.where(Batch.expiry < today()) if expired else stmt.where(Batch.expiry <= limit)
    rows = list(await session.scalars(stmt.order_by(Batch.expiry)))
    sup = await _suppliers(session)
    items = [batch_out(b, sup) for b in rows]
    if format == "xlsx":
        data = xlsx.workbook(
            "Muddat nazorati",
            ["Tovar", "Partiya", "Muddati", "Qolgan kun", "Qoldiq", "Birlik", "Tannarx summasi", "Yetkazib beruvchi"],
            [
                [
                    i["product"],
                    i["batchNo"],
                    i["expiry"],
                    i["daysLeft"],
                    i["qtyLeft"],
                    i["baseUnit"],
                    i["value"],
                    i["supplier"] or "",
                ]
                for i in items
            ],
        )
        return xlsx.response(data, "muddat-nazorati.xlsx")
    return {"items": items, "value": sum(i["value"] for i in items)}


@router.get("/stock/moves")
async def moves(
    session: Session,
    product_id: int | None = Query(None, alias="productId"),
    kind: str | None = None,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    page: int = Query(1, ge=1),
    size: int = Query(100, ge=1, le=500),
):
    start, end, _, _ = period(date_from, date_to, 90)
    stmt = select(StockMove, Product.name, Product.base_unit).join(Product, Product.id == StockMove.product_id)
    stmt = stmt.where(StockMove.created_at >= start, StockMove.created_at < end)
    if product_id:
        stmt = stmt.where(StockMove.product_id == product_id)
    if kind:
        stmt = stmt.where(StockMove.kind == kind)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await session.execute(stmt.order_by(StockMove.id.desc()).offset((page - 1) * size).limit(size))).all()
    return {
        "total": total,
        "items": [
            {
                "id": m.id, "createdAt": iso(m.created_at), "productId": m.product_id, "product": name, "baseUnit": unit,
                "kind": m.kind, "label": MOVE_LABELS.get(m.kind, m.kind), "qty": m.qty, "cost": m.cost,
                "batchId": m.batch_id, "refType": m.ref_type, "refId": m.ref_id,
            }
            for m, name, unit in rows
        ],
    }  # fmt: skip


@router.get("/stock/reorder")
async def reorder(session: Session, days: int = Query(30, ge=7, le=180), format: str = "json"):
    """Buyurtma ro'yxati: minimal qoldiqdan kam yoki o'rtacha sotuv bo'yicha `days` kunga yetmaydigan tovarlar."""
    since = today() - timedelta(days=days)
    sold = dict(
        (
            await session.execute(
                select(SaleLine.product_id, func.sum((SaleLine.qty - SaleLine.returned_qty) * SaleLine.factor))
                .join(Sale)
                .where(Sale.created_at >= since)
                .group_by(SaleLine.product_id)
            )
        ).all()
    )
    products = list(await session.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.name)))
    q = await quantities(session)
    last_supplier = dict(
        (
            await session.execute(
                select(Batch.product_id, Batch.supplier_id).where(Batch.supplier_id.is_not(None)).order_by(Batch.id)
            )
        ).all()
    )
    sup = await _suppliers(session)
    items = []
    for p in products:
        have = q.get(p.id, {}).get("sellable", 0)
        per_day = (sold.get(p.id) or 0) / days
        need = max(p.min_stock, round(per_day * days)) - have
        if need <= 0 and not (p.min_stock and have < p.min_stock):
            continue
        pack = max(p.units, key=lambda u: u.factor) if p.units else None
        items.append(
            {
                "productId": p.id, "product": p.name, "baseUnit": p.base_unit, "have": have, "minStock": p.min_stock,
                "soldPerDay": round(per_day, 2), "daysLeft": round(have / per_day, 1) if per_day else None,
                "need": max(need, 0), "packName": pack.name if pack else p.base_unit, "packFactor": pack.factor if pack else 1,
                "needPacks": -(-max(need, 0) // (pack.factor if pack else 1)), "supplier": sup.get(last_supplier.get(p.id) or 0),
            }
        )  # fmt: skip
    if format == "xlsx":
        data = xlsx.workbook(
            "Buyurtma ro'yxati",
            [
                "Tovar",
                "Qoldiq",
                "Min",
                "Kunlik sotuv",
                "Kerak (asosiy birlik)",
                "Qadoq",
                "Kerak (qadoq)",
                "Yetkazib beruvchi",
            ],
            [
                [
                    i["product"],
                    i["have"],
                    i["minStock"],
                    i["soldPerDay"],
                    i["need"],
                    i["packName"],
                    i["needPacks"],
                    i["supplier"] or "",
                ]
                for i in items
            ],
        )
        return xlsx.response(data, "buyurtma-royxati.xlsx")
    return items


# ---------------------------------------------------------------- Hisobdan chiqarish


class WriteoffLineIn(In):
    batch_id: int
    qty: int = Field(gt=0)


class WriteoffIn(In):
    reason: str
    supplier_id: int | None = None
    amount: int | None = Field(default=None, ge=0)
    note: str = ""
    lines: list[WriteoffLineIn]


def writeoff_out(w: Writeoff) -> dict:
    return {
        "id": w.id,
        "number": w.number,
        "reason": w.reason,
        "reasonLabel": ops.WRITEOFF_REASONS.get(w.reason, w.reason),
        "supplier": w.supplier.name if w.supplier else None,
        "totalCost": w.total_cost,
        "note": w.note,
        "createdAt": iso(w.created_at),
        "lines": [
            {
                "product": line.product.name,
                "baseUnit": line.product.base_unit,
                "batchNo": line.batch.batch_no,
                "expiry": iso(line.batch.expiry),
                "qty": line.qty,
                "cost": line.cost,
            }
            for line in w.lines
        ],
    }


@router.get("/writeoffs")
async def writeoffs(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    reason: str | None = None,
):
    start, end, _, _ = period(date_from, date_to, 90)
    stmt = select(Writeoff).where(Writeoff.created_at >= start, Writeoff.created_at < end)
    if reason:
        stmt = stmt.where(Writeoff.reason == reason)
    return [writeoff_out(w) for w in await session.scalars(stmt.order_by(Writeoff.id.desc()))]


@router.post("/writeoffs", status_code=201)
async def writeoff_create(data: WriteoffIn, session: Session, me: Me, request: Request):
    w = await ops.create_writeoff(
        session,
        me,
        data.reason,
        [(x.batch_id, x.qty) for x in data.lines],
        supplier_id=data.supplier_id,
        amount=data.amount,
        note=data.note,
    )
    record(session, request, "writeoff.create", w.number, {"reason": w.reason, "cost": w.total_cost})
    await session.commit()
    w = await session.get(Writeoff, w.id, populate_existing=True)
    return writeoff_out(w)


# ---------------------------------------------------------------- Inventarizatsiya


class CountIn(In):
    category_id: int | None = None
    note: str = ""


class CountLinesIn(In):
    lines: list[dict]  # [{id, counted}]


def count_out(c: StockCount, full: bool = True) -> dict:
    counted = [line for line in c.lines if line.counted is not None]
    out = {
        "id": c.id, "number": c.number, "status": c.status, "scope": c.scope, "note": c.note,
        "shortageCost": c.shortage_cost, "surplusCost": c.surplus_cost, "createdAt": iso(c.created_at), "closedAt": iso(c.closed_at),
        "linesCount": len(c.lines), "countedCount": len(counted),
    }  # fmt: skip
    if full:
        out["lines"] = [
            {
                "id": line.id, "productId": line.product_id, "product": line.product.name, "baseUnit": line.product.base_unit,
                "batchId": line.batch_id, "batchNo": line.batch.batch_no, "expiry": iso(line.batch.expiry),
                "expected": line.expected, "counted": line.counted,
                "diff": None if line.counted is None else line.counted - line.expected,
                "diffCost": None if line.counted is None else round((line.counted - line.expected) * line.batch.unit_cost),
                "barcodes": [b.code for b in line.product.barcodes],
            }
            for line in c.lines
        ]  # fmt: skip
    return out


@router.get("/counts")
async def counts(session: Session):
    return [
        count_out(c, full=False)
        for c in await session.scalars(select(StockCount).order_by(StockCount.id.desc()).limit(100))
    ]


@router.post("/counts", status_code=201)
async def count_create(data: CountIn, session: Session, me: Me):
    if await session.scalar(select(StockCount.id).where(StockCount.status == "open")):
        raise HTTPException(409, "Ochiq inventarizatsiya bor — avval uni yoping")
    stmt = select(Batch).join(Product).where(Batch.qty_left > 0, Product.is_active.is_(True))
    scope = "Hammasi"
    if data.category_id:
        stmt = stmt.where(Product.category_id == data.category_id)
        from app.models import Category

        cat = await session.get(Category, data.category_id)
        scope = cat.name if cat else scope
    batches = list(await session.scalars(stmt.order_by(Product.name, Batch.expiry)))
    c = StockCount(
        number=await store.next_number(session, "count", "I-", 4), scope=scope, note=data.note, user_id=me.id, lines=[]
    )
    for b in batches:
        c.lines.append(StockCountLine(batch_id=b.id, product_id=b.product_id, expected=b.qty_left))
    session.add(c)
    await session.commit()
    return count_out(await session.get(StockCount, c.id, populate_existing=True))


@router.get("/counts/{cid}")
async def count_get(cid: int, session: Session):
    c = await session.get(StockCount, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    return count_out(c)


@router.patch("/counts/{cid}")
async def count_save(cid: int, data: CountLinesIn, session: Session):
    c = await session.get(StockCount, cid)
    if not c or c.status != "open":
        raise HTTPException(409, "Inventarizatsiya ochiq emas")
    by_id = {line.id: line for line in c.lines}
    for item in data.lines:
        line = by_id.get(int(item.get("id", 0)))
        if line is None:
            continue
        v = item.get("counted")
        line.counted = None if v is None or v == "" else max(0, int(v))
    await session.commit()
    return count_out(c)


@router.post("/counts/{cid}/close")
async def count_close(cid: int, session: Session, me: Me, request: Request):
    c = await session.get(StockCount, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    await ops.close_count(session, c, me)
    record(session, request, "count.close", c.number, {"shortage": c.shortage_cost, "surplus": c.surplus_cost})
    await session.commit()
    return count_out(c)


@router.post("/counts/{cid}/cancel")
async def count_cancel(cid: int, session: Session):
    c = await session.get(StockCount, cid)
    if not c or c.status != "open":
        raise HTTPException(409, "Inventarizatsiya ochiq emas")
    c.status = "cancelled"
    await session.commit()
    return count_out(c, full=False)
