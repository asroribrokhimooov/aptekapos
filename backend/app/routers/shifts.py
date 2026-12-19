"""Smenalar: ochish, yopish, X/Z-hisobot."""

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import case, func, select

from app import notify, ops, store
from app.audit import record
from app.db import now
from app.deps import COSTS, FINANCE, SELL, Me, Session, UserDep
from app.models import CashMovement, Sale, SaleLine, SaleReturn, SaleReturnLine, Shift, User
from app.schemas import In, Money, iso

router = APIRouter(prefix="/api/shifts", tags=["shifts"], dependencies=[UserDep])

esc = notify.esc


class OpenIn(In):
    opening_cash: Money = 0
    note: str = Field(default="", max_length=500)


class CloseIn(In):
    counted_cash: Money
    note: str = Field(default="", max_length=500)
    # ERA'da urilmagan cheklar bo'lsa — kassir buni ko'rganini tasdiqlashi shart (jarima xavfi haqida ogohlantirish)
    fiscal_ack: bool = False


def _sellers_only(me: User) -> None:
    if me.role not in SELL:
        raise HTTPException(403, "Smenani faqat kassir, menejer yoki ega ochadi/yopadi")


def _strip(rep: dict, role: str) -> dict:
    """Tannarx — moliya/ombor xodimiga, foyda — faqat moliyaga. Kassir faqat savdo va pulni ko'radi."""
    if role not in COSTS:
        rep["cost"] = None
        for p in rep["products"]:
            p["cost"] = None
    if role not in FINANCE:
        rep["grossProfit"] = None
        for p in rep["products"]:
            p["profit"] = None
    return rep


async def shift_products(session, shift_id: int) -> list[dict]:
    """Smenada sotilgan tovarlar: tovar va birlik bo'yicha miqdor, summa, qaytarilgani ayirilgan holda."""
    rows: dict[tuple[int, str], dict] = {}
    sold = await session.execute(
        select(SaleLine.product_id, SaleLine.name, SaleLine.unit_name, SaleLine.qty, SaleLine.total, SaleLine.cost, SaleLine.vat)
        .join(Sale)
        .where(Sale.shift_id == shift_id)
    )
    for pid, name, unit, qty, total, cost, vat in sold.all():
        r = rows.setdefault(
            (pid, unit),
            {
                "productId": pid,
                "name": name,
                "unit": unit,
                "qty": 0,
                "total": 0,
                "cost": 0,
                "vat": 0,
                "returnedQty": 0,
                "returned": 0,
                "receipts": 0,
            },
        )
        r["qty"] += qty
        r["total"] += total
        r["cost"] += cost
        r["vat"] += vat
        r["receipts"] += 1
    rets = await session.execute(
        select(
            SaleLine.product_id,
            SaleLine.name,
            SaleLine.unit_name,
            SaleReturnLine.qty,
            SaleReturnLine.total,
            SaleReturnLine.cost,
            SaleReturnLine.vat,
        )
        .join(SaleLine, SaleLine.id == SaleReturnLine.line_id)
        .join(SaleReturn, SaleReturn.id == SaleReturnLine.return_id)
        .where(SaleReturn.shift_id == shift_id)
    )
    for pid, name, unit, qty, total, cost, vat in rets.all():
        r = rows.setdefault(
            (pid, unit),
            {
                "productId": pid,
                "name": name,
                "unit": unit,
                "qty": 0,
                "total": 0,
                "cost": 0,
                "vat": 0,
                "returnedQty": 0,
                "returned": 0,
                "receipts": 0,
            },
        )
        r["returnedQty"] += qty
        r["returned"] += total
        r["cost"] -= cost
        r["vat"] -= vat
    out = []
    for r in rows.values():
        net = r["total"] - r["returned"]
        out.append({**r, "netQty": r["qty"] - r["returnedQty"], "net": net, "profit": net - r["vat"] - r["cost"]})
    out.sort(key=lambda x: (-x["net"], x["name"]))
    return out


async def fiscal_required(session) -> bool:
    cfg = await store.get(session, "fiscal")
    return cfg["mode"] == "api" or bool(cfg["requireScan"])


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
    # Qaytarishlar to'lov yo'li bo'yicha (bitta qaytarish naqd + nasiya kabi bo'lingan bo'lishi mumkin)
    ret = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(SaleReturn.total), 0),
                func.coalesce(func.sum(SaleReturn.cost_total), 0),
                *(
                    x
                    for m in ("cash", "card", "transfer", "credit")
                    for col in (getattr(SaleReturn, f"paid_{m}"),)
                    for x in (func.coalesce(func.sum(case((col > 0, 1), else_=0)), 0), func.coalesce(func.sum(col), 0))
                ),
                func.coalesce(func.sum(SaleReturn.vat_total), 0),
            ).where(SaleReturn.shift_id == shift.id)
        )
    ).one()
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
    returns_total, returns_cost = int(ret[1]), int(ret[2])
    vat = int(sales[8]) - int(ret[-1])
    by_method = {
        m: {"count": int(ret[3 + 2 * i]), "total": int(ret[4 + 2 * i])}
        for i, m in enumerate(("cash", "card", "transfer", "credit"))
        if ret[4 + 2 * i]
    }
    return {
        "salesCount": sales[0],
        "salesTotal": int(sales[1]),
        "cash": int(sales[2]),
        "card": int(sales[3]),
        "transfer": int(sales[4]),
        "credit": int(sales[5]),
        "discount": int(sales[6]),
        "cost": int(sales[7]),
        "vat": vat,
        "returns": by_method,
        "returnsCount": int(ret[0]),
        "returnsTotal": returns_total,
        "net": int(sales[1]) - returns_total,
        "grossProfit": int(sales[1]) - returns_total - vat - (int(sales[7]) - returns_cost),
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
            # Fiskal chek majburiymi: ERA·API ulangan yoki «QR skanerlash majburiy» yoqilgan bo'lsa
            "required": await fiscal_required(session),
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
        "differencePosted": s.difference_posted,
        "note": s.note,
    }


@router.get("/current")
async def current(session: Session, me: Me):
    s = await ops.open_shift(session)
    if not s:
        return None
    return {**shift_out(s), "report": _strip(await report(session, s), me.role)}


@router.post("/open", status_code=201)
async def open_shift(data: OpenIn, session: Session, me: Me, request: Request):
    _sellers_only(me)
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
            f"<b>🟢 Smena #{s.number} ochildi</b>\nKassir: {esc(me.full_name or me.username)}\n"
            f"Kassadagi pul: {notify.money(s.opening_cash)}"
            + (
                f"\nOldingi smena sanalgan: {notify.money(last.counted_cash)}"
                if last and last.counted_cash is not None
                else ""
            )
        )
    out = {**shift_out(s), "report": _strip(await report(session, s), me.role)}
    # Kassa qutisidagi pul buxgalteriyadagi jami naqddan (5010) ko'p bo'lsa — qayd etilmagan naqd bor
    cash_total = int(
        await session.scalar(
            select(func.coalesce(func.sum(CashMovement.amount), 0)).where(CashMovement.account == "cash")
        )
        or 0
    )
    if data.opening_cash > cash_total:
        out["cashWarning"] = (
            f"Kassadagi {data.opening_cash:,} so'm buxgalteriyadagi jami naqddan ({cash_total:,}) "
            f"{data.opening_cash - cash_total:,} so'm ko'p. Pul haqiqatda bor bo'lsa, ega yoki menejer "
            "«Pul» → «Pul qo'shish» orqali kiritsin — aks holda smena oxirida farq chiqadi."
        ).replace(",", " ")
    return out


@router.post("/close")
async def close_shift(data: CloseIn, session: Session, me: Me, request: Request):
    _sellers_only(me)
    s = await ops.open_shift(session)
    if not s:
        raise HTTPException(409, "Ochiq smena yo'q")
    rep = await report(session, s)
    fp = rep["fiscalPending"]
    # Fiskal chek ixtiyoriy (ERA ulanmagan) bo'lsa — smena cheklovsiz yopiladi
    if fp["required"] and (fp["count"] or fp["returnsCount"]) and not data.fiscal_ack:
        raise HTTPException(
            409,
            f"ERA'da urilmagan: {fp['count']} chek, {fp['returnsCount']} qaytarish. Avval ularni urib QR-kodini "
            "biriktiring yoki shu holatda yopishni tasdiqlang (fiskal cheksiz savdo — jarima xavfi)",
        )
    s.expected_cash = rep["expectedCash"]
    s.counted_cash = data.counted_cash
    s.difference = data.counted_cash - rep["expectedCash"]
    s.status, s.closed_at, s.closed_by = "closed", now(), me.id
    if data.note:
        s.note = (s.note + "\n" + data.note).strip()
    settled = []
    if (await store.get(session, "acquiring"))["autoSettle"]:
        # Kun davomida karta/o'tkazma bilan tushgan pul (5710) bankka o'tadi (komissiya — sozlamadagi foiz)
        for m in ("card", "transfer"):
            res = await ops.settle_transit(session, me, m, note=f"Smena #{s.number} yopildi: bankka o'tdi")
            if res["amount"]:
                settled.append(res)
    record(
        session,
        request,
        "shift.close",
        f"Smena #{s.number}",
        {
            "expected": s.expected_cash,
            "counted": s.counted_cash,
            "difference": s.difference,
            **({"fiscalPending": fp["count"], "fiscalReturnsPending": fp["returnsCount"]} if data.fiscal_ack else {}),
        },
    )
    await session.commit()
    cfg = await store.get(session, "notify")
    diff = s.difference or 0
    lines = [
        f"<b>🔒 Smena #{s.number} yopildi</b>",
        f"Kassir: {esc(me.full_name or me.username)}",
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
        lines += [f"• {esc(p['name'])} — {p['netQty']} {esc(p['unit'])} ({notify.money(p['net'])})" for p in top]
        if len(rep["products"]) > 10:
            lines.append(f"… yana {len(rep['products']) - 10} xil tovar")
    if cfg["onShiftClose"] or (diff and cfg["onShiftDiff"]):
        notify.send("\n".join(lines))
    return {**shift_out(s), "report": _strip(rep, me.role)}


@router.post("/{sid}/post-difference")
async def post_difference(sid: int, session: Session, me: Me, request: Request):
    """Yopilgan smenadagi kamomad/ortiqchani buxgalteriyaga o'tkazish (ega, menejer, buxgalter)."""
    if me.role not in FINANCE:
        raise HTTPException(403, "Smena farqini faqat ega, menejer yoki buxgalter hisobga o'tkazadi")
    s = await session.get(Shift, sid, populate_existing=True)
    if not s:
        raise HTTPException(404, "Smena topilmadi")
    diff = await ops.post_shift_difference(session, s, me)
    record(session, request, "shift.difference", f"Smena #{s.number}", {"difference": diff})
    await session.commit()
    return shift_out(s)


class RecountIn(In):
    counted_cash: Money
    note: str = Field(default="", max_length=300)


@router.post("/{sid}/recount")
async def recount(sid: int, data: RecountIn, session: Session, me: Me, request: Request):
    """Yopilgan smenada sanalgan naqdni tuzatish (masalan, yopishda summa kiritilmay 0 yozilgan bo'lsa).
    Farq hali buxgalteriyaga o'tkazilmagan bo'lishi kerak."""
    if me.role not in FINANCE:
        raise HTTPException(403, "Sanalgan summani faqat ega, menejer yoki buxgalter tuzatadi")
    s = await session.get(Shift, sid, populate_existing=True)
    if not s or s.status != "closed":
        raise HTTPException(409, "Faqat yopilgan smenada tuzatiladi")
    if s.difference_posted:
        raise HTTPException(409, "Farq buxgalteriyaga o'tkazilgan — endi tuzatib bo'lmaydi")
    before = s.counted_cash
    s.counted_cash = data.counted_cash
    s.difference = data.counted_cash - (s.expected_cash or 0)
    if data.note:
        s.note = (s.note + chr(10) + data.note).strip()
    record(session, request, "shift.recount", f"Smena #{s.number}",
           {"from": before, "to": s.counted_cash, "difference": s.difference})  # fmt: skip
    await session.commit()
    return shift_out(s)


async def shift_sales(session: Session, ids: list[int]) -> dict[int, tuple[int, int]]:
    """Cheklar soni va sof savdo. Qaytim u berilgan smenada aks etadi."""
    result = {}
    for model, sign in ((Sale, 1), (SaleReturn, -1)):
        rows = await session.execute(
            select(model.shift_id, func.count(), func.sum(model.total))
            .where(model.shift_id.in_(ids))
            .group_by(model.shift_id)
        )
        for sid, count, amount in rows:
            sales, net = result.get(sid, (0, 0))
            result[sid] = (count if sign == 1 else sales, net + sign * int(amount))
    return result


@router.get("")
async def shifts(
    session: Session, me: Me, page: int = Query(1, ge=1, le=1_000_000), size: int = Query(30, ge=1, le=200)
):
    stmt = select(Shift)
    if me.role == "cashier":  # kassir — faqat o'zi ochgan smenalar
        stmt = stmt.where(Shift.user_id == me.id)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = list(await session.scalars(stmt.order_by(Shift.id.desc()).offset((page - 1) * size).limit(size)))
    totals = await shift_sales(session, [s.id for s in rows])
    return {"total": total, "items": [{**shift_out(s), "salesNet": totals.get(s.id, (0, 0))[1]} for s in rows]}


@router.get("/{sid}")
async def shift_get(sid: int, session: Session, me: Me):
    s = await session.get(Shift, sid)
    if not s or (me.role == "cashier" and s.user_id != me.id and s.status != "open"):
        raise HTTPException(404, "Smena topilmadi")
    return {**shift_out(s), "report": _strip(await report(session, s), me.role)}
