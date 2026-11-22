"""Boshqaruv hisobotlari: savdo kesimlari, tovar aylanma vedomosti, kassa kitobi, qarzlar, o'lik tovar, ABC, xarajatlar."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app import xlsx
from app.db import today
from app.deps import Session, UserDep
from app.models import (
    Batch,
    CashMovement,
    Category,
    Customer,
    ExpenseCategory,
    Product,
    Sale,
    SaleLine,
    SaleReturn,
    StockMove,
    Supplier,
    User,
)
from app.routers.cash import KIND_LABELS
from app.schemas import iso, period
from app.stock import quantities

router = APIRouter(prefix="/api/reports", tags=["reports"], dependencies=[UserDep])

GROUPS = {
    "day": "Kun",
    "product": "Tovar",
    "category": "Kategoriya",
    "cashier": "Kassir",
    "payment": "To'lov turi",
    "hour": "Soat",
    "customer": "Mijoz",
    "weekday": "Hafta kuni",
}
WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]


@router.get("/sales")
async def sales_report(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    group: str = "day",
    format: str = "json",
):
    start, end, d1, d2 = period(date_from, date_to, 30)
    sales = list(await session.scalars(select(Sale).where(Sale.created_at >= start, Sale.created_at < end)))
    returns = list(
        await session.scalars(select(SaleReturn).where(SaleReturn.created_at >= start, SaleReturn.created_at < end))
    )
    users = {u.id: u.full_name or u.username for u in await session.scalars(select(User))}
    cats = dict((await session.execute(select(Category.id, Category.name))).all())
    prod_cat = dict((await session.execute(select(Product.id, Product.category_id))).all())
    line_product = {}
    rows: dict[str, dict] = defaultdict(
        lambda: {"count": 0, "qty": 0, "revenue": 0, "discount": 0, "returns": 0, "cost": 0}
    )

    def key_for(s: Sale | SaleReturn, line: SaleLine | None = None) -> str:
        if group == "day":
            return s.created_at.strftime("%Y-%m-%d")
        if group == "hour":
            return f"{s.created_at.hour:02d}:00"
        if group == "weekday":
            return WEEKDAYS[s.created_at.weekday()]
        if group == "cashier":
            return users.get(s.user_id or 0, "—")
        if group == "customer":
            customer = s.customer if isinstance(s, Sale) else (s.sale.customer if s.sale else None)
            return customer.name if customer else "Oddiy xaridor"
        if group == "product" and line:
            return f"{line.name} ({line.unit_name})"
        if group == "category" and line:
            return cats.get(prod_cat.get(line.product_id) or 0, "Kategoriyasiz")
        return "—"

    if group == "payment":
        for s in sales:
            for name, v in (
                ("Naqd", s.paid_cash),
                ("Karta", s.paid_card),
                ("O'tkazma", s.paid_transfer),
                ("Nasiya", s.paid_credit),
            ):
                if v:
                    rows[name]["count"] += 1
                    rows[name]["revenue"] += v
        for r in returns:
            name = {"cash": "Naqd", "card": "Karta", "transfer": "O'tkazma", "credit": "Nasiya"}[r.method]
            rows[name]["returns"] += r.total
    elif group in ("product", "category"):
        for s in sales:
            for line in s.lines:
                k = key_for(s, line)
                line_product[line.id] = k
                rows[k]["count"] += 1
                rows[k]["qty"] += line.qty
                rows[k]["revenue"] += line.total
                rows[k]["discount"] += line.discount
                rows[k]["cost"] += line.cost
        if returns:
            missing = [rl.line_id for r in returns for rl in r.lines if rl.line_id not in line_product]
            if missing:
                for line in await session.scalars(select(SaleLine).where(SaleLine.id.in_(missing))):
                    line_product[line.id] = (
                        f"{line.name} ({line.unit_name})"
                        if group == "product"
                        else cats.get(prod_cat.get(line.product_id) or 0, "Kategoriyasiz")
                    )
            for r in returns:
                for rl in r.lines:
                    k = line_product.get(rl.line_id, rl.name)
                    rows[k]["returns"] += rl.total
                    rows[k]["cost"] -= rl.cost
                    rows[k]["qty"] -= rl.qty
    else:
        sale_key = {}
        for s in sales:
            k = key_for(s)
            sale_key[s.id] = k
            rows[k]["count"] += 1
            rows[k]["revenue"] += s.total
            rows[k]["discount"] += s.discount
            rows[k]["cost"] += s.cost_total
        for r in returns:
            k = sale_key.get(r.sale_id)
            if k is None:  # davrdan oldingi chek qaytarildi — qaytarish sanasi/kassiri bo'yicha
                k = key_for(r)
            rows[k]["returns"] += r.total
            rows[k]["cost"] -= r.cost_total

    items = []
    for k, v in rows.items():
        net = v["revenue"] - v["returns"]
        profit = net - v["cost"]
        items.append(
            {"key": k, **v, "net": net, "profit": profit, "margin": round(profit / net * 100, 1) if net else 0}
        )
    if group in ("day", "hour"):
        items.sort(key=lambda x: x["key"])
    elif group == "weekday":
        items.sort(key=lambda x: WEEKDAYS.index(x["key"]))
    else:
        items.sort(key=lambda x: -x["net"])
    totals = {
        k: sum(i[k] for i in items) for k in ("count", "qty", "revenue", "discount", "returns", "net", "cost", "profit")
    }
    if format == "xlsx":
        cols = [
            GROUPS.get(group, group),
            "Soni",
            "Miqdor",
            "Sotuv",
            "Chegirma",
            "Qaytarish",
            "Sof sotuv",
            "Tannarx",
            "Foyda",
            "Marja %",
        ]
        data = xlsx.workbook(
            f"Savdo — {GROUPS.get(group, group).lower()} bo'yicha",
            cols,
            [
                [
                    i["key"],
                    i["count"],
                    i["qty"],
                    i["revenue"],
                    i["discount"],
                    i["returns"],
                    i["net"],
                    i["cost"],
                    i["profit"],
                    i["margin"],
                ]
                for i in items
            ],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
            totals=[
                "Jami",
                totals["count"],
                totals["qty"],
                totals["revenue"],
                totals["discount"],
                totals["returns"],
                totals["net"],
                totals["cost"],
                totals["profit"],
            ],
        )
        return xlsx.response(data, f"savdo-{group}-{d1}-{d2}.xlsx")
    return {"from": iso(d1), "to": iso(d2), "group": group, "items": items, "totals": totals}


@router.get("/stock-turnover")
async def stock_turnover(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: str = "json",
):
    """Tovar aylanma vedomosti: boshlang'ich qoldiq, kirim, chiqim (sotuv/hisobdan chiqarish), oxirgi qoldiq — miqdor va tannarxda."""
    start, end, d1, d2 = period(date_from, date_to, 30)
    before = {
        pid: (int(q), int(c))
        for pid, q, c in (
            await session.execute(
                select(StockMove.product_id, func.sum(StockMove.qty), func.sum(StockMove.cost))
                .where(StockMove.created_at < start)
                .group_by(StockMove.product_id)
            )
        ).all()
    }
    during = defaultdict(lambda: {"inQty": 0, "inCost": 0, "outQty": 0, "outCost": 0, "soldQty": 0, "soldCost": 0})
    for pid, kind, q, c in (
        await session.execute(
            select(StockMove.product_id, StockMove.kind, func.sum(StockMove.qty), func.sum(StockMove.cost))
            .where(StockMove.created_at >= start, StockMove.created_at < end)
            .group_by(StockMove.product_id, StockMove.kind)
        )
    ).all():
        row = during[pid]
        q, c = int(q), int(c)
        if kind == "sale" or kind == "return":
            row["soldQty"] -= q
            row["soldCost"] -= c
        if q >= 0:
            row["inQty"] += q
            row["inCost"] += c
        else:
            row["outQty"] -= q
            row["outCost"] -= c
    products = {p.id: p for p in await session.scalars(select(Product))}
    items = []
    for pid in sorted(set(before) | set(during), key=lambda i: products[i].name if i in products else ""):
        bq, bc = before.get(pid, (0, 0))
        d = during.get(pid, {"inQty": 0, "inCost": 0, "outQty": 0, "outCost": 0, "soldQty": 0, "soldCost": 0})
        p = products.get(pid)
        items.append(
            {
                "productId": pid, "product": p.name if p else "?", "baseUnit": p.base_unit if p else "",
                "openingQty": bq, "openingCost": bc, **d,
                "closingQty": bq + d["inQty"] - d["outQty"], "closingCost": bc + d["inCost"] - d["outCost"],
            }
        )  # fmt: skip
    keys = ("openingCost", "inCost", "outCost", "soldCost", "closingCost")
    totals = {k: sum(i[k] for i in items) for k in keys}
    if format == "xlsx":
        data = xlsx.workbook(
            "Tovar aylanma vedomosti",
            [
                "Tovar",
                "Birlik",
                "Boshl. miqdor",
                "Boshl. summa",
                "Kirim miqdor",
                "Kirim summa",
                "Chiqim miqdor",
                "Chiqim summa",
                "Oxirgi miqdor",
                "Oxirgi summa",
            ],
            [
                [
                    i["product"],
                    i["baseUnit"],
                    i["openingQty"],
                    i["openingCost"],
                    i["inQty"],
                    i["inCost"],
                    i["outQty"],
                    i["outCost"],
                    i["closingQty"],
                    i["closingCost"],
                ]
                for i in items
            ],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y} (tannarxda, so'm)",
            totals=[
                "Jami",
                "",
                "",
                totals["openingCost"],
                "",
                totals["inCost"],
                "",
                totals["outCost"],
                "",
                totals["closingCost"],
            ],
        )
        return xlsx.response(data, f"tovar-aylanma-{d1}-{d2}.xlsx")
    return {"from": iso(d1), "to": iso(d2), "items": items, "totals": totals}


@router.get("/cashbook")
async def cashbook(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    account: str = "cash",
    format: str = "json",
):
    """Kassa kitobi: har kun uchun boshlang'ich qoldiq, kirim, chiqim, oxirgi qoldiq."""
    start, end, d1, d2 = period(date_from, date_to, 30)
    opening = int(
        await session.scalar(
            select(func.coalesce(func.sum(CashMovement.amount), 0)).where(
                CashMovement.account == account, CashMovement.created_at < start
            )
        )
        or 0
    )
    moves = list(
        await session.scalars(
            select(CashMovement)
            .where(CashMovement.account == account, CashMovement.created_at >= start, CashMovement.created_at < end)
            .order_by(CashMovement.created_at, CashMovement.id)
        )
    )
    days: dict[str, dict] = {}
    running = opening
    d = d1
    while d <= d2:
        days[d.isoformat()] = {
            "date": d.isoformat(),
            "opening": 0,
            "income": 0,
            "expense": 0,
            "closing": 0,
            "byKind": defaultdict(int),
        }
        d += timedelta(days=1)
    for m in moves:
        row = days[m.created_at.date().isoformat()]
        if m.amount > 0:
            row["income"] += m.amount
        else:
            row["expense"] -= m.amount
        row["byKind"][KIND_LABELS.get(m.kind, m.kind)] += m.amount
    items = []
    for row in days.values():
        row["opening"] = running
        running += row["income"] - row["expense"]
        row["closing"] = running
        row["byKind"] = dict(row["byKind"])
        items.append(row)
    if format == "xlsx":
        data = xlsx.workbook(
            "Kassa kitobi" if account == "cash" else "Bank hisobi",
            ["Sana", "Kun boshiga", "Kirim", "Chiqim", "Kun oxiriga"],
            [
                [datetime.fromisoformat(i["date"]).date(), i["opening"], i["income"], i["expense"], i["closing"]]
                for i in items
            ],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
            totals=["Jami", opening, sum(i["income"] for i in items), sum(i["expense"] for i in items), running],
        )
        return xlsx.response(data, f"kassa-kitobi-{d1}-{d2}.xlsx")
    return {"from": iso(d1), "to": iso(d2), "account": account, "opening": opening, "closing": running, "items": items}


@router.get("/debts")
async def debts(session: Session, format: str = "json"):
    customers = list(await session.scalars(select(Customer).where(Customer.debt != 0).order_by(Customer.debt.desc())))
    suppliers = list(await session.scalars(select(Supplier).where(Supplier.debt != 0).order_by(Supplier.debt.desc())))
    c_items = [
        {
            "id": c.id,
            "name": c.name,
            "phone": c.phone,
            "debt": c.debt,
            "since": iso(c.debt_since),
            "days": (today() - c.debt_since).days if c.debt_since else None,
        }
        for c in customers
    ]
    s_items = [{"id": s.id, "name": s.name, "phone": s.phone, "debt": s.debt} for s in suppliers]
    if format == "xlsx":
        rows = [["Mijozlar (debitorlik)", "", "", ""]] + [
            [c["name"], c["phone"], c["debt"], c["days"]] for c in c_items
        ]
        rows += [["", "", "", ""], ["Yetkazib beruvchilar (kreditorlik)", "", "", ""]] + [
            [s["name"], s["phone"], s["debt"], ""] for s in s_items
        ]
        data = xlsx.workbook(
            "Qarzlar", ["Nomi", "Telefon", "Qarz", "Kun"], rows, subtitle=f"{today():%d.%m.%Y} holatiga"
        )
        return xlsx.response(data, f"qarzlar-{today()}.xlsx")
    return {
        "customers": c_items,
        "suppliers": s_items,
        "receivable": sum(c["debt"] for c in c_items),
        "payable": sum(s["debt"] for s in s_items),
    }


@router.get("/dead-stock")
async def dead_stock(session: Session, days: int = Query(90, ge=14, le=730), format: str = "json"):
    since = datetime.combine(today() - timedelta(days=days), datetime.min.time())
    last_sale = dict(
        (
            await session.execute(
                select(SaleLine.product_id, func.max(Sale.created_at)).join(Sale).group_by(SaleLine.product_id)
            )
        ).all()
    )
    q = await quantities(session)
    products = {p.id: p for p in await session.scalars(select(Product))}
    items = []
    for pid, s in q.items():
        if s["total"] <= 0:
            continue
        last = last_sale.get(pid)
        if last and last >= since:
            continue
        p = products.get(pid)
        items.append(
            {
                "productId": pid,
                "product": p.name if p else "?",
                "baseUnit": p.base_unit if p else "",
                "qty": s["total"],
                "value": s["value"],
                "lastSale": iso(last),
                "nearestExpiry": iso(s["nearestExpiry"]),
            }
        )
    items.sort(key=lambda x: -x["value"])
    if format == "xlsx":
        data = xlsx.workbook(
            f"{days} kundan beri sotilmagan",
            ["Tovar", "Birlik", "Qoldiq", "Tannarx summasi", "Oxirgi sotuv", "Muddati"],
            [
                [
                    i["product"],
                    i["baseUnit"],
                    i["qty"],
                    i["value"],
                    i["lastSale"] or "hech qachon",
                    i["nearestExpiry"] or "",
                ]
                for i in items
            ],
        )
        return xlsx.response(data, "olik-tovarlar.xlsx")
    return {"days": days, "items": items, "value": sum(i["value"] for i in items)}


@router.get("/abc")
async def abc(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: str = "json",
):
    """ABC tahlil: tushumning 80% i — A, keyingi 15% — B, qolgani — C."""
    start, end, d1, d2 = period(date_from, date_to, 90)
    rows = (
        await session.execute(
            select(
                SaleLine.product_id,
                func.sum(SaleLine.total),
                func.sum(SaleLine.cost),
                func.sum(SaleLine.qty * SaleLine.factor),
            )
            .join(Sale)
            .where(Sale.created_at >= start, Sale.created_at < end)
            .group_by(SaleLine.product_id)
        )
    ).all()
    products = {p.id: p for p in await session.scalars(select(Product))}
    total = sum(int(r[1]) for r in rows) or 1
    acc = 0
    items = []
    for pid, revenue, cost, qty in sorted(rows, key=lambda r: -int(r[1])):
        acc += int(revenue)
        share = acc / total * 100
        p = products.get(pid)
        items.append(
            {
                "productId": pid,
                "product": p.name if p else "?",
                "baseUnit": p.base_unit if p else "",
                "qty": int(qty),
                "revenue": int(revenue),
                "profit": int(revenue) - int(cost),
                "share": round(int(revenue) / total * 100, 2),
                "cumulative": round(share, 2),
                "class": "A" if share <= 80 or not items else "B" if share <= 95 else "C",
            }
        )
    if format == "xlsx":
        data = xlsx.workbook(
            "ABC tahlil",
            ["Tovar", "Miqdor", "Tushum", "Foyda", "Ulush %", "Jamlanma %", "Sinf"],
            [
                [i["product"], i["qty"], i["revenue"], i["profit"], i["share"], i["cumulative"], i["class"]]
                for i in items
            ],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
        )
        return xlsx.response(data, "abc-tahlil.xlsx")
    return {
        "from": iso(d1),
        "to": iso(d2),
        "items": items,
        "counts": {c: sum(1 for i in items if i["class"] == c) for c in "ABC"},
    }


@router.get("/expenses")
async def expenses(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: str = "json",
):
    start, end, d1, d2 = period(date_from, date_to, 30)
    rows = (
        await session.execute(
            select(
                ExpenseCategory.name,
                ExpenseCategory.account,
                func.count(),
                func.coalesce(func.sum(-CashMovement.amount), 0),
            )
            .join(ExpenseCategory, ExpenseCategory.id == CashMovement.category_id)
            .where(CashMovement.kind == "expense", CashMovement.created_at >= start, CashMovement.created_at < end)
            .group_by(ExpenseCategory.name, ExpenseCategory.account)
        )
    ).all()
    items = sorted(
        ({"category": n, "account": a, "count": c, "amount": int(s)} for n, a, c, s in rows), key=lambda x: -x["amount"]
    )
    total = sum(i["amount"] for i in items)
    for i in items:
        i["share"] = round(i["amount"] / total * 100, 1) if total else 0
    if format == "xlsx":
        data = xlsx.workbook(
            "Xarajatlar",
            ["Xarajat turi", "Hisob", "Soni", "Summa", "Ulush %"],
            [[i["category"], i["account"], i["count"], i["amount"], i["share"]] for i in items],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
            totals=["Jami", "", sum(i["count"] for i in items), total],
        )
        return xlsx.response(data, f"xarajatlar-{d1}-{d2}.xlsx")
    return {"from": iso(d1), "to": iso(d2), "items": items, "total": total}


@router.get("/batches-value")
async def batches_value(session: Session, format: str = "json"):
    """Ombor qiymati (tannarxda va sotuv narxida) — kategoriya bo'yicha."""
    q = await quantities(session)
    products = {p.id: p for p in await session.scalars(select(Product))}
    cats = dict((await session.execute(select(Category.id, Category.name))).all())
    by_cat: dict[str, dict] = defaultdict(lambda: {"cost": 0, "retail": 0, "products": 0})
    for pid, s in q.items():
        p = products.get(pid)
        if not p:
            continue
        base = next((u for u in p.units if u.factor == 1), None)
        retail = s["total"] * (base.price if base and base.price else 0)
        row = by_cat[cats.get(p.category_id or 0, "Kategoriyasiz")]
        row["cost"] += s["value"]
        row["retail"] += retail
        row["products"] += 1
    items = sorted(
        ({"category": k, **v, "markup": v["retail"] - v["cost"]} for k, v in by_cat.items()), key=lambda x: -x["cost"]
    )
    expired = int(
        await session.scalar(
            select(func.coalesce(func.sum(Batch.qty_left * Batch.unit_cost), 0)).where(
                Batch.qty_left > 0, Batch.expiry < today()
            )
        )
        or 0
    )
    if format == "xlsx":
        data = xlsx.workbook(
            "Ombor qiymati",
            ["Kategoriya", "Tovarlar", "Tannarxda", "Sotuv narxida", "Kutilayotgan ustama"],
            [[i["category"], i["products"], i["cost"], i["retail"], i["markup"]] for i in items],
            subtitle=f"{today():%d.%m.%Y} holatiga",
        )
        return xlsx.response(data, "ombor-qiymati.xlsx")
    return {
        "items": items,
        "cost": sum(i["cost"] for i in items),
        "retail": sum(i["retail"] for i in items),
        "expired": expired,
    }
