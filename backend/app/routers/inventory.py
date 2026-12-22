"""Ombor: partiyalar, harakatlar tarixi, muddat nazorati, hisobdan chiqarish, inventarizatsiya, buyurtma ro'yxati."""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import case, func, select

from app import ops, store, xlsx
from app.audit import record
from app.db import today
from app.deps import COSTS, Me, Session, UserDep
from app.models import (
    Batch,
    JournalEntry,
    JournalLine,
    Product,
    ProductUnit,
    Sale,
    SaleLine,
    StockCount,
    StockCountLine,
    StockMove,
    Supplier,
    Writeoff,
)
from app.schemas import MAX_LINES, Id, In, Money, Note, iso, period
from app.stock import levels, value_of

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


def batch_out(b: Batch, suppliers: dict[int, str] | None = None, *, costs: bool = True) -> dict:
    """costs=False — tannarx va qiymat ko'rsatilmaydi (kassir)."""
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
        "unitCost": b.unit_cost if costs else None,
        "supplierId": b.supplier_id if costs else None,
        "value": value_of(b.qty_left, b.unit_cost) if costs else None,
        "supplier": (suppliers or {}).get(b.supplier_id or 0),
        "receivedAt": iso(b.received_at),
    }


async def _suppliers(session) -> dict[int, str]:
    return dict((await session.execute(select(Supplier.id, Supplier.name))).all())


@router.get("/batches")
async def batches(session: Session, me: Me, product_id: int | None = Query(None, alias="productId"), all: bool = False):
    stmt = select(Batch)
    if product_id:
        stmt = stmt.where(Batch.product_id == product_id)
    if not all:
        stmt = stmt.where(Batch.qty_left > 0)
    rows = await session.scalars(stmt.order_by(Batch.expiry.is_(None), Batch.expiry, Batch.id).limit(1000))
    sup = await _suppliers(session)
    return [batch_out(b, sup, costs=me.role in COSTS) for b in rows]


async def _value(session, *where) -> int:
    """Partiyalar qiymati — har partiya alohida yaxlitlanadi (buxgalteriyadagi 2900 bilan aynan bir xil)."""
    rows = await session.execute(select(Batch.qty_left, Batch.unit_cost).where(Batch.qty_left > 0, *where))
    return sum(value_of(q, c) for q, c in rows.all())


@router.get("/stock/summary")
async def stock_summary(session: Session, me: Me):
    cfg = await store.get(session, "stock")
    warn = today() + timedelta(days=int(cfg["expiryWarnDays"]))
    lv = levels()
    have = func.coalesce(lv.c.sellable, 0)
    count, low, out = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(
                    func.sum(case((Product.min_stock > 0, case((have < Product.min_stock, 1), else_=0)), else_=0)), 0
                ),
                func.coalesce(func.sum(case((have == 0, 1), else_=0)), 0),
            )
            .select_from(Product)
            .outerjoin(lv, lv.c.product_id == Product.id)
            .where(Product.is_active.is_(True))
        )
    ).one()
    costs = me.role in COSTS
    value = await _value(session) if costs else None
    expired_value = await _value(session, Batch.expiry < today()) if costs else None
    expiring = await session.scalar(
        select(func.count()).select_from(Batch).where(Batch.qty_left > 0, Batch.expiry >= today(), Batch.expiry <= warn)
    )
    return {
        "products": int(count),
        "value": value,
        "expiredValue": expired_value,
        "expiringBatches": expiring,
        "lowStock": int(low),
        "outOfStock": int(out),
        "warnDays": int(cfg["expiryWarnDays"]),
    }


@router.get("/stock/expiring")
async def expiring(
    session: Session,
    me: Me,
    days: int | None = Query(None, ge=0, le=3650),
    expired: bool = False,
    format: str = "json",
):
    cfg = await store.get(session, "stock")
    limit = today() + timedelta(days=days if days is not None else int(cfg["expiryWarnDays"]))
    stmt = select(Batch).where(Batch.qty_left > 0, Batch.expiry.is_not(None))
    stmt = stmt.where(Batch.expiry < today()) if expired else stmt.where(Batch.expiry.between(today(), limit))
    rows = list(await session.scalars(stmt.order_by(Batch.expiry).limit(20_000)))
    sup = await _suppliers(session)
    costs = me.role in COSTS
    items = [batch_out(b, sup, costs=costs) for b in rows]
    if format == "xlsx":
        cols = ["Tovar", "Partiya", "Muddati", "Qolgan kun", "Qoldiq", "Birlik"]
        cols += ["Tannarx summasi"] if costs else []
        data = xlsx.workbook(
            "Muddat nazorati",
            [*cols, "Yetkazib beruvchi"],
            [
                [
                    i["product"],
                    i["batchNo"],
                    i["expiry"],
                    i["daysLeft"],
                    i["qtyLeft"],
                    i["baseUnit"],
                    *([i["value"]] if costs else []),
                    i["supplier"] or "",
                ]
                for i in items
            ],
        )
        return xlsx.response(data, "muddat-nazorati.xlsx")
    return {"items": items, "value": sum(i["value"] for i in items) if costs else None}


@router.get("/stock/moves")
async def moves(
    session: Session,
    me: Me,
    product_id: int | None = Query(None, alias="productId"),
    kind: str | None = Query(None, max_length=30),
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    page: int = Query(1, ge=1, le=1_000_000),
    size: int = Query(100, ge=1, le=500),
):
    costs = me.role in COSTS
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
                "kind": m.kind, "label": MOVE_LABELS.get(m.kind, m.kind), "qty": m.qty, "cost": m.cost if costs else None,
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
    # Ustunlar bo'yicha so'rov — tovar obyektlari (birlik, shtrix-kod bilan) yuklanmaydi
    lv = levels()
    products = (
        await session.execute(
            select(Product.id, Product.name, Product.base_unit, Product.min_stock, func.coalesce(lv.c.sellable, 0))
            .outerjoin(lv, lv.c.product_id == Product.id)
            .where(Product.is_active.is_(True))
            .order_by(Product.name)
        )
    ).all()
    packs: dict[int, tuple[str, int]] = {}
    for pid, name, factor in (
        await session.execute(select(ProductUnit.product_id, ProductUnit.name, ProductUnit.factor))
    ).all():
        if pid not in packs or factor > packs[pid][1]:
            packs[pid] = (name, factor)
    last = (
        select(Batch.product_id, func.max(Batch.id).label("bid"))
        .where(Batch.supplier_id.is_not(None))
        .group_by(Batch.product_id)
        .subquery()
    )
    last_supplier = dict(
        (await session.execute(select(Batch.product_id, Batch.supplier_id).join(last, Batch.id == last.c.bid))).all()
    )
    sup = await _suppliers(session)
    items = []
    for pid, name, base_unit, min_stock, have in products:
        have = int(have)
        per_day = (sold.get(pid) or 0) / days
        need = max(min_stock, round(per_day * days)) - have
        if need <= 0 and not (min_stock and have < min_stock):
            continue
        pack_name, pack_factor = packs.get(pid, (base_unit, 1))
        items.append(
            {
                "productId": pid, "product": name, "baseUnit": base_unit, "have": have, "minStock": min_stock,
                "soldPerDay": round(per_day, 2), "daysLeft": round(have / per_day, 1) if per_day else None,
                "need": max(need, 0), "packName": pack_name, "packFactor": pack_factor,
                "needPacks": -(-max(need, 0) // pack_factor), "supplier": sup.get(last_supplier.get(pid) or 0),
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
    batch_id: Id
    qty: int = Field(gt=0, le=1_000_000_000)


class WriteoffIn(In):
    reason: Literal[tuple(ops.WRITEOFF_REASONS)]  # type: ignore[valid-type]
    supplier_id: Id | None = None
    amount: Money | None = None
    note: Note = ""
    lines: list[WriteoffLineIn] = Field(min_length=1, max_length=MAX_LINES)


async def _supplier_credits(session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    rows = await session.execute(
        select(JournalEntry.ref_id, func.sum(JournalLine.debit - JournalLine.credit))
        .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
        .where(JournalEntry.ref_type == "writeoff", JournalEntry.ref_id.in_(ids),
               JournalLine.account.in_(("6010", "4310")))
        .group_by(JournalEntry.ref_id)
    )
    return {wid: int(amount) for wid, amount in rows}


def writeoff_out(w: Writeoff, credits: dict[int, int]) -> dict:
    return {
        "id": w.id,
        "number": w.number,
        "reason": w.reason,
        "reasonLabel": ops.WRITEOFF_REASONS.get(w.reason, w.reason),
        "supplier": w.supplier.name if w.supplier else None,
        "totalCost": w.total_cost,
        "supplierCredit": credits.get(w.id, 0) if w.reason == "supplier_return" else None,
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
    rows = list(await session.scalars(stmt.order_by(Writeoff.id.desc())))
    credits = await _supplier_credits(session, [w.id for w in rows if w.reason == "supplier_return"])
    return [writeoff_out(w, credits) for w in rows]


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
    return writeoff_out(w, await _supplier_credits(session, [w.id]))


# ---------------------------------------------------------------- Inventarizatsiya


class CountIn(In):
    category_id: Id | None = None
    note: Note = ""


class CountLineIn(In):
    id: Id
    counted: int | None = Field(default=None, strict=True, ge=0, le=ops.MAX_STOCK)
    current: int | None = Field(default=None, strict=True, ge=0, le=ops.MAX_STOCK)


class CountVersion(In):
    revision: int | None = Field(default=None, ge=0)


class CountLinesIn(CountVersion):
    lines: list[CountLineIn] = Field(max_length=100_000)


class CountAddIn(CountVersion):
    product_id: Id


def _check_revision(c: StockCount, revision: int | None):
    if revision is not None and revision != c.revision:
        raise HTTPException(409, "Inventarizatsiya boshqa oynada o‘zgardi. Sanoqni yangilab tekshiring")


def _diff_cost(line: StockCountLine):
    if line.counted is None:
        return None
    if line.posted_diff_cost is not None:
        return line.posted_diff_cost
    before = line.batch.qty_left
    after = before + line.counted - line.expected
    return value_of(after, line.batch.unit_cost) - value_of(before, line.batch.unit_cost)


def count_out(c: StockCount, full: bool = True) -> dict:
    counted = [line for line in c.lines if line.counted is not None]
    out = {
        "id": c.id, "number": c.number, "status": c.status, "scope": c.scope, "note": c.note,
        "shortageCost": c.shortage_cost, "surplusCost": c.surplus_cost, "createdAt": iso(c.created_at), "closedAt": iso(c.closed_at),
        "linesCount": len(c.lines), "countedCount": len(counted), "revision": c.revision,
    }  # fmt: skip
    if full:
        out["lines"] = [
            {
                "id": line.id, "productId": line.product_id, "product": line.product.name, "baseUnit": line.product.base_unit,
                "batchId": line.batch_id, "batchNo": line.batch.batch_no, "expiry": iso(line.batch.expiry),
                "expected": line.expected, "counted": line.counted,
                "diff": None if line.counted is None else line.counted - line.expected,
                "diffCost": _diff_cost(line),
                "current": line.batch.qty_left,
                "unitCost": line.batch.unit_cost,
                "scanFactors": {b.code: next((u.factor for u in line.product.units if u.id == b.unit_id), 1)
                                for b in line.product.barcodes},
                "code": line.product.code or "",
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
async def count_create(data: CountIn, session: Session, me: Me, request: Request):
    if await session.scalar(select(StockCount.id).where(StockCount.status == "open")):
        raise HTTPException(409, "Ochiq inventarizatsiya bor — avval uni yoping")
    stmt = select(Batch).join(Product).where(Batch.qty_left > 0, Product.is_active.is_(True))
    scope = "Hammasi"
    if data.category_id:
        stmt = stmt.where(Product.category_id == data.category_id)
        from app.models import Category

        cat = await session.get(Category, data.category_id)
        if not cat:
            raise HTTPException(404, "Kategoriya topilmadi")
        scope = cat.name
    batches = list(await session.scalars(stmt.order_by(Product.name, Batch.expiry)))
    c = StockCount(
        number=await store.next_number(session, "count", "I-", 4), scope=scope, note=data.note, user_id=me.id, lines=[]
    )
    for b in batches:
        c.lines.append(StockCountLine(batch_id=b.id, product_id=b.product_id, expected=b.qty_left))
    session.add(c)
    await session.flush()
    record(session, request, "count.create", c.number, {"scope": scope, "lines": len(c.lines)})
    await session.commit()
    return count_out(await session.get(StockCount, c.id, populate_existing=True))


@router.get("/counts/{cid}")
async def count_get(cid: int, session: Session):
    c = await session.get(StockCount, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    return count_out(c)


@router.patch("/counts/{cid}")
async def count_save(cid: int, data: CountLinesIn, session: Session, request: Request):
    c = await session.get(StockCount, cid)
    if not c or c.status != "open":
        raise HTTPException(409, "Inventarizatsiya ochiq emas")
    _check_revision(c, data.revision)
    by_id = {line.id: line for line in c.lines}
    if len({x.id for x in data.lines}) != len(data.lines) or any(x.id not in by_id for x in data.lines):
        raise HTTPException(422, "Inventarizatsiya qatori takrorlangan yoki topilmadi")
    changed = [(by_id[i.id], i.counted) for i in data.lines]
    left = dict(
        (
            await session.execute(
                select(Batch.id, Batch.qty_left).where(Batch.id.in_({line.batch_id for line, _ in changed}))
            )
        ).all()
    )
    for item in data.lines:
        line = by_id[item.id]
        # Oynadagi ma'lumotdan keyingi savdo soxta ortiqcha/kamomadga aylanmasin.
        # Avvalgi mijozlar qator ochilgandagi qoldiqni ko‘rsatadi.
        observed = item.current if item.current is not None else line.expected
        if item.counted is not None and left.get(line.batch_id) != observed:
            raise HTTPException(
                409,
                f"«{line.product.name}» №{line.batch_id} partiya qoldig‘i o‘zgardi. "
                "Saqlangan holatni qayta yuklang va partiyani qayta sanang.",
            )
    if changed:
        c.revision += 1
        record(session, request, "count.save", c.number,
               {"revision": c.revision, "rows": len(changed), "changed": [
                    {"batch": line.batch_id, "from": line.counted, "to": value, "expected": left.get(line.batch_id)}
                    for line, value in changed
               ]})
    for line, counted in changed:
        line.counted = counted
        # Sanash paytidagi tizim qoldig'i: inventarizatsiya boshlangandan keyin sotilgan/kelgan tovar
        # kamomad yoki ortiqcha bo'lib chiqmasin (yopishda faqat shu farq qo'llanadi)
        if counted is not None and line.batch_id in left:
            line.expected = left[line.batch_id]
    await session.commit()
    return count_out(c)


@router.post("/counts/{cid}/lines", status_code=201)
async def count_add_line(cid: int, data: CountAddIn, session: Session, request: Request):
    """Ro'yxatda yo'q tovarni qo'shish: tizimda qoldig'i 0, lekin javonda topildi (ortiqcha).
    Tovarning eng so'nggi partiyasi olinadi (tannarx shundan) — kirim qilinmagan tovarni sanab bo'lmaydi."""
    c = await session.get(StockCount, cid)
    if not c or c.status != "open":
        raise HTTPException(409, "Inventarizatsiya ochiq emas")
    _check_revision(c, data.revision)
    product = await session.get(Product, data.product_id)
    if not product:
        raise HTTPException(404, "Tovar topilmadi")
    have = {line.batch_id for line in c.lines if line.product_id == product.id}
    stmt = select(Batch).where(Batch.product_id == product.id, ops.valid_batch_source())
    if have:
        stmt = stmt.where(Batch.id.not_in(have))
    batch = await session.scalar(stmt.order_by(Batch.received_at.desc(), Batch.id.desc()).limit(1))
    if not batch:
        if have:
            raise HTTPException(409, f"«{product.name}» roʻyxatda bor")
        raise HTTPException(
            409, f"«{product.name}» hali omborga kirim qilinmagan — tannarxi nomaʼlum. Avval «Kirimlar» orqali qoʻshing"
        )
    c.revision += 1
    c.lines.append(StockCountLine(batch_id=batch.id, product_id=product.id, expected=batch.qty_left))
    await session.flush()
    record(session, request, "count.add", c.number, {"productId": product.id, "batchId": batch.id})
    await session.commit()
    return count_out(await session.get(StockCount, c.id, populate_existing=True))


@router.post("/counts/{cid}/close")
async def count_close(cid: int, session: Session, me: Me, request: Request, revision: int | None = None):
    c = await session.get(StockCount, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    _check_revision(c, revision)
    await ops.close_count(session, c, me)
    record(session, request, "count.close", c.number, {"shortage": c.shortage_cost, "surplus": c.surplus_cost})
    await session.commit()
    return count_out(c)


@router.post("/counts/{cid}/cancel")
async def count_cancel(cid: int, session: Session, request: Request, revision: int | None = None):
    c = await session.get(StockCount, cid)
    if not c or c.status != "open":
        raise HTTPException(409, "Inventarizatsiya ochiq emas")
    _check_revision(c, revision)
    c.status = "cancelled"
    record(session, request, "count.cancel", c.number)
    await session.commit()
    return count_out(c, full=False)
