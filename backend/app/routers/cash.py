"""Pul: kassa va bank qoldig'i, kirim-chiqim operatsiyalari, xarajat turlari."""

import hashlib
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import UUID4, Field
from sqlalchemy import case, func, or_, select

from app import acquiring, ops, xlsx
from app.audit import record
from app.cashflow import INTERNAL
from app.db import search
from app.deps import Me, Session, UserDep
from app.models import (
    CashMovement,
    Customer,
    Employee,
    ExpenseCategory,
    Purchase,
    Sale,
    SaleReturn,
    Shift,
    Supplier,
    User,
)
from app.schemas import Id, In, PayMethod, iso, period

MAX_EXPORT = 200_000  # Excel faylga eng ko'pi bilan shuncha qator

router = APIRouter(prefix="/api/cash", tags=["cash"], dependencies=[UserDep])

KIND_LABELS = {
    **ops.KINDS,
    "sale": "Sotuv",
    "refund": "Qaytarish",
    "purchase": "Kirim (xarid) to'lovi",
    "shift_diff": "Smena farqi",
    "asset": "Asosiy vosita xaridi",
    "asset_sale": "Asosiy vosita sotildi",
    "settle": "Yo'ldagi pul bankka o'tdi",
}
METHOD_LABELS = {"cash": "Naqd", "card": "Karta", "transfer": "O'tkazma (Click/Payme)", "bank": "Bank"}
TAX_LABELS = {
    "turnover": "Aylanmadan olinadigan soliq",
    "vat": "QQS",
    "profit": "Foyda solig'i",
    "pit": "JShDS",
    "social": "Ijtimoiy soliq",
    "property": "Mol-mulk solig'i",
    "land": "Yer solig'i",
    "other": "Boshqa",
    "dividend": "Dividend solig'i",
    "sole_social": "YaTT ijtimoiy solig'i",
    "inps": "INPS (jamg'arib boriladigan pensiya)",
}


class OperationIn(In):
    request_id: UUID4 | None = None
    evidence: str = Field(default="", max_length=120)
    kind: Literal[tuple(ops.KINDS)]  # type: ignore[valid-type]
    amount: int = Field(gt=0, le=1_000_000_000_000)
    method: PayMethod = "cash"
    category_id: Id | None = None
    customer_id: Id | None = None
    supplier_id: Id | None = None
    employee_id: Id | None = None
    tax_type: Literal[tuple(TAX_LABELS)] | None = None  # type: ignore[valid-type]
    account: Literal["1010", "1080"] | None = None
    note: str = Field(default="", max_length=300)
    vat: int = Field(default=0, ge=0, le=1_000_000_000_000)  # xarajat ichidagi QQS (hisob-faktura bo'yicha)


class SettleIn(In):
    method: Literal["card", "transfer"]
    expected_amount: int | None = Field(default=None, gt=0)
    received: int | None = Field(default=None, ge=0, le=1_000_000_000_000)  # bank ko'chirmasidagi summa
    note: str = Field(default="", max_length=300)


class CategoryIn(In):
    name: str = Field(min_length=1, max_length=80)
    account: Literal["9410", "9420", "9430"] = "9430"
    is_active: bool = True


async def balances(session) -> dict:
    rows = dict(
        (
            await session.execute(
                select(CashMovement.account, func.coalesce(func.sum(CashMovement.amount), 0)).group_by(
                    CashMovement.account
                )
            )
        ).all()
    )
    out = {k: int(rows.get(k, 0)) for k in ("cash", "bank", "transit")}
    by_method = dict(
        (
            await session.execute(
                select(CashMovement.method, func.coalesce(func.sum(CashMovement.amount), 0))
                .where(CashMovement.account == "transit")
                .group_by(CashMovement.method)
            )
        ).all()
    )
    out["transitCard"], out["transitTransfer"] = int(by_method.get("card", 0)), int(by_method.get("transfer", 0))
    out["cardFee"] = await acquiring.pending_fee(session, "card") if out["transitCard"] else 0
    out["transferFee"] = await acquiring.pending_fee(session, "transfer") if out["transitTransfer"] else 0
    return out


@router.get("/balances")
async def get_balances(session: Session, me: Me):
    shift = await ops.open_shift(session)
    in_drawer = None
    if shift:
        moved = await session.scalar(
            select(func.coalesce(func.sum(CashMovement.amount), 0)).where(
                CashMovement.shift_id == shift.id, CashMovement.account == "cash"
            )
        )
        in_drawer = shift.opening_cash + int(moved or 0)
    if me.role == "cashier":  # kassir faqat o'z kassa qutisini ko'radi: bank va umumiy pul — rahbariyat uchun
        return {"drawer": in_drawer}
    return {**await balances(session), "drawer": in_drawer}


@router.get("/operations")
async def operations(
    session: Session,
    me: Me,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    account: Literal["cash", "bank", "transit", ""] | None = None,
    q: str = Query("", max_length=120),
    kind: str | None = Query(None, max_length=30),
    category_id: int | None = Query(None, alias="categoryId"),
    direction: Literal["in", "out", ""] | None = None,
    page: int = Query(1, ge=1, le=1_000_000),
    size: int = Query(100, ge=1, le=1000),
    format: str = "json",
):
    start, end, d1, d2 = period(date_from, date_to, 30)
    stmt = select(CashMovement).where(CashMovement.created_at >= start, CashMovement.created_at < end)
    if direction == "in":
        stmt = stmt.where(CashMovement.amount > 0)
    elif direction == "out":
        stmt = stmt.where(CashMovement.amount < 0)
    if account:
        stmt = stmt.where(CashMovement.account == account)
    if kind:
        stmt = stmt.where(CashMovement.kind == kind)
    if category_id:
        stmt = stmt.where(CashMovement.category_id == category_id)
    if q.strip():
        term = q.strip()
        predicates = [
            search(CashMovement.note, term), search(CashMovement.evidence, term),
            CashMovement.supplier_id.in_(select(Supplier.id).where(search(Supplier.name, term))),
            CashMovement.customer_id.in_(select(Customer.id).where(search(Customer.name, term))),
            CashMovement.user_id.in_(select(User.id).where(or_(search(User.full_name, term), search(User.username, term)))),
            CashMovement.category_id.in_(select(ExpenseCategory.id).where(search(ExpenseCategory.name, term))),
        ]
        if term.lstrip("#").isdecimal() and len(term) < 17:
            predicates.append(CashMovement.id == int(term.lstrip("#")))
        stmt = stmt.where(or_(*predicates))
    if me.role == "cashier":
        shift = await ops.open_shift(session)
        stmt = stmt.where(CashMovement.shift_id == (shift.id if shift else -1))
    users = {u.id: u.full_name or u.username for u in await session.scalars(select(User))}
    customers = dict((await session.execute(select(Customer.id, Customer.name))).all())
    suppliers = dict((await session.execute(select(Supplier.id, Supplier.name))).all())
    employees = dict((await session.execute(select(Employee.id, Employee.full_name))).all())

    def out(m: CashMovement) -> dict:
        party = (
            customers.get(m.customer_id or 0) or suppliers.get(m.supplier_id or 0) or employees.get(m.employee_id or 0)
        )
        return {
            "id": m.id, "createdAt": iso(m.created_at), "account": m.account, "method": m.method, "methodLabel": METHOD_LABELS.get(m.method, m.method),
            "amount": m.amount, "kind": m.kind, "kindLabel": KIND_LABELS.get(m.kind, m.kind), "category": m.category.name if m.category else None,
            "evidence": m.evidence, "expenseVat": m.expense_vat,
            "party": party, "taxType": m.tax_type, "taxLabel": TAX_LABELS.get(m.tax_type or ""), "note": m.note,
            "refType": m.ref_type, "refId": m.ref_id, "user": users.get(m.user_id or 0), "shiftId": m.shift_id,
        }  # fmt: skip

    # Jami va soni — SQL da (barcha qatorlarni xotiraga yuklamasdan)
    sub = stmt.with_only_columns(CashMovement.amount, CashMovement.kind).subquery()
    internal = sub.c.kind.in_(INTERNAL)
    count, income, expense, transferred_in, transferred_out = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(case((sub.c.amount > 0, sub.c.amount), else_=0)), 0),
                func.coalesce(func.sum(case((sub.c.amount < 0, -sub.c.amount), else_=0)), 0),
                func.coalesce(func.sum(case((internal & (sub.c.amount > 0), sub.c.amount), else_=0)), 0),
                func.coalesce(func.sum(case((internal & (sub.c.amount < 0), -sub.c.amount), else_=0)), 0),
            )
        )
    ).one()
    income, expense = int(income), int(expense)
    # Ichki o'tkazmaning ikki tomoni teng qismi pul aylanishidir. Eski bank kirimlarida
    # ushlangan komissiya chiqimda qoladi. Hisob/yo'nalish kesimida har bir qator alohida.
    transfer = 0 if (account or direction or category_id or q.strip() or me.role == "cashier") else int(
        min(transferred_in, transferred_out)
    )
    if format == "xlsx":
        if count > MAX_EXPORT:
            raise HTTPException(422, f"Qatorlar juda ko'p ({count}) — davrni qisqartiring")
        all_rows = list(await session.scalars(stmt.order_by(CashMovement.id)))
        data = xlsx.workbook(
            "Pul harakati",
            ["Sana", "Hisob", "Usul", "Turi", "Xarajat turi", "Kontragent", "Kirim", "Chiqim", "Sabab", "Xodim", "Amal №", "Asos", "Manba", "Manba №", "Smena ID", "Xarajat QQS"],
            [
                [
                    o["createdAt"].replace("T", " "),
                    {"cash": "Kassa", "bank": "Bank", "transit": "Yo‘lda"}.get(o["account"], o["account"]),
                    o["methodLabel"],
                    o["kindLabel"],
                    o["category"] or "",
                    o["party"] or "",
                    max(o["amount"], 0),
                    max(-o["amount"], 0),
                    o["note"],
                    o["user"] or "",
                    o["id"], o["evidence"], o["refType"], o["refId"], o["shiftId"], o["expenseVat"],
                ]
                for o in map(out, all_rows)
            ],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
            totals=["Jami", "", "", "", "", "", income, expense],
        )
        return xlsx.response(data, f"pul-harakati-{d1}-{d2}.xlsx")
    page_rows = list(await session.scalars(stmt.order_by(CashMovement.id.desc()).offset((page - 1) * size).limit(size)))
    # Davr boshidagi va oxiridagi qoldiq: boshida + kirim − chiqim = oxirida (filtrsiz holatda tekshiriladi)
    opening_stmt = select(func.coalesce(func.sum(CashMovement.amount), 0)).where(CashMovement.created_at < start)
    if account:
        opening_stmt = opening_stmt.where(CashMovement.account == account)
    opening = (
        None
        if (kind or category_id or direction or q.strip() or me.role == "cashier")
        else int(await session.scalar(opening_stmt) or 0)
    )
    return {
        "total": count,
        "income": income,
        "internal": transfer,
        "externalIn": income - transfer,
        "externalOut": expense - transfer,
        "expense": expense,
        "opening": opening,
        "closing": None if opening is None else opening + income - expense,
        "items": [out(m) for m in page_rows],
    }


@router.get("/operations/{oid}")
async def operation_get(oid: int, session: Session, me: Me):
    """Bitta pul amalining to'liq tafsiloti: kim, qachon, qayerdan, kontragent, bog'liq hujjat, juft tomoni,
    shu amaldan keyingi qoldiq."""
    m = await session.get(CashMovement, oid)
    if not m:
        raise HTTPException(404, "Amal topilmadi")
    if me.role == "cashier":
        shift = await ops.open_shift(session)
        if not shift or m.shift_id != shift.id:
            raise HTTPException(404, "Amal topilmadi")
    user = await session.get(User, m.user_id) if m.user_id else None
    customer = await session.get(Customer, m.customer_id) if m.customer_id else None
    supplier = await session.get(Supplier, m.supplier_id) if m.supplier_id else None
    employee = await session.get(Employee, m.employee_id) if m.employee_id else None
    shift = await session.get(Shift, m.shift_id) if m.shift_id else None
    ref = None
    if m.ref_type == "sale" and m.ref_id and (x := await session.get(Sale, m.ref_id)):
        ref = {"type": "sale", "id": x.id, "label": f"Chek № {x.number}", "total": x.total}
    elif m.ref_type == "purchase" and m.ref_id and (x := await session.get(Purchase, m.ref_id)):
        ref = {"type": "purchase", "id": x.id, "label": f"Kirim {x.number}", "total": x.total}
    elif m.ref_type == "return" and m.ref_id and (x := await session.get(SaleReturn, m.ref_id)):
        ref = {"type": "return", "id": x.id, "label": f"Qaytarish {x.number}", "total": x.total}
    elif m.ref_type == "shift" and m.ref_id and (x := await session.get(Shift, m.ref_id)):
        ref = {"type": "shift", "id": x.id, "label": f"Smena #{x.number}", "total": None}
    elif m.ref_type:
        ref = {"type": m.ref_type, "id": m.ref_id, "label": m.ref_type, "total": None}
    pair = []
    if m.group_id:
        pair = [
            {
                "id": x.id,
                "account": x.account,
                "method": x.method,
                "methodLabel": METHOD_LABELS.get(x.method, x.method),
                "amount": x.amount,
                "note": x.note,
            }  # fmt: skip
            for x in await session.scalars(
                select(CashMovement).where(CashMovement.group_id == m.group_id, CashMovement.id != m.id)
            )
        ]
    after = await session.scalar(
        select(func.coalesce(func.sum(CashMovement.amount), 0)).where(
            CashMovement.account == m.account, CashMovement.id <= m.id
        )
    )
    show_balance = me.role != "cashier"
    return {
        "id": m.id,
        "createdAt": iso(m.created_at),
        "account": m.account,
        "accountLabel": {"cash": "Kassa (naqd)", "bank": "Bank hisobi", "transit": "Yoʻldagi pul (ekvayring)"}.get(
            m.account, m.account
        ),
        "method": m.method,
        "methodLabel": METHOD_LABELS.get(m.method, m.method),
        "amount": m.amount,
        "kind": m.kind,
        "kindLabel": KIND_LABELS.get(m.kind, m.kind),
        "category": m.category.name if m.category else None,
        "taxLabel": TAX_LABELS.get(m.tax_type or ""),
        "note": m.note,
        "user": (user.full_name or user.username) if user else None,
        "customer": {"id": customer.id, "name": customer.name, "phone": customer.phone, "debt": customer.debt}
        if customer
        else None,
        "supplier": {"id": supplier.id, "name": supplier.name, "phone": supplier.phone, "debt": supplier.debt}
        if supplier
        else None,
        "employee": {"id": employee.id, "name": employee.full_name} if employee else None,
        "shift": {"id": shift.id, "number": shift.number} if shift else None,
        "ref": ref,
        "pair": pair,
        "evidence": m.evidence,
        "expenseVat": m.expense_vat,
        "balanceBefore": int(after or 0) - m.amount if show_balance else None,
        "balanceAfter": int(after or 0) if show_balance else None,
    }


@router.post("/settle")
async def settle(data: SettleIn, session: Session, me: Me, request: Request):
    """Yo'ldagi pul bankka tushdi (bank ko'chirmasi bo'yicha). Summa berilmasa — sozlamadagi komissiya bilan."""
    if me.role not in ("owner", "manager", "accountant"):
        raise HTTPException(403, "Bankka o'tkazishni ega, menejer yoki buxgalter kiritadi")
    if data.expected_amount is not None and data.expected_amount != await ops.account_balance(session, "transit", data.method):
        raise HTTPException(409, "Yo‘ldagi summa o‘zgardi. Ma’lumotlarni yangilab, bank ko‘chirmasini qayta tekshiring")
    res = await ops.settle_transit(session, me, data.method, data.received, note=data.note)
    if not res["amount"]:
        raise HTTPException(409, "Yo'lda pul yo'q")
    record(session, request, "cash.settle", METHOD_LABELS[data.method], res)
    await session.commit()
    return {**res, "balances": await balances(session)}


@router.post("/operations", status_code=201)
async def create_operation(data: OperationIn, session: Session, me: Me, request: Request):
    # Yozuvlar yagona tranzaksiyada navbatga olinadi. Bir urinish takror
    # yuborilsa avvalgi kvitansiya qaytadi, qayta provodka yozilmaydi.
    request_id = str(data.request_id) if data.request_id else None
    fingerprint = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
    if request_id:
        previous = await session.scalar(
            select(CashMovement).where(CashMovement.group_id == request_id).order_by(CashMovement.id)
        )
        if previous:
            if previous.user_id != me.id or previous.request_hash != fingerprint:
                raise HTTPException(409, "Bu amal raqami oldin ishlatilgan. Operatsiyalar tarixini tekshiring")
            return {"ok": True, "groupId": request_id, "id": previous.id, "repeated": True,
                    "balances": await get_balances(session, me)}
    group = await ops.cash_operation(
        session, me, data.kind, data.amount, data.method, category_id=data.category_id, customer_id=data.customer_id,
        supplier_id=data.supplier_id, employee_id=data.employee_id, tax_type=data.tax_type, account=data.account, note=data.note,
        vat=data.vat, request_id=request_id,
    )  # fmt: skip
    await session.flush()
    moves = list(await session.scalars(
        select(CashMovement).where(CashMovement.group_id == group).order_by(CashMovement.id)
    ))
    if not moves:
        raise HTTPException(409, "Pul amali yozilmadi. Qoldiq o‘zgarmadi")
    for move in moves:
        move.evidence = data.evidence
        move.request_hash = fingerprint
        if data.kind == "expense":
            move.expense_vat = data.vat
    record(
        session,
        request,
        "cash.operation",
        KIND_LABELS.get(data.kind),
        {
            "amount": data.amount, "ids": [m.id for m in moves], "kind": data.kind,
            "evidence": data.evidence, "expenseVat": data.vat, "accounts": [m.account for m in moves],
            "method": data.method,
            "methodLabel": METHOD_LABELS.get(data.method, data.method),
            "note": data.note,
        },
    )
    await session.commit()
    return {"ok": True, "groupId": group, "id": moves[0].id, "repeated": False, "balances": await get_balances(session, me)}


@router.get("/categories")
async def categories(session: Session):
    rows = await session.scalars(
        select(ExpenseCategory).order_by(ExpenseCategory.is_active.desc(), ExpenseCategory.name)
    )
    return [{"id": c.id, "name": c.name, "account": c.account, "isActive": c.is_active} for c in rows]


async def _category_free(session, name: str, exclude: int = 0) -> None:
    if await session.scalar(
        select(ExpenseCategory.id).where(
            func.lower(ExpenseCategory.name) == name.lower(), ExpenseCategory.id != exclude
        )
    ):
        raise HTTPException(409, "Bunday xarajat turi bor")


@router.post("/categories", status_code=201)
async def category_create(data: CategoryIn, session: Session, request: Request):
    await _category_free(session, data.name)
    c = ExpenseCategory(name=data.name, account=data.account, is_active=data.is_active)
    session.add(c)
    record(session, request, "cash.category", data.name, {"account": data.account})
    await session.commit()
    return {"id": c.id, "name": c.name, "account": c.account, "isActive": c.is_active}


@router.patch("/categories/{cid}")
async def category_update(cid: int, data: CategoryIn, session: Session, request: Request):
    c = await session.get(ExpenseCategory, cid)
    if not c:
        raise HTTPException(404, "Topilmadi")
    await _category_free(session, data.name, c.id)
    if c.account != data.account and await session.scalar(
        select(CashMovement.id).where(CashMovement.category_id == cid).limit(1)
    ):
        raise HTTPException(409, "Bu turda xarajat yozilgan. Boshqa hisob uchun yangi tur yarating")
    before = {"name": c.name, "account": c.account, "isActive": c.is_active}
    c.name, c.account, c.is_active = data.name, data.account, data.is_active
    record(session, request, "cash.category", data.name, {"before": before})
    await session.commit()
    return {"id": c.id, "name": c.name, "account": c.account, "isActive": c.is_active}
