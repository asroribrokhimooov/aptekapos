"""Bosh sahifa va Telegram bot uchun umumiy ko'rsatkichlar."""

from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import exists, func, or_, select

from app import ops, store
from app.cashflow import legacy_fees
from app.db import search_words, today
from app.deps import FINANCE, Me, ServiceDep, Session, UserDep
from app.models import Batch, CashMovement, Customer, Product, Sale, SaleLine, SaleReturn, SaleReturnLine, User
from app.money import share
from app.routers.cash import balances
from app.routers.shifts import _strip, report, shift_out, shift_sales
from app.schemas import check_day, iso
from app.stock import levels, quantities

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"], dependencies=[UserDep])
service = APIRouter(prefix="/service", tags=["service"], dependencies=[ServiceDep])


async def day_summary(session, start: datetime, end: datetime) -> dict:
    s = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(Sale.total), 0),
                func.coalesce(func.sum(Sale.cost_total), 0),
                func.coalesce(func.sum(Sale.paid_cash), 0),
                func.coalesce(func.sum(Sale.paid_card), 0),
                func.coalesce(func.sum(Sale.paid_transfer), 0),
                func.coalesce(func.sum(Sale.paid_credit), 0),
                func.coalesce(func.sum(Sale.discount), 0),
                func.coalesce(func.sum(Sale.vat_total), 0),
            ).where(Sale.created_at >= start, Sale.created_at < end)
        )
    ).one()
    r = (
        await session.execute(
            select(
                func.count(),
                func.coalesce(func.sum(SaleReturn.total), 0),
                func.coalesce(func.sum(SaleReturn.cost_total), 0),
                func.coalesce(func.sum(SaleReturn.vat_total), 0),
            ).where(SaleReturn.created_at >= start, SaleReturn.created_at < end)
        )
    ).one()
    expenses = int(
        await session.scalar(
            select(func.coalesce(func.sum(-CashMovement.amount), 0)).where(
                CashMovement.kind == "expense", CashMovement.created_at >= start, CashMovement.created_at < end
            )
        )
        or 0
    )
    fees = legacy_fees(start, end).subquery()
    expenses += int(await session.scalar(select(func.sum(fees.c.fee))) or 0)
    debt_paid = int(
        await session.scalar(
            select(func.coalesce(func.sum(CashMovement.amount), 0)).where(
                CashMovement.kind == "customer_payment", CashMovement.created_at >= start, CashMovement.created_at < end
            )
        )
        or 0
    )
    net = int(s[1]) - int(r[1])
    vat = int(s[8]) - int(r[3])
    profit = net - vat - (int(s[2]) - int(r[2]))
    return {
        "count": s[0],
        "revenue": int(s[1]),
        "returns": int(r[1]),
        "returnsCount": r[0],
        "net": net,
        "grossProfit": profit,
        "vat": vat,
        "cash": int(s[3]),
        "card": int(s[4]),
        "transfer": int(s[5]),
        "credit": int(s[6]),
        "discount": int(s[7]),
        "expenses": expenses,
        "debtPaid": debt_paid,
        "avgCheck": share(net, 1, s[0]),
    }


async def alerts(session, *, full: bool = False) -> dict:
    """Ogohlantirishlar. ``full`` — ro'yxatlar qisqartirilmaydi (hisobot fayllari uchun)."""
    cfg = await store.get(session, "stock")
    warn = today() + timedelta(days=int(cfg["expiryWarnDays"]))
    expiring = list(
        await session.scalars(
            select(Batch)
            .where(Batch.qty_left > 0, Batch.expiry.is_not(None), Batch.expiry <= warn)
            .order_by(Batch.expiry)
            .limit(None if full else 50)
        )
    )
    # Kam qolgan tovarlar — bitta SQL so'rovda (barcha tovar va partiyalarni xotiraga yuklamasdan)
    lv = levels()
    have = func.coalesce(lv.c.sellable, 0)
    low_rows = (
        await session.execute(
            select(Product.id, Product.name, Product.base_unit, have, Product.min_stock)
            .outerjoin(lv, lv.c.product_id == Product.id)
            .where(Product.is_active.is_(True), Product.min_stock > 0, have < Product.min_stock)
            .order_by(have - Product.min_stock, Product.name)
            .limit(None if full else 30)
        )
    ).all()
    low = [
        {"productId": pid, "product": name, "baseUnit": unit, "have": int(h), "min": m}
        for pid, name, unit, h, m in low_rows
    ]
    ccfg = await store.get(session, "customers")
    overdue = list(
        await session.scalars(
            select(Customer)
            .where(Customer.debt > 0, Customer.debt_since <= today() - timedelta(days=int(ccfg["overdueDays"])))
            .order_by(Customer.debt.desc())
            .limit(None if full else 20)
        )
    )
    fiscal_pending = int(
        await session.scalar(
            select(func.count())
            .select_from(Sale)
            .where(Sale.fiscal_status.in_(("pending", "error")), Sale.status != "void")
        )
        or 0
    )
    fiscal_returns = int(
        await session.scalar(
            select(func.count()).select_from(SaleReturn).where(SaleReturn.fiscal_status.in_(("pending", "error")))
        )
        or 0
    )
    return {
        "expiring": [
            {
                "batchId": b.id,
                "product": b.product.name,
                "baseUnit": b.product.base_unit,
                "expiry": iso(b.expiry),
                "daysLeft": (b.expiry - today()).days,
                "qty": b.qty_left,
            }
            for b in expiring
        ],
        "lowStock": low,
        "overdueDebts": [
            {"id": c.id, "name": c.name, "phone": c.phone, "debt": c.debt, "days": (today() - c.debt_since).days}
            for c in overdue
        ],
        "fiscalPending": fiscal_pending,
        "fiscalReturnsPending": fiscal_returns,
    }


async def top_products(session, start: datetime, end: datetime, limit: int = 8) -> list[dict]:
    """Eng ko'p sotilganlar — shu davrdagi qaytarishlar ayirilgan holda (sof tushum)."""
    sold = (
        await session.execute(
            select(SaleLine.name, SaleLine.unit_name, func.sum(SaleLine.total), func.sum(SaleLine.qty))
            .join(Sale)
            .where(Sale.created_at >= start, Sale.created_at < end)
            .group_by(SaleLine.name, SaleLine.unit_name)
        )
    ).all()
    back = (
        await session.execute(
            select(SaleLine.name, SaleLine.unit_name, func.sum(SaleReturnLine.total), func.sum(SaleReturnLine.qty))
            .join(SaleLine, SaleLine.id == SaleReturnLine.line_id)
            .join(SaleReturn, SaleReturn.id == SaleReturnLine.return_id)
            .where(SaleReturn.created_at >= start, SaleReturn.created_at < end)
            .group_by(SaleLine.name, SaleLine.unit_name)
        )
    ).all()
    acc: dict[tuple[str, str], list[int]] = {(n, u): [int(t), int(q)] for n, u, t, q in sold}
    for n, u, t, q in back:
        if (n, u) in acc:
            acc[(n, u)][0] -= int(t)
            acc[(n, u)][1] -= int(q)
    rows = sorted(((k, v) for k, v in acc.items() if v[1] > 0), key=lambda kv: (-kv[1][0], kv[0][0]))[:limit]
    return [{"name": n, "revenue": t, "qty": q, "unit": u} for (n, u), (t, q) in rows]


def _bounds(d: date) -> tuple[datetime, datetime]:
    start = datetime.combine(d, datetime.min.time())
    return start, start + timedelta(days=1)


@router.get("")
async def dashboard(session: Session, me: Me, days: int = Query(14, ge=7, le=90)):
    t = today()
    s_today = await day_summary(session, *_bounds(t))
    s_yday = await day_summary(session, *_bounds(t - timedelta(days=1)))
    month_start = datetime.combine(t.replace(day=1), datetime.min.time())
    s_month = await day_summary(session, month_start, _bounds(t)[1])
    series_start = datetime.combine(t - timedelta(days=days - 1), datetime.min.time())
    rows = (
        await session.execute(
            select(Sale.created_at, Sale.total, Sale.cost_total, Sale.vat_total).where(
                Sale.created_at >= series_start
            )
        )
    ).all()
    by_day = {(t - timedelta(days=i)).isoformat(): {"revenue": 0, "profit": 0, "count": 0} for i in range(days)}
    for created, total, cost, vat in rows:
        k = created.date().isoformat()
        if k in by_day:
            by_day[k]["revenue"] += total
            by_day[k]["profit"] += total - vat - cost
            by_day[k]["count"] += 1
    # Qaytarish/bekor qilish o'z kunida ayiriladi (yuqoridagi "sof" ko'rsatkich bilan bir xil hisob)
    back = (
        await session.execute(
            select(SaleReturn.created_at, SaleReturn.total, SaleReturn.cost_total, SaleReturn.vat_total).where(
                SaleReturn.created_at >= series_start
            )
        )
    ).all()
    for created, total, cost, vat in back:
        k = created.date().isoformat()
        if k in by_day:
            by_day[k]["revenue"] -= total
            by_day[k]["profit"] -= total - vat - cost
    # Oldingi xuddi shuncha kunlik davr — grafikda taqqoslash chizig'i
    prev_start = series_start - timedelta(days=days)
    prev = [0] * days
    for created, total in (
        await session.execute(
            select(Sale.created_at, Sale.total).where(Sale.created_at >= prev_start, Sale.created_at < series_start)
        )
    ).all():
        i = (created.date() - prev_start.date()).days
        if 0 <= i < days:
            prev[i] += total
    for created, total in (
        await session.execute(
            select(SaleReturn.created_at, SaleReturn.total).where(
                SaleReturn.created_at >= prev_start, SaleReturn.created_at < series_start
            )
        )
    ).all():
        i = (created.date() - prev_start.date()).days
        if 0 <= i < days:
            prev[i] -= total
    # Soatlar bo'yicha: bugun va davrdagi o'rtacha kun (bugunsiz)
    hours = [{"hour": h, "today": 0, "count": 0, "avg": 0} for h in range(24)]
    for created, total, _cost, _ in rows:
        if created.date() == t:
            hours[created.hour]["today"] += total
            hours[created.hour]["count"] += 1
        else:
            hours[created.hour]["avg"] += total
    for created, total, _cost, _vat in back:
        if created.date() == t:
            hours[created.hour]["today"] -= total
        else:
            hours[created.hour]["avg"] -= total
    for h in hours:
        h["avg"] = share(h["avg"], 1, max(1, days - 1))
    # O'tgan oyning xuddi shu kunigacha — oy natijasini taqqoslash
    pm_last = t.replace(day=1) - timedelta(days=1)
    pm_start = datetime.combine(pm_last.replace(day=1), datetime.min.time())
    pm_end = _bounds(pm_last.replace(day=min(t.day, pm_last.day)))[1]
    s_prev_month = await day_summary(session, pm_start, pm_end)
    recent = [
        {
            "id": x.id,
            "number": x.number,
            "createdAt": iso(x.created_at),
            "total": x.total,
            "status": x.status,
            "method": "mixed"
            if sum(1 for v in (x.paid_cash, x.paid_card, x.paid_transfer, x.paid_credit) if v) > 1
            else "cash"
            if x.paid_cash
            else "card"
            if x.paid_card
            else "transfer"
            if x.paid_transfer
            else "credit",
            "customer": x.customer.name if getattr(x, "customer", None) else None,
        }  # fmt: skip
        for x in await session.scalars(select(Sale).order_by(Sale.id.desc()).limit(6))
    ]
    shift = await ops.open_shift(session)
    finance = me.role in FINANCE
    stock = None
    if finance:
        balances_by_product = await quantities(session)
        stock = {"value": sum(item["value"] for item in balances_by_product.values()), "products": len(balances_by_product)}
    data = {
        "prevSeries": prev,
        "hours": hours,
        "prevMonth": s_prev_month,
        "recent": recent,
        "stock": stock,
        "today": s_today,
        "yesterday": s_yday,
        "month": s_month,
        "series": [{"date": k, **v} for k, v in sorted(by_day.items())],
        "top": await top_products(session, *_bounds(t)),
        "alerts": await alerts(session),
        "shift": ({**shift_out(shift), "report": _strip(await report(session, shift), me.role)} if shift else None),
        "balances": await balances(session) if finance else None,
        "debts": {
            "receivable": int(
                await session.scalar(select(func.coalesce(func.sum(Customer.debt), 0)).where(Customer.debt > 0)) or 0
            ),
        },
    }
    if me.role == "storekeeper":
        data["alerts"]["overdueDebts"] = []
        data["alerts"]["fiscalPending"] = data["alerts"]["fiscalReturnsPending"] = 0
        data["debts"] = {}
        for sale in data["recent"]:
            sale.pop("customer", None)
    if not finance:
        # Foyda va pul qoldiqlari — faqat ega, menejer va buxgalterga
        for key in ("today", "yesterday", "month", "prevMonth"):
            data[key].pop("grossProfit", None)
        for point in data["series"]:
            point.pop("profit", None)
    return data


# ---------------------------------------------------------------- Telegram bot uchun (xizmat tokeni)


@service.get("/whois/{telegram_id}")
async def whois(telegram_id: int, session: Session):
    from app.config import get_settings

    s = get_settings()
    if telegram_id == s.owner_telegram_id or telegram_id in s.admin_chat_ids:
        return {"role": "owner", "name": "Ega"}
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id, User.is_active.is_(True)))
    if not user or user.role not in ("owner", "manager", "accountant"):
        raise HTTPException(404, "Ruxsat yo'q")
    return {"role": user.role, "name": user.full_name or user.username}


@service.get("/recipients")
async def service_recipients():
    """Rejali hisobotlar kimga boradi: ega va bildirishnomasi yoqilgan mas'ul xodimlar."""
    from app import notify

    return {"ids": await notify.recipients()}


@service.get("/summary")
async def service_summary(session: Session, day: date | None = None):
    d = day or today()
    data = await day_summary(session, *_bounds(d))
    month_start = datetime.combine(d.replace(day=1), datetime.min.time())
    shift = await ops.open_shift(session)
    return {
        "date": iso(d),
        "day": data,
        "month": await day_summary(session, month_start, _bounds(d)[1]),
        "top": await top_products(session, *_bounds(d), limit=5),
        "balances": await balances(session),
        "shift": ({**shift_out(shift), "report": await report(session, shift)} if shift else None),
        "settings": await store.get(session, "notify"),
    }


@service.get("/alerts")
async def service_alerts(session: Session):
    return await alerts(session, full=True)


@service.get("/stock")
async def service_stock(session: Session, q: str = Query(min_length=2, max_length=100)):
    """Bot: tovar qidirish — nom, modda, kod yoki aniq shtrix-kod bo'yicha (qoldiq, narx, muddat)."""
    from app.models import Barcode

    code = q.strip()
    rows = list(
        await session.scalars(
            select(Product)
            .where(
                Product.is_active.is_(True),
                or_(
                    search_words(Product.search_text, q),
                    Product.code == code,
                    exists().where(Barcode.product_id == Product.id, Barcode.code == code),
                ),
            )
            .order_by(Product.search_text)
            .limit(15)
        )
    )
    stock = await quantities(session, [p.id for p in rows])
    return [
        {
            "name": p.name,
            "code": p.code or "",
            "baseUnit": p.base_unit,
            "sellable": stock.get(p.id, {}).get("sellable", 0),
            "expired": stock.get(p.id, {}).get("expired", 0),
            "nearestExpiry": iso(stock.get(p.id, {}).get("nearestExpiry")),
            "minStock": p.min_stock,
            "prescription": p.prescription,
            "units": [
                {"name": u.name, "factor": u.factor, "price": u.price, "isDefault": u.is_default} for u in p.units
            ],
        }
        for p in rows
    ]


@service.get("/debts")
async def service_debts(session: Session):
    rows = list(
        await session.scalars(select(Customer).where(Customer.debt > 0).order_by(Customer.debt.desc()).limit(20))
    )
    total = int(await session.scalar(select(func.coalesce(func.sum(Customer.debt), 0)).where(Customer.debt > 0)) or 0)
    return {
        "total": total,
        "items": [
            {
                "name": c.name,
                "phone": c.phone,
                "debt": c.debt,
                "days": (today() - c.debt_since).days if c.debt_since else None,
            }
            for c in rows
        ],
    }


@service.get("/period")
async def service_period(session: Session, date_from: date = Query(alias="from"), date_to: date = Query(alias="to")):
    """Ixtiyoriy davr natijasi va undan oldingi xuddi shunday davr bilan solishtirish (haftalik/oylik hisobot)."""
    check_day(date_from, date_to)
    if date_from > date_to or (date_to - date_from).days > 3660:
        raise HTTPException(422, "Sana noto'g'ri")
    start, end = _bounds(date_from)[0], _bounds(date_to)[1]
    length = end - start
    return {
        "from": iso(date_from),
        "to": iso(date_to),
        "days": length.days,
        "summary": await day_summary(session, start, end),
        "previous": await day_summary(session, start - length, start),
        "top": await top_products(session, start, end, limit=10),
        "balances": await balances(session),
    }


@service.get("/shifts")
async def service_shifts(session: Session, limit: int = Query(8, ge=1, le=30)):
    from app.models import Shift

    rows = list(await session.scalars(select(Shift).order_by(Shift.id.desc()).limit(limit)))
    totals = await shift_sales(session, [s.id for s in rows])
    return [
        {**shift_out(s), "salesNet": totals.get(s.id, (0, 0))[1], "salesCount": totals.get(s.id, (0, 0))[0]}
        for s in rows
    ]


@service.get("/shifts/{sid}")
async def service_shift(sid: int, session: Session):
    from app.models import Shift

    s = await session.get(Shift, sid)
    if not s:
        raise HTTPException(404, "Smena topilmadi")
    return {**shift_out(s), "report": await report(session, s)}


@service.get("/analytics")
async def service_analytics(session: Session, days: int = Query(30, ge=7, le=365)):
    from app.routers.reports import products_analytics

    t = today()
    data = await products_analytics(session, t - timedelta(days=days - 1), t, "json")
    items = data["items"]
    keep = (
        "product",
        "unit",
        "unitQty",
        "prevUnitQty",
        "growth",
        "trend",
        "revenue",
        "profit",
        "stockUnit",
        "daysLeft",
        "reorder",
        "avgDaily",
    )

    def slim(rows):
        return [{k: r[k] for k in keep} for r in rows]

    sold = [i for i in items if i["qty"] > 0]
    return {
        "from": data["from"],
        "to": data["to"],
        "summary": data["summary"],
        "topQty": slim(sorted(sold, key=lambda i: -i["unitQty"])[:10]),
        "topProfit": slim(sorted(sold, key=lambda i: -i["profit"])[:5]),
        "growing": slim(
            sorted((i for i in items if i["trend"] in ("up", "new")), key=lambda i: -(i["growth"] or 1e9))[:8]
        ),
        "falling": slim(
            sorted((i for i in items if i["trend"] in ("down", "stopped")), key=lambda i: i["growth"] or 0)[:8]
        ),
        "reorder": slim(sorted((i for i in items if i["reorder"] > 0), key=lambda i: i["daysLeft"] or 0)[:15]),
    }


@service.get("/integrity")
async def service_integrity(session: Session):
    from app import integrity

    return await integrity.check(session)


XLSX_KINDS = ("products", "days", "analytics", "stock", "debts", "cashbook")


@service.get("/xlsx")
async def service_xlsx(
    session: Session,
    kind: str = "products",
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
):
    """Bot uchun Excel fayllar: kun/davr savdosi, tovar analitikasi, ombor qiymati, qarzlar, kassa kitobi."""
    from app.routers import reports

    if kind not in XLSX_KINDS:
        raise HTTPException(422, "Hisobot turi noto'g'ri")
    if kind == "products":
        return await reports.sales_report(session, date_from, date_to, "product", "xlsx")
    if kind == "days":
        return await reports.sales_report(session, date_from, date_to, "day", "xlsx")
    if kind == "analytics":
        return await reports.products_analytics(session, date_from, date_to, "xlsx")
    if kind == "stock":
        return await reports.batches_value(session, "xlsx")
    if kind == "debts":
        return await reports.debts(session, "xlsx")
    return await reports.cashbook(session, date_from, date_to, "cash", "xlsx")
