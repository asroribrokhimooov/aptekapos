"""Kirimlar (prixod): qoralama -> o'tkazish -> (kerak bo'lsa) bekor qilish."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, select

from app import ops, store
from app.audit import record
from app.deps import Me, Session, UserDep
from app.models import Product, Purchase, PurchaseLine, Supplier, SupplyOrder
from app.schemas import MAX_LINES, Day, Id, In, Money, Note, PayMethod, Price, Qty, iso, period

router = APIRouter(prefix="/api/purchases", tags=["purchases"], dependencies=[UserDep])


class LineIn(In):
    product_id: Id
    unit_id: Id
    qty: Qty
    cost: Price
    vat_rate: int = Field(default=0, ge=0, le=30)
    batch_no: str = Field(default="", max_length=60)
    expiry: Day | None = None
    sale_price: Price | None = None


class PurchaseIn(In):
    supplier_id: Id | None = None
    kind: Literal["purchase", "opening"] = "purchase"
    doc_number: str = Field(default="", max_length=60)
    doc_date: Day | None = None
    note: Note = ""
    lines: list[LineIn] = Field(default_factory=list, max_length=MAX_LINES)


ESF_STATUS = {"none": "ESF yo'q", "pending": "Kutilmoqda", "confirmed": "Tasdiqlangan", "rejected": "Rad etilgan"}


class EsfIn(In):
    esf_number: str = Field(default="", max_length=60)
    esf_date: Day | None = None
    esf_status: Literal["none", "pending", "confirmed", "rejected"] = "none"


class PostIn(In):
    paid_now: Money = 0
    pay_method: PayMethod = "cash"


def purchase_out(p: Purchase, full: bool = True) -> dict:
    out = {
        "id": p.id,
        "number": p.number,
        "kind": p.kind,
        "status": p.status,
        "supplierId": p.supplier_id,
        "supplier": p.supplier.name if p.supplier else None,
        "docNumber": p.doc_number,
        "docDate": iso(p.doc_date),
        "total": p.total if p.status != "draft" else sum(line.qty * line.cost for line in p.lines),
        "vatTotal": p.vat_total,
        "note": p.note,
        "linesCount": len(p.lines),
        "createdAt": iso(p.created_at),
        "postedAt": iso(p.posted_at),
        "esfNumber": p.esf_number or "",
        "esfDate": iso(p.esf_date),
        "esfStatus": p.esf_status or "none",
        "esfLabel": ESF_STATUS.get(p.esf_status or "none", ""),
    }
    if full:
        out["lines"] = [
            {
                "id": line.id,
                "productId": line.product_id,
                "product": line.product.name if line.product else "",
                "baseUnit": line.product.base_unit if line.product else "",
                "unitName": line.unit_name,
                "factor": line.factor,
                "qty": line.qty,
                "cost": line.cost,
                "vatRate": line.vat_rate,
                "total": line.qty * line.cost,
                "batchNo": line.batch_no,
                "expiry": iso(line.expiry),
                "salePrice": line.sale_price,
            }
            for line in p.lines
        ]
    return out


async def _lines(session, data: PurchaseIn) -> list[PurchaseLine]:
    if data.kind == "purchase" and data.supplier_id and not await session.get(Supplier, data.supplier_id):
        raise HTTPException(404, "Yetkazib beruvchi topilmadi")
    if sum(line.qty * line.cost for line in data.lines) > ops.MAX_MONEY:
        raise HTTPException(422, "Kirim jami ruxsat etilgan summadan oshdi")
    out = []
    for line in data.lines:
        product = await session.get(Product, line.product_id)
        if not product:
            raise HTTPException(404, "Tovar topilmadi")
        unit = next((u for u in product.units if u.id == line.unit_id), None)
        if not unit:
            raise HTTPException(422, f"«{product.name}»: birlik noto'g'ri")
        out.append(
            PurchaseLine(
                product_id=product.id, unit_name=unit.name, factor=unit.factor, qty=line.qty, cost=line.cost,
                vat_rate=line.vat_rate, total=line.qty * line.cost, batch_no=line.batch_no, expiry=line.expiry, sale_price=line.sale_price,
            )
        )  # fmt: skip
    return out


async def _get(session, pid: int) -> Purchase:
    p = await session.get(Purchase, pid, populate_existing=True)
    if not p:
        raise HTTPException(404, "Kirim topilmadi")
    return p


@router.get("")
async def purchases(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    supplier_id: int | None = Query(None, alias="supplierId"),
    status: str | None = Query(None, max_length=20),
    page: int = Query(1, ge=1, le=1_000_000),
    size: int = Query(50, ge=1, le=200),
    lines: bool = False,  # PDF/chek uchun: qatorlari bilan
):
    start, end, _, _ = period(date_from, date_to, 90)
    effective = func.coalesce(Purchase.posted_at, Purchase.created_at)
    stmt = select(Purchase).where(effective >= start, effective < end)
    if supplier_id:
        stmt = stmt.where(Purchase.supplier_id == supplier_id)
    if status:
        stmt = stmt.where(Purchase.status == status)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await session.scalars(stmt.order_by(effective.desc(), Purchase.id.desc()).offset((page - 1) * size).limit(size))
    return {"total": total, "items": [purchase_out(p, full=lines) for p in rows]}


@router.get("/{pid}")
async def purchase_get(pid: int, session: Session):
    return purchase_out(await _get(session, pid))


@router.post("", status_code=201)
async def purchase_create(data: PurchaseIn, session: Session, me: Me, request: Request):
    p = Purchase(
        number=await store.next_number(session, "purchase", "K-"),
        kind=data.kind,
        supplier_id=data.supplier_id if data.kind == "purchase" else None,
        doc_number=data.doc_number,
        doc_date=data.doc_date,
        note=data.note,
        user_id=me.id,
        lines=await _lines(session, data),
    )
    session.add(p)
    await session.flush()
    record(session, request, "purchase.create", p.number, {"lines": len(p.lines), "kind": p.kind})
    await session.commit()
    return purchase_out(await _get(session, p.id))


@router.put("/{pid}")
async def purchase_update(pid: int, data: PurchaseIn, session: Session, request: Request):
    p = await _get(session, pid)
    if p.status != "draft":
        raise HTTPException(409, "O'tkazilgan kirimni o'zgartirib bo'lmaydi")
    data.kind = p.kind  # turini o'zgartirib bo'lmaydi
    if p.supplier_id != data.supplier_id and await session.scalar(
        select(SupplyOrder.id).where(SupplyOrder.purchase_id == pid)
    ):
        raise HTTPException(409, "Buyurtmaga bog‘langan kirimda yetkazib beruvchini almashtirib bo‘lmaydi")
    p.supplier_id = data.supplier_id if p.kind == "purchase" else None
    p.doc_number, p.doc_date, p.note = data.doc_number, data.doc_date, data.note
    p.lines = await _lines(session, data)
    record(session, request, "purchase.update", p.number, {"lines": len(p.lines)})
    await session.commit()
    return purchase_out(await _get(session, pid))


@router.patch("/{pid}/esf")
async def purchase_esf(pid: int, data: EsfIn, session: Session, request: Request):
    """ESF (elektron hisob-faktura) raqami, sanasi va holati — kirim o'tkazilgandan keyin ham kiritiladi."""
    p = await _get(session, pid)
    if data.esf_status in ("pending", "confirmed") and not data.esf_number.strip():
        raise HTTPException(422, "ESF raqamini kiriting")
    p.esf_number, p.esf_date, p.esf_status = data.esf_number.strip(), data.esf_date, data.esf_status
    record(session, request, "purchase.esf", p.number, {"esf": p.esf_number, "status": p.esf_status})
    await session.commit()
    return purchase_out(await _get(session, pid))


@router.delete("/{pid}", status_code=204)
async def purchase_delete(pid: int, session: Session, request: Request):
    p = await _get(session, pid)
    if p.status != "draft":
        raise HTTPException(409, "Faqat qoralamani o'chirish mumkin")
    record(session, request, "purchase.delete", p.number)
    await session.delete(p)
    await session.commit()


@router.post("/{pid}/post")
async def purchase_post(pid: int, data: PostIn, session: Session, me: Me, request: Request):
    p = await _get(session, pid)
    await session.refresh(p, ["supplier"])
    await ops.post_purchase(session, p, me, paid_now=data.paid_now, pay_method=data.pay_method)
    paid = p.total if p.kind == "purchase" and not p.supplier_id else data.paid_now
    info = {"total": p.total, "paidNow": paid, "payMethod": data.pay_method}
    if getattr(p, "price_changes", None):
        info["changes"] = p.price_changes  # sotuv narxlari qanday o'zgargani
    record(session, request, "purchase.post", p.number, info)
    await session.commit()
    return purchase_out(await _get(session, pid))


@router.post("/{pid}/cancel")
async def purchase_cancel(pid: int, session: Session, me: Me, request: Request):
    p = await _get(session, pid)
    await ops.cancel_purchase(session, p, me)
    record(session, request, "purchase.cancel", p.number, {"total": p.total})
    await session.commit()
    return purchase_out(await _get(session, pid))
