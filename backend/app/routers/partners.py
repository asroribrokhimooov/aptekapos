"""Yetkazib beruvchilar va mijozlar (nasiya daftari)."""

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, or_, select

from app import ledger, store
from app.audit import record
from app.db import search, today
from app.deps import FINANCE, MANAGE, Me, Session, UserDep
from app.models import (
    CashMovement,
    Customer,
    JournalEntry,
    JournalLine,
    Purchase,
    Sale,
    SaleLine,
    SaleReturn,
    SaleReturnLine,
    Supplier,
    User,
    Writeoff,
)
from app.schemas import In, Money, Note, Phone, iso

router = APIRouter(prefix="/api", tags=["partners"], dependencies=[UserDep])


class SupplierIn(In):
    name: str = Field(min_length=1, max_length=160)
    phone: Phone = ""
    inn: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=300)
    note: Note = ""
    is_active: bool = True
    opening_debt: Money = 0  # faqat yaratishda: biz unga qarzmiz


class CustomerIn(In):
    name: str = Field(min_length=1, max_length=160)
    phone: Phone = ""
    address: str = Field(default="", max_length=300)
    animals: list[str] = Field(default_factory=list, max_length=30)
    note: Note = ""
    discount_pct: int = Field(default=0, ge=0, le=50)
    credit_limit: Money = 0
    is_active: bool = True
    opening_debt: Money = 0  # faqat yaratishda: eski daftardagi qarz


# Chegirma, qarz limiti va eski qarz — pulga ta'sir qiladi: kassir bularni o'zgartira olmaydi
MONEY_FIELDS = ("discount_pct", "credit_limit")


def _money_rights(me: User) -> bool:
    return me.role in MANAGE or me.role in FINANCE


async def _opening(session, ref_id: int, account: str) -> list[dict]:
    """Boshlang'ich (eski daftardagi) qarz yozuvi — qarz tarixining birinchi qatori."""
    rows = (
        await session.execute(
            select(JournalEntry.date, JournalLine.debit - JournalLine.credit)
            .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
            .where(JournalEntry.ref_type == "opening", JournalEntry.ref_id == ref_id, JournalLine.account == account)
        )
    ).all()
    return [{"date": iso(d), "type": "opening", "label": "Boshlang'ich qarz", "amount": int(a)} for d, a in rows]


def supplier_out(s: Supplier) -> dict:
    return {
        "id": s.id, "name": s.name, "phone": s.phone, "inn": s.inn, "address": s.address, "note": s.note,
        "debt": s.debt, "isActive": s.is_active, "createdAt": iso(s.created_at),
    }  # fmt: skip


def customer_out(c: Customer, overdue_days: int = 30) -> dict:
    days = (today() - c.debt_since).days if c.debt_since and c.debt > 0 else None
    return {
        "id": c.id, "name": c.name, "phone": c.phone, "address": c.address, "animals": c.animals or [], "note": c.note,
        "discountPct": c.discount_pct, "creditLimit": c.credit_limit, "debt": c.debt, "debtSince": iso(c.debt_since),
        # Muddati o'tgan: ro'yxat filtri (overdue=true) bilan bir xil — "N kun va undan ko'p"
        "debtDays": days, "overdue": bool(days is not None and days >= overdue_days), "isActive": c.is_active,
        "createdAt": iso(c.created_at),
    }  # fmt: skip


# ---------------------------------------------------------------- Yetkazib beruvchilar


async def _unique_supplier(session, data: SupplierIn, exclude: int = 0):
    # STIR bir xil bo'lsa boshqa nom bilan ikkinchi qarz daftari ochilmasin.
    if data.inn:
        duplicate = func.replace(func.lower(Supplier.inn), " ", "") == data.inn.replace(" ", "").lower()
    else:
        duplicate = (func.lower(Supplier.name) == data.name.lower()) & (Supplier.inn == "")
    if await session.scalar(select(Supplier.id).where(duplicate, Supplier.id != exclude)):
        raise HTTPException(409, "Bunday yetkazib beruvchi bor. Avval nomi va STIRni tekshiring")


@router.get("/suppliers")
async def suppliers(session: Session, q: str | None = Query(None, max_length=100), debt: bool = False):
    stmt = select(Supplier)
    if q and q.strip():
        stmt = stmt.where(or_(search(Supplier.name, q), search(Supplier.phone, q), search(Supplier.inn, q)))
    if debt:
        stmt = stmt.where(Supplier.debt != 0)
    rows = await session.scalars(stmt.order_by(Supplier.is_active.desc(), Supplier.name))
    return [supplier_out(s) for s in rows]


@router.post("/suppliers", status_code=201)
async def supplier_create(data: SupplierIn, session: Session, me: Me, request: Request):
    await _unique_supplier(session, data)
    s = Supplier(**data.model_dump(exclude={"opening_debt"}))
    session.add(s)
    await session.flush()
    if data.opening_debt:
        s.debt = data.opening_debt
        await ledger.post(
            session,
            "opening",
            s.id,
            f"Boshlang'ich qarz: {s.name}",
            [("8710", data.opening_debt, 0), ("6010", 0, data.opening_debt)],
            user_id=me.id,
        )
    record(session, request, "supplier.create", s.name, {"openingDebt": data.opening_debt or None})
    await session.commit()
    return supplier_out(s)


@router.patch("/suppliers/{sid}")
async def supplier_update(sid: int, data: SupplierIn, session: Session, request: Request):
    s = await session.get(Supplier, sid)
    if not s:
        raise HTTPException(404, "Topilmadi")
    if data.opening_debt:
        raise HTTPException(422, "Boshlang‘ich qarz faqat yangi yetkazib beruvchida kiritiladi")
    if data.inn != s.inn or data.name != s.name:
        await _unique_supplier(session, data, s.id)
    changes = {}
    for k, v in data.model_dump(exclude={"opening_debt"}).items():
        if getattr(s, k) != v:
            changes[k] = {"from": getattr(s, k), "to": v}
            setattr(s, k, v)
    if changes:
        record(session, request, "supplier.update", s.name, {"changes": changes})
    await session.commit()
    return supplier_out(s)


@router.get("/suppliers/{sid}")
async def supplier_get(sid: int, session: Session):
    s = await session.get(Supplier, sid)
    if not s:
        raise HTTPException(404, "Topilmadi")
    # Faqat kerakli ustunlar olinadi. Ro'yxatni kesish solishtirma dalolatnoma qoldig'ini buzadi.
    purchases = (await session.execute(
        select(Purchase.id, Purchase.posted_at, Purchase.number, Purchase.doc_number,
               Purchase.total, Purchase.status).where(Purchase.supplier_id == sid, Purchase.status != "draft")
        .order_by(Purchase.id)
    )).all()
    payments = (await session.execute(
        select(CashMovement.id, CashMovement.created_at, CashMovement.note, CashMovement.amount,
               CashMovement.method, CashMovement.evidence).where(CashMovement.supplier_id == sid)
        .order_by(CashMovement.id)
    )).all()
    returned = (await session.execute(
        select(Writeoff.id, Writeoff.number, Writeoff.created_at, func.sum(JournalLine.debit - JournalLine.credit))
        .join(JournalEntry, (JournalEntry.ref_type == "writeoff") & (JournalEntry.ref_id == Writeoff.id))
        .join(JournalLine, (JournalLine.entry_id == JournalEntry.id) & (JournalLine.account.in_(("6010", "4310"))))
        .where(Writeoff.supplier_id == sid)
        .group_by(Writeoff.id, Writeoff.number, Writeoff.created_at)
        .order_by(Writeoff.id)
    )).all()
    history = [{**x, "amount": -x["amount"]} for x in await _opening(session, sid, "6010")]
    cancelled = dict((await session.execute(
        select(Purchase.id, func.max(JournalEntry.date)).join(
            JournalEntry, (JournalEntry.ref_type == "purchase") & (JournalEntry.ref_id == Purchase.id)
        ).where(Purchase.supplier_id == sid, Purchase.status == "cancelled").group_by(Purchase.id)
    )).all())
    for p in purchases:
        history.append({"date": iso(p.posted_at), "type": "purchase",
                        "label": f"Kirim {p.number}" + (f" · {p.doc_number}" if p.doc_number else ""),
                        "amount": p.total, "ref": p.id})
    history.extend(
        {"date": iso(m.created_at), "type": "payment", "ref": m.id,
         "label": f"№ {m.id} · " + (m.note or "To‘lov") + (f" · {m.evidence}" if m.evidence else ""),
         "amount": m.amount, "method": m.method}
        for m in payments
    )
    history.extend(
        {"date": iso(at), "type": "return", "label": f"Qaytarildi {number}", "amount": -int(amount), "ref": wid}
        for wid, number, at, amount in returned if amount
    )
    history.extend(
        {"date": iso(cancelled.get(p.id) or p.posted_at), "type": "cancel",
         "label": f"Kirim bekor qilindi {p.number}", "amount": -p.total, "ref": p.id}
        for p in purchases if p.status == "cancelled"
    )
    history.sort(key=lambda row: row["date"] or "")
    running = 0
    totals = {"opening": 0, "purchase": 0, "cancel": 0, "payment": 0, "return": 0}
    for row in history:
        running += row["amount"]
        totals[row["type"]] += row["amount"]
        row["balance"] = running
    history.reverse()
    return {**supplier_out(s), "history": history, "totals": totals, "difference": s.debt - running}


# ---------------------------------------------------------------- Mijozlar


@router.get("/customers")
async def customers(
    session: Session,
    q: str | None = Query(None, max_length=100),
    debt: bool = False,
    overdue: bool = False,
    active: bool = False,  # kassada: faqat faol mijozlar
    page: int = Query(1, ge=1, le=1_000_000),
    size: int = Query(50, ge=1, le=500),
):
    cfg = await store.get(session, "customers")
    stmt = select(Customer)
    if q and q.strip():
        stmt = stmt.where(or_(search(Customer.name, q), search(Customer.phone, q), search(Customer.address, q)))
    if active:
        stmt = stmt.where(Customer.is_active.is_(True))
    if debt or overdue:
        stmt = stmt.where(Customer.debt > 0)
    if overdue:
        stmt = stmt.where(Customer.debt_since <= today() - timedelta(days=int(cfg["overdueDays"])))
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    debt_total = await session.scalar(select(func.coalesce(func.sum(Customer.debt), 0)).where(Customer.debt > 0))
    rows = await session.scalars(
        stmt.order_by(Customer.debt.desc() if debt or overdue else Customer.name).offset((page - 1) * size).limit(size)
    )
    return {"total": total, "debtTotal": debt_total, "items": [customer_out(c, int(cfg["overdueDays"])) for c in rows]}


@router.post("/customers", status_code=201)
async def customer_create(data: CustomerIn, session: Session, me: Me, request: Request):
    if data.phone and await session.scalar(select(Customer.id).where(Customer.phone == data.phone)):
        raise HTTPException(409, "Bu telefon raqamli mijoz bor")
    if not _money_rights(me) and (data.discount_pct or data.credit_limit or data.opening_debt):
        raise HTTPException(403, "Chegirma, qarz limiti va eski qarzni faqat ega, menejer yoki buxgalter belgilaydi")
    c = Customer(**data.model_dump(exclude={"opening_debt"}))
    session.add(c)
    await session.flush()
    if data.opening_debt:
        c.debt, c.debt_since = data.opening_debt, today()
        await ledger.post(
            session,
            "opening",
            c.id,
            f"Boshlang'ich qarz: {c.name}",
            [("4010", data.opening_debt, 0), ("8710", 0, data.opening_debt)],
            user_id=me.id,
        )
    record(session, request, "customer.create", c.name, {"openingDebt": data.opening_debt or None})
    await session.commit()
    return customer_out(c, int((await store.get(session, "customers"))["overdueDays"]))


@router.patch("/customers/{cid}")
async def customer_update(cid: int, data: CustomerIn, session: Session, me: Me, request: Request):
    c = await session.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    if data.phone and data.phone != c.phone:
        if await session.scalar(select(Customer.id).where(Customer.phone == data.phone, Customer.id != c.id)):
            raise HTTPException(409, "Bu telefon raqamli mijoz bor")
    values = data.model_dump(exclude={"opening_debt"})
    if not _money_rights(me):
        if any(values[k] != getattr(c, k) for k in MONEY_FIELDS):
            raise HTTPException(403, "Chegirma va qarz limitini faqat ega, menejer yoki buxgalter o'zgartiradi")
    changes = {}
    for k, v in values.items():
        if getattr(c, k) != v:
            changes[k] = {"from": getattr(c, k), "to": v}
            setattr(c, k, v)
    if changes:
        record(session, request, "customer.update", c.name, {"changes": changes})
    await session.commit()
    return customer_out(c, int((await store.get(session, "customers"))["overdueDays"]))


@router.get("/customers/{cid}")
async def customer_get(cid: int, session: Session):
    c = await session.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    # To‘liq tarix, lekin har bir chek uchun partiyalar va tovarlarni ORM orqali yuklamaymiz.
    sales = (await session.execute(
        select(Sale.id, Sale.number, Sale.created_at, Sale.total, Sale.returned_total, Sale.paid_credit, Sale.status)
        .where(Sale.customer_id == cid)
        .order_by(Sale.id.desc())
    )).all()
    # Qaytarishning nasiyadan ayirilgan qismi (qolgani pul bilan qaytgan — qarzga ta'sir qilmaydi)
    returns = (await session.execute(
        select(SaleReturn.sale_id, SaleReturn.created_at, SaleReturn.number, SaleReturn.paid_credit)
        .join(Sale)
        .where(Sale.customer_id == cid, SaleReturn.paid_credit > 0)
    )).all()
    credit_back: dict[int, int] = {}
    for r in returns:
        credit_back[r.sale_id] = credit_back.get(r.sale_id, 0) + r.paid_credit
    payments = await session.execute(
        select(CashMovement.created_at, CashMovement.amount, CashMovement.method)
        .where(CashMovement.customer_id == cid, CashMovement.kind == "customer_payment")
    )
    writeoffs = await session.execute(
        select(JournalEntry.date, JournalLine.credit - JournalLine.debit)
        .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
        .where(JournalEntry.ref_type == "baddebt", JournalEntry.ref_id == cid, JournalLine.account == "4010")
    )
    debt_history = (
        [
            {
                "date": iso(s.created_at),
                "type": "credit",
                "label": f"Nasiya, chek {s.number}",
                "amount": s.paid_credit,
                "ref": s.id,
            }
            for s in sales
            if s.paid_credit
        ]
        + [
            {"date": iso(r.created_at), "type": "return", "label": f"Qaytarish {r.number}", "amount": -r.paid_credit}
            for r in returns
        ]
        + await _opening(session, cid, "4010")
        + [
            {"date": iso(d), "type": "writeoff", "label": "Umidsiz qarz hisobdan chiqarildi", "amount": -amount}
            for d, amount in writeoffs
        ]
        + [
            {"date": iso(m.created_at), "type": "payment", "label": "To'lov", "amount": -m.amount, "method": m.method}
            for m in payments
        ]
    )
    debt_history.sort(key=lambda x: x["date"] or "", reverse=True)
    # Har qatorga bir nechta qaytarish tegishli bo‘lishi mumkin. Saqlangan summalardan foydalanamiz.
    returned = (
        select(func.sum(SaleReturnLine.total))
        .where(SaleReturnLine.line_id == SaleLine.id)
        .correlate(SaleLine)
        .scalar_subquery()
    )
    products: dict[tuple[int, str], dict] = {}
    lines = await session.execute(
        select(SaleLine.product_id, SaleLine.name, SaleLine.unit_name, Sale.created_at,
               SaleLine.qty - SaleLine.returned_qty, SaleLine.total - func.coalesce(returned, 0))
        .join(Sale, Sale.id == SaleLine.sale_id)
        .where(Sale.customer_id == cid, SaleLine.qty > SaleLine.returned_qty)
        .order_by(Sale.created_at.desc(), SaleLine.id.desc())
    )
    for pid, name, unit, created_at, qty, total in lines:
        row = products.setdefault(
            (pid, unit), {"productId": pid, "name": name, "qty": 0, "unit": unit, "last": iso(created_at), "total": 0}
        )
        row["qty"] += qty
        row["total"] += total
    cfg = await store.get(session, "customers")
    return {
        **customer_out(c, int(cfg["overdueDays"])),
        "purchasesTotal": sum(s.total - s.returned_total for s in sales),
        "purchasesCount": len(sales),
        "sales": [
            {
                "id": s.id,
                "number": s.number,
                "createdAt": iso(s.created_at),
                "total": s.total,
                "returnedTotal": s.returned_total,
                "netTotal": s.total - s.returned_total,
                "credit": s.paid_credit,
                "netCredit": s.paid_credit - credit_back.get(s.id, 0),
                "status": s.status,
            }
            for s in sales
        ],
        "debtHistory": debt_history,
        "favorites": sorted(products.values(), key=lambda x: -x["total"])[:15],
    }
