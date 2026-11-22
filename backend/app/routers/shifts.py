"""Smenalar: ochish, yopish, X/Z-hisobot."""

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, select

from app import notify, ops, store
from app.audit import record
from app.db import now
from app.deps import Me, Session, UserDep
from app.models import CashMovement, Sale, SaleReturn, Shift
from app.schemas import In, iso

router = APIRouter(prefix="/api/shifts", tags=["shifts"], dependencies=[UserDep])


class OpenIn(In):
    opening_cash: int = Field(default=0, ge=0)
    note: str = ""


class CloseIn(In):
    counted_cash: int = Field(ge=0)
    note: str = ""


async def report(session, shift: Shift) -> dict:
    sales = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(Sale.total), 0),
                func.coalesce(func.sum(Sale.paid_cash), 0),
                func.coalesce(func.sum(Sale.paid_card), 0),
                func.coalesce(func.sum(Sale.paid_transfer), 0),
                func.coalesce(func.sum(Sale.paid_credit), 0),
                func.coalesce(func.sum(Sale.discount), 0),
                func.coalesce(func.sum(Sale.cost_total), 0),
                func.coalesce(func.sum(Sale.vat_total), 0),
            ).where(Sale.shift_id == shift.id)
        )
    ).one()
    rets = (
        await session.execute(
            select(
                SaleReturn.method,
                func.count(),
                func.coalesce(func.sum(SaleReturn.total), 0),
                func.coalesce(func.sum(SaleReturn.cost_total), 0),
            )
            .where(SaleReturn.shift_id == shift.id)
            .group_by(SaleReturn.method)
        )
    ).all()
    moves = (
        await session.execute(
            select(CashMovement.kind, func.coalesce(func.sum(CashMovement.amount), 0))
            .where(CashMovement.shift_id == shift.id, CashMovement.account == "cash")
            .group_by(CashMovement.kind)
        )
    ).all()
    cash_by_kind = {k: int(v) for k, v in moves}
    expected = shift.opening_cash + sum(cash_by_kind.values())
    returns_total = sum(int(r[2]) for r in rets)
    return {
        "salesCount": sales[0],
        "salesTotal": int(sales[1]),
        "cash": int(sales[2]),
        "card": int(sales[3]),
        "transfer": int(sales[4]),
        "credit": int(sales[5]),
        "discount": int(sales[6]),
        "cost": int(sales[7]),
        "vat": int(sales[8]),
        "returns": {r[0]: {"count": r[1], "total": int(r[2])} for r in rets},
        "returnsTotal": returns_total,
        "net": int(sales[1]) - returns_total,
        "grossProfit": int(sales[1]) - returns_total - (int(sales[7]) - sum(int(r[3]) for r in rets)),
        "cashMoves": [
            {
                "kind": k,
                "label": ops.KINDS.get(
                    k,
                    {"sale": "Sotuv (naqd)", "refund": "Qaytarish (naqd)", "purchase": "Kirim uchun to'lov"}.get(k, k),
                ),
                "amount": v,
            }
            for k, v in cash_by_kind.items()
        ],
        "expectedCash": expected,
    }


def shift_out(s: Shift) -> dict:
    return {
        "id": s.id,
        "number": s.number,
        "status": s.status,
        "cashier": (s.user.full_name or s.user.username) if s.user else None,
        "openedAt": iso(s.opened_at),
        "closedAt": iso(s.closed_at),
        "openingCash": s.opening_cash,
        "expectedCash": s.expected_cash,
        "countedCash": s.counted_cash,
        "difference": s.difference,
        "note": s.note,
    }


@router.get("/current")
async def current(session: Session):
    s = await ops.open_shift(session)
    if not s:
        return None
    return {**shift_out(s), "report": await report(session, s)}


@router.post("/open", status_code=201)
async def open_shift(data: OpenIn, session: Session, me: Me, request: Request):
    if await ops.open_shift(session):
        raise HTTPException(409, "Smena allaqachon ochiq")
    last = await session.scalar(select(Shift).where(Shift.status == "closed").order_by(Shift.id.desc()).limit(1))
    s = Shift(
        number=await store.next_int(session, "shift"), user_id=me.id, opening_cash=data.opening_cash, note=data.note
    )
    session.add(s)
    await session.flush()
    record(
        session,
        request,
        "shift.open",
        f"Smena #{s.number}",
        {"openingCash": data.opening_cash, "previousCounted": last.counted_cash if last else None},
    )
    await session.commit()
    s = await session.get(Shift, s.id, populate_existing=True)
    return {**shift_out(s), "report": await report(session, s)}


@router.post("/close")
async def close_shift(data: CloseIn, session: Session, me: Me, request: Request):
    s = await ops.open_shift(session)
    if not s:
        raise HTTPException(409, "Ochiq smena yo'q")
    rep = await report(session, s)
    s.expected_cash = rep["expectedCash"]
    s.counted_cash = data.counted_cash
    s.difference = data.counted_cash - rep["expectedCash"]
    s.status, s.closed_at, s.closed_by = "closed", now(), me.id
    if data.note:
        s.note = (s.note + "\n" + data.note).strip()
    record(
        session,
        request,
        "shift.close",
        f"Smena #{s.number}",
        {"expected": s.expected_cash, "counted": s.counted_cash, "difference": s.difference},
    )
    await session.commit()
    cfg = await store.get(session, "notify")
    diff = s.difference or 0
    lines = [
        f"<b>🔒 Smena #{s.number} yopildi</b>",
        f"Kassir: {me.full_name or me.username}",
        f"Savdo: {notify.money(rep['salesTotal'])} ({rep['salesCount']} chek)",
        f"Naqd: {notify.money(rep['cash'])} · Karta: {notify.money(rep['card'])}",
        f"O'tkazma: {notify.money(rep['transfer'])} · Nasiya: {notify.money(rep['credit'])}",
        f"Qaytarish: {notify.money(rep['returnsTotal'])}",
        f"Kassada bo'lishi kerak: {notify.money(s.expected_cash)}",
        f"Sanalgan: {notify.money(s.counted_cash)}",
    ]
    if diff:
        lines.append(f"{'⚠️ Kamomad' if diff < 0 else 'Ortiqcha'}: {notify.money(abs(diff))}")
    if cfg["onShiftDiff"] or not diff:
        notify.send("\n".join(lines))
    return {**shift_out(s), "report": rep}


@router.get("")
async def shifts(session: Session, page: int = Query(1, ge=1), size: int = Query(30, ge=1, le=200)):
    total = await session.scalar(select(func.count()).select_from(Shift))
    rows = list(await session.scalars(select(Shift).order_by(Shift.id.desc()).offset((page - 1) * size).limit(size)))
    totals = dict(
        (
            await session.execute(
                select(Sale.shift_id, func.sum(Sale.total - Sale.returned_total))
                .where(Sale.shift_id.in_([s.id for s in rows]))
                .group_by(Sale.shift_id)
            )
        ).all()
    )
    return {"total": total, "items": [{**shift_out(s), "salesNet": int(totals.get(s.id) or 0)} for s in rows]}


@router.get("/{sid}")
async def shift_get(sid: int, session: Session):
    s = await session.get(Shift, sid)
    if not s:
        raise HTTPException(404, "Smena topilmadi")
    return {**shift_out(s), "report": await report(session, s)}
