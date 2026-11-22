"""Yetkazib beruvchilar va mijozlar (nasiya daftari)."""

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, or_, select

from app import ledger, store
from app.audit import record
from app.db import today
from app.deps import Me, Session, UserDep
from app.models import CashMovement, Customer, Purchase, Sale, SaleReturn, Supplier
from app.schemas import In, iso

router = APIRouter(prefix="/api", tags=["partners"], dependencies=[UserDep])


class SupplierIn(In):
    name: str = Field(min_length=1, max_length=160)
    phone: str = ""
    inn: str = ""
    address: str = ""
    note: str = ""
    is_active: bool = True
    opening_debt: int = 0  # faqat yaratishda: biz unga qarzmiz


class CustomerIn(In):
    name: str = Field(min_length=1, max_length=160)
    phone: str = ""
    address: str = ""
    animals: list[str] = Field(default_factory=list)
    note: str = ""
    discount_pct: int = Field(default=0, ge=0, le=50)
    credit_limit: int = Field(default=0, ge=0)
    is_active: bool = True
    opening_debt: int = Field(default=0, ge=0)  # faqat yaratishda: eski daftardagi qarz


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
        "debtDays": days, "overdue": bool(days is not None and days > overdue_days), "isActive": c.is_active,
        "createdAt": iso(c.created_at),
    }  # fmt: skip


# ---------------------------------------------------------------- Yetkazib beruvchilar


@router.get("/suppliers")
async def suppliers(session: Session, q: str | None = None, debt: bool = False):
    stmt = select(Supplier)
    if q:
        stmt = stmt.where(
            or_(Supplier.name.ilike(f"%{q}%"), Supplier.phone.ilike(f"%{q}%"), Supplier.inn.ilike(f"%{q}%"))
        )
    if debt:
        stmt = stmt.where(Supplier.debt != 0)
    rows = await session.scalars(stmt.order_by(Supplier.is_active.desc(), Supplier.name))
    return [supplier_out(s) for s in rows]


@router.post("/suppliers", status_code=201)
async def supplier_create(data: SupplierIn, session: Session, me: Me):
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
    await session.commit()
    return supplier_out(s)


@router.patch("/suppliers/{sid}")
async def supplier_update(sid: int, data: SupplierIn, session: Session):
    s = await session.get(Supplier, sid)
    if not s:
        raise HTTPException(404, "Topilmadi")
    for k, v in data.model_dump(exclude={"opening_debt"}).items():
        setattr(s, k, v)
    await session.commit()
    return supplier_out(s)


@router.get("/suppliers/{sid}")
async def supplier_get(sid: int, session: Session):
    s = await session.get(Supplier, sid)
    if not s:
        raise HTTPException(404, "Topilmadi")
    purchases = await session.scalars(
        select(Purchase)
        .where(Purchase.supplier_id == sid, Purchase.status != "draft")
        .order_by(Purchase.id.desc())
        .limit(200)
    )
    payments = await session.scalars(
        select(CashMovement).where(CashMovement.supplier_id == sid).order_by(CashMovement.id.desc()).limit(200)
    )
    history = [
        {
            "date": iso(p.posted_at or p.created_at),
            "type": "purchase",
            "label": f"Kirim {p.number}" + (" (bekor)" if p.status == "cancelled" else ""),
            "amount": p.total if p.status == "posted" else 0,
            "ref": p.id,
        }
        for p in purchases
    ] + [
        {
            "date": iso(m.created_at),
            "type": "payment",
            "label": m.note or "To'lov",
            "amount": m.amount,
            "method": m.method,
        }
        for m in payments
    ]
    history.sort(key=lambda x: x["date"] or "", reverse=True)
    return {**supplier_out(s), "history": history}


# ---------------------------------------------------------------- Mijozlar


@router.get("/customers")
async def customers(
    session: Session,
    q: str | None = None,
    debt: bool = False,
    overdue: bool = False,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=500),
):
    cfg = await store.get(session, "customers")
    stmt = select(Customer)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Customer.name.ilike(like), Customer.phone.ilike(like), Customer.address.ilike(like)))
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
        record(session, request, "cash.operation", c.name, {"openingDebt": data.opening_debt})
    await session.commit()
    return customer_out(c)


@router.patch("/customers/{cid}")
async def customer_update(cid: int, data: CustomerIn, session: Session):
    c = await session.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    for k, v in data.model_dump(exclude={"opening_debt"}).items():
        setattr(c, k, v)
    await session.commit()
    return customer_out(c)


@router.get("/customers/{cid}")
async def customer_get(cid: int, session: Session):
    c = await session.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    sales = list(await session.scalars(select(Sale).where(Sale.customer_id == cid).order_by(Sale.id.desc()).limit(200)))
    returns = await session.scalars(
        select(SaleReturn).join(Sale).where(Sale.customer_id == cid, SaleReturn.method == "credit")
    )
    payments = await session.scalars(
        select(CashMovement).where(CashMovement.customer_id == cid).order_by(CashMovement.id.desc()).limit(200)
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
            {"date": iso(r.created_at), "type": "return", "label": f"Qaytarish {r.number}", "amount": -r.total}
            for r in returns
        ]
        + [
            {"date": iso(m.created_at), "type": "payment", "label": "To'lov", "amount": -m.amount, "method": m.method}
            for m in payments
        ]
    )
    debt_history.sort(key=lambda x: x["date"] or "", reverse=True)
    products: dict[str, dict] = {}
    for s in sales:
        for line in s.lines:
            row = products.setdefault(
                line.name, {"name": line.name, "qty": 0, "unit": line.unit_name, "last": iso(s.created_at), "total": 0}
            )
            row["qty"] += line.qty
            row["total"] += line.total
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
                "credit": s.paid_credit,
                "status": s.status,
            }
            for s in sales[:50]
        ],
        "debtHistory": debt_history,
        "favorites": sorted(products.values(), key=lambda x: -x["total"])[:15],
    }
