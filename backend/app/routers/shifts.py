"""Smenalar: ochish, yopish, X/Z-hisobot."""

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, select

from app import notify, ops, store
from app.audit import record
from app.db import now
from app.deps import Me, Session, UserDep
from app.models import CashMovement, Sale, SaleLine, SaleReturn, SaleReturnLine, Shift
from app.schemas import In, iso

router = APIRouter(prefix="/api/shifts", tags=["shifts"], dependencies=[UserDep])


class OpenIn(In):
    opening_cash: int = Field(default=0, ge=0)
    note: str = ""


class CloseIn(In):
    counted_cash: int = Field(ge=0)
    note: str = ""


async def shift_products(session, shift_id: int) -> list[dict]:
    """Smenada sotilgan tovarlar: tovar va birlik bo'yicha miqdor, summa, qaytarilgani ayirilgan holda."""
    rows: dict[tuple[int, str], dict] = {}
    sold = await session.execute(
        select(SaleLine.product_id, SaleLine.name, SaleLine.unit_name, SaleLine.qty, SaleLine.total, SaleLine.cost)
        .join(Sale)
        .where(Sale.shift_id == shift_id)
    )
    for pid, name, unit, qty, total, cost in sold.all():
        r = rows.setdefault(
            (pid, unit),
            {
                "productId": pid,
                "name": name,
                "unit": unit,
                "qty": 0,
                "total": 0,
                "cost": 0,
                "returnedQty": 0,
                "returned": 0,
                "receipts": 0,
            },
        )
        r["qty"] += qty
        r["total"] += total
        r["cost"] += cost
        r["receipts"] += 1
    rets = await session.execute(
        select(
            SaleLine.product_id,
            SaleLine.name,
            SaleLine.unit_name,
            SaleReturnLine.qty,
            SaleReturnLine.total,
            SaleReturnLine.cost,
        )
        .join(SaleLine, SaleLine.id == SaleReturnLine.line_id)
        .join(SaleReturn, SaleReturn.id == SaleReturnLine.return_id)
        .where(SaleReturn.shift_id == shift_id)
    )
    for pid, name, unit, qty, total, cost in rets.all():
        r = rows.setdefault(
            (pid, unit),
            {
                "productId": pid,
                "name": name,
                "unit": unit,
                "qty": 0,
                "total": 0,
                "cost": 0,
                "returnedQty": 0,
                "returned": 0,
                "receipts": 0,
            },
        )
        r["returnedQty"] += qty
        r["returned"] += total
        r["cost"] -= cost
    out = []
    for r in rows.values():
        net = r["total"] - r["returned"]
        out.append({**r, "netQty": r["qty"] - r["returnedQty"], "net": net, "profit": net - r["cost"]})
    out.sort(key=lambda x: (-x["net"], x["name"]))
    return out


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
    fiscal_sales = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(Sale.total), 0)).where(
                Sale.shift_id == shift.id, Sale.fiscal_status.in_(("pending", "error")), Sale.status != "void"
            )
        )
    ).one()
    fiscal_returns = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(SaleReturn.total), 0)).where(
                SaleReturn.shift_id == shift.id, SaleReturn.fiscal_status.in_(("pending", "error"))
            )
        )
    ).one()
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
        # ERA (fiskal) apparatida urilmagan / biriktirilmagan cheklar va qaytarishlar
        "fiscalPending": {
            "count": int(fiscal_sales[0]),
            "total": int(fiscal_sales[1]),
            "returnsCount": int(fiscal_returns[0]),
            "returnsTotal": int(fiscal_returns[1]),
        },
        "products": await shift_products(session, shift.id),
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
    if (await store.get(session, "notify"))["onShiftOpen"]:
        notify.send(
            f"<b>🟢 Smena #{s.number} ochildi</b>\nKassir: {me.full_name or me.username}\n"
            f"Kassadagi pul: {notify.money(s.opening_cash)}"
            + (
                f"\nOldingi smena sanalgan: {notify.money(last.counted_cash)}"
                if last and last.counted_cash is not None
                else ""
            )
        )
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
    fp = rep["fiscalPending"]
    if fp["count"] or fp["returnsCount"]:
        lines.append(
            f"⚠️ ERA'da urilmagan: {fp['count']} chek ({notify.money(fp['total'])})"
            + (f", {fp['returnsCount']} qaytarish" if fp["returnsCount"] else "")
        )
    top = [p for p in rep["products"] if p["netQty"] > 0][:10]
    if top:
        lines += ["", "<b>Sotilgan tovarlar:</b>"]
        lines += [f"• {p['name']} — {p['netQty']} {p['unit']} ({notify.money(p['net'])})" for p in top]
        if len(rep["products"]) > 10:
            lines.append(f"… yana {len(rep['products']) - 10} xil tovar")
    if cfg["onShiftClose"] or (diff and cfg["onShiftDiff"]):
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
