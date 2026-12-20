"""Bo'lim hisobotlari (A–Z): sotuv, cheklar, pul va xarajatlar, yetkazib beruvchilar, inventarizatsiya,
hisobdan chiqarish, mijozlar, ombor.

Har bir bo'lim bitta tuzilmani qaytaradi — panel uni KPI kartalar, grafiklar va jadvallar bilan chizadi, xuddi shu
ma'lumot PDF/Excel ga ham aylanadi (``to_report``). Shuning uchun ekrandagi raqam va fayldagi raqam doim bir xil.

Tuzilma:
    kpis       — [{key, label, value, kind, prev, invert, hint}]  (prev — oldingi xuddi shunday uzunlikdagi davr)
    series     — [{key, label, kind, points: [{date, value}], prev: [...]}]  kunlik qatorlar
    breakdowns — [{key, title, kind, chart: donut|bars, rows: [{name, value, share, hint}]}]
    heatmap    — 7×24 (hafta kuni × soat) yoki None
    tables     — [{key, title, columns: [{label, kind}], rows: [[...]], totals}]
    facts      — [{tone: ok|warn|bad|info, text}]  raqamlardan avtomatik chiqarilgan xulosalar

Pul qiymatlari butun so'mda. Qaytarish va bekor qilish o'z sanasida ayiriladi (bosh sahifa, smena hisoboti,
buxgalteriya bilan bir xil hisob).
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import func, select

from app import ops, reportdoc, store
from app.cashflow import INTERNAL, LEGACY_FEE, legacy_fees
from app.config import get_settings
from app.db import today
from app.models import (
    Batch,
    CashMovement,
    Category,
    Customer,
    ExpenseCategory,
    JournalEntry,
    JournalLine,
    Product,
    Purchase,
    PurchaseLine,
    Sale,
    SaleLine,
    SaleReturn,
    SaleReturnLine,
    StockCount,
    StockCountLine,
    StockMove,
    Supplier,
    User,
    Writeoff,
    WriteoffLine,
)
from app.money import share as money_share
from app.reportdoc import Report, Stat, Stats, Table
from app.routers.cash import KIND_LABELS, METHOD_LABELS, TAX_LABELS
from app.stock import value_of

SECTIONS: dict[str, str] = {
    "sales": "Sotuvlar",
    "receipts": "Cheklar",
    "money": "Pul va xarajatlar",
    "suppliers": "Yetkazib beruvchilar va kirim",
    "counts": "Inventarizatsiya",
    "writeoffs": "Hisobdan chiqarish",
    "customers": "Mijozlar",
    "stock": "Ombor",
}
WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
PAY = {"cash": "Naqd", "card": "Karta", "transfer": "O'tkazma", "credit": "Nasiya"}
CHECK_BUCKETS = [
    (10_000, "10 ming gacha"),
    (50_000, "10–50 ming"),
    (100_000, "50–100 ming"),
    (250_000, "100–250 ming"),
    (500_000, "250–500 ming"),
    (None, "500 mingdan ortiq"),
]


# ---------------------------------------------------------------- yordamchilar


def bounds(d1: date, d2: date) -> tuple[datetime, datetime]:
    return datetime.combine(d1, datetime.min.time()), datetime.combine(d2 + timedelta(days=1), datetime.min.time())


def previous(d1: date, d2: date) -> tuple[date, date]:
    """Oldingi xuddi shunday uzunlikdagi davr (1–30 noyabr → 2–31 oktabr)."""
    n = (d2 - d1).days + 1
    return d1 - timedelta(days=n), d1 - timedelta(days=1)


def days(d1: date, d2: date) -> list[str]:
    return [(d1 + timedelta(days=i)).isoformat() for i in range((d2 - d1).days + 1)]


def pct(part: float, whole: float) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


def kpi(
    key: str,
    label: str,
    value,
    kind: str = "money",
    prev=None,
    *,
    invert: bool = False,
    hint: str = "",
    spark: str = "",
) -> dict:
    """``spark`` — shu bo'limdagi kunlik qator kaliti: KPI kartasida kichik grafik (trend) chiziladi."""
    return {
        "key": key,
        "label": label,
        "value": value,
        "kind": kind,
        "prev": prev,
        "invert": invert,
        "hint": hint,
        "spark": spark,
    }


def gauge(kpi_key: str, good: float, warn: float, *, invert: bool = False, max_value: float = 100) -> dict:
    """Ko'rsatkich halqasi: KPI qiymati me'yor bilan (good / warn chegaralari). invert — kichigi yaxshi."""
    return {"kpi": kpi_key, "good": good, "warn": warn, "invert": invert, "max": max_value}


def share_rows(items: dict[str, float] | list[tuple[str, float]], limit: int = 12, hints: dict | None = None) -> list:
    pairs = sorted((kv for kv in (items.items() if isinstance(items, dict) else items) if kv[1]), key=lambda x: -x[1])
    total = sum(v for _, v in pairs if v > 0)
    rows = [{"name": k, "value": v, "share": pct(v, total), "hint": (hints or {}).get(k, "")} for k, v in pairs[:limit]]
    rest = sum(v for _, v in pairs[limit:])
    if rest:
        rows.append({"name": f"Boshqalar ({len(pairs) - limit})", "value": rest, "share": pct(rest, total), "hint": ""})
    return rows


def breakdown(key: str, title: str, rows: list, kind: str = "money", chart: str = "bars") -> dict:
    return {"key": key, "title": title, "kind": kind, "chart": chart, "rows": rows}


def table(key: str, title: str, columns: list[tuple[str, str]], rows: list[list], totals: list | None = None) -> dict:
    return {
        "key": key,
        "title": title,
        "columns": [{"label": c, "kind": k} for c, k in columns],
        "rows": rows,
        "totals": totals,
    }


def series(key: str, label: str, values: dict[str, float], d1: date, d2: date, kind: str = "money", prev=None) -> dict:
    out = {
        "key": key,
        "label": label,
        "kind": kind,
        "points": [{"date": d, "value": values.get(d, 0)} for d in days(d1, d2)],
    }
    if prev is not None:
        p1, p2 = previous(d1, d2)
        out["prev"] = [{"date": d, "value": prev.get(d, 0)} for d in days(p1, p2)]
    return out


def money(v: float) -> str:
    return reportdoc.fmt(round(v), "money", unit=True)


def best_day(values: dict[str, float], d1: date, d2: date) -> tuple[str, float] | None:
    full = {d: values.get(d, 0) for d in days(d1, d2)}
    if not full or max(full.values()) <= 0:
        return None
    d = max(full, key=lambda k: full[k])
    return d, full[d]


def ddmm(iso_day: str) -> str:
    return f"{iso_day[8:10]}.{iso_day[5:7]}"


async def _names(session) -> dict[int, str]:
    return dict(
        (await session.execute(select(User.id, func.coalesce(func.nullif(User.full_name, ""), User.username)))).all()
    )


async def _categories(session) -> tuple[dict[int, str], dict[int, int | None]]:
    cats = dict((await session.execute(select(Category.id, Category.name))).all())
    prod_cat = dict((await session.execute(select(Product.id, Product.category_id))).all())
    return cats, prod_cat


# ---------------------------------------------------------------- sotuv asosi


async def _sales_core(session, d1: date, d2: date) -> dict:
    """Davr bo'yicha sotuv yig'indilari (KPI va oldingi davr bilan solishtirish uchun)."""
    start, end = bounds(d1, d2)
    sales = (
        await session.execute(
            select(
                Sale.id, Sale.created_at, Sale.user_id, Sale.customer_id, Sale.total, Sale.discount, Sale.cost_total,
                Sale.paid_cash, Sale.paid_card, Sale.paid_transfer, Sale.paid_credit, Sale.subtotal, Sale.vat_total,
            ).where(Sale.created_at >= start, Sale.created_at < end)
        )
    ).all()  # fmt: skip
    returns = (
        await session.execute(
            select(
                SaleReturn.created_at, SaleReturn.user_id, SaleReturn.total, SaleReturn.cost_total, SaleReturn.is_void,
                SaleReturn.paid_cash, SaleReturn.paid_card, SaleReturn.paid_transfer, SaleReturn.paid_credit,
                SaleReturn.reason, SaleReturn.number, Sale.number, Sale.customer_id, SaleReturn.vat_total,
            )
            .join(Sale, Sale.id == SaleReturn.sale_id)
            .where(SaleReturn.created_at >= start, SaleReturn.created_at < end)
        )
    ).all()  # fmt: skip
    revenue = sum(s.total for s in sales)
    back = sum(r.total for r in returns)
    cost = sum(s.cost_total for s in sales) - sum(r.cost_total for r in returns)
    vat = sum(s.vat_total for s in sales) - sum(r.vat_total for r in returns)
    net = revenue - back
    return {
        "sales": sales,
        "returns": returns,
        "count": len(sales),
        "revenue": revenue,
        "returnsTotal": back,
        "discount": sum(s.discount for s in sales),
        "net": net,
        "cost": cost,
        "profit": net - vat - cost,
        "vat": vat,
    }


async def _lines(session, d1: date, d2: date) -> tuple[list, list]:
    start, end = bounds(d1, d2)
    sold = (
        await session.execute(
            select(
                SaleLine.product_id, SaleLine.name, SaleLine.unit_name, SaleLine.qty, SaleLine.total, SaleLine.cost,
                SaleLine.discount, SaleLine.sale_id, SaleLine.vat,
            )
            .join(Sale, Sale.id == SaleLine.sale_id)
            .where(Sale.created_at >= start, Sale.created_at < end)
        )
    ).all()  # fmt: skip
    back = (
        await session.execute(
            select(SaleLine.product_id, SaleLine.name, SaleLine.unit_name, SaleReturnLine.qty, SaleReturnLine.total, SaleReturnLine.cost, SaleReturnLine.vat)
            .join(SaleLine, SaleLine.id == SaleReturnLine.line_id)
            .join(SaleReturn, SaleReturn.id == SaleReturnLine.return_id)
            .where(SaleReturn.created_at >= start, SaleReturn.created_at < end)
        )
    ).all()  # fmt: skip
    return sold, back


# ---------------------------------------------------------------- 1. Sotuvlar


async def sales(session, d1: date, d2: date) -> dict:
    cur = await _sales_core(session, d1, d2)
    p1, p2 = previous(d1, d2)
    old = await _sales_core(session, p1, p2)
    names = await _names(session)
    cats, prod_cat = await _categories(session)
    sold, back = await _lines(session, d1, d2)

    daily_net: dict[str, float] = defaultdict(int)
    daily_profit: dict[str, float] = defaultdict(int)
    for s in cur["sales"]:
        d = s.created_at.date().isoformat()
        daily_net[d] += s.total
        daily_profit[d] += s.total - s.vat_total - s.cost_total
    for r in cur["returns"]:
        d = r.created_at.date().isoformat()
        daily_net[d] -= r.total
        daily_profit[d] -= r.total - r.vat_total - r.cost_total
    prev_net: dict[str, float] = defaultdict(int)
    for s in old["sales"]:
        prev_net[s.created_at.date().isoformat()] += s.total
    for r in old["returns"]:
        prev_net[r.created_at.date().isoformat()] -= r.total

    products: dict[tuple[int, str], dict] = {}
    by_cat: dict[str, float] = defaultdict(int)
    qty_total = 0
    for pid, name, unit, qty, total, cost, _disc, _sid, vat in sold:
        p = products.setdefault((pid, unit), {"name": f"{name} ({unit})", "vat": 0, "qty": 0, "revenue": 0, "cost": 0, "lines": 0})
        p["qty"] += qty
        p["revenue"] += total
        p["cost"] += cost
        p["vat"] += vat
        p["lines"] += 1
        qty_total += qty
        by_cat[cats.get(prod_cat.get(pid) or 0, "Kategoriyasiz")] += total
    for pid, name, unit, qty, total, cost, vat in back:
        p = products.setdefault((pid, unit), {"name": f"{name} ({unit})", "vat": 0, "qty": 0, "revenue": 0, "cost": 0, "lines": 0})
        p["qty"] -= qty
        p["revenue"] -= total
        p["cost"] -= cost
        p["vat"] -= vat
        qty_total -= qty
        by_cat[cats.get(prod_cat.get(pid) or 0, "Kategoriyasiz")] -= total
    for p in products.values():
        p["profit"] = p["revenue"] - p["vat"] - p["cost"]
        p["margin"] = pct(p["profit"], p["revenue"] - p["vat"])

    by_pay: dict[str, float] = defaultdict(int)
    by_cashier: dict[str, float] = defaultdict(int)
    by_hour = [0] * 24
    by_weekday = [0] * 7
    for s in cur["sales"]:
        for m, label in PAY.items():
            by_pay[label] += getattr(s, f"paid_{m}")
        by_cashier[names.get(s.user_id or 0, "—")] += s.total
        by_hour[s.created_at.hour] += s.total
        by_weekday[s.created_at.weekday()] += s.total
    for r in cur["returns"]:
        for m, label in PAY.items():
            by_pay[label] -= getattr(r, f"paid_{m}")
        by_cashier[names.get(r.user_id or 0, "—")] -= r.total
        by_hour[r.created_at.hour] -= r.total
        by_weekday[r.created_at.weekday()] -= r.total

    n, net, profit = cur["count"], cur["net"], cur["profit"]
    avg = money_share(net, 1, n)
    old_avg = money_share(old["net"], 1, old["count"])
    kpis = [
        kpi("net", "Sof sotuv", net, prev=old["net"], hint="sotuv − qaytarish", spark="net"),
        kpi("profit", "Yalpi foyda", profit, prev=old["profit"], spark="profit"),
        kpi("margin", "Marja", pct(profit, net - cur["vat"]), "pct", prev=pct(old["profit"], old["net"] - old["vat"])),
        kpi("count", "Cheklar", n, "int", prev=old["count"]),
        kpi("avg", "O‘rtacha sof chek", avg, prev=old_avg, hint="qaytarishlar ayirilgan"),
        kpi("qty", "Sotilgan miqdor", qty_total, "num", hint="barcha birliklarda"),
        kpi(
            "discount",
            "Chegirma",
            cur["discount"],
            prev=old["discount"],
            invert=True,
            hint=f"{pct(cur['discount'], cur['revenue'] + cur['discount'])}% sotuvdan",
        ),
        kpi(
            "returns",
            "Qaytarish",
            cur["returnsTotal"],
            prev=old["returnsTotal"],
            invert=True,
            hint=f"{pct(cur['returnsTotal'], cur['revenue'])}% sotuvdan",
        ),
    ]
    top = sorted(products.values(), key=lambda p: -p["revenue"])
    top_profit = sorted(products.values(), key=lambda p: -p["profit"])
    weak = sorted((p for p in products.values() if p["revenue"] > 0), key=lambda p: p["margin"])
    facts = []
    bd = best_day(daily_net, d1, d2)
    if bd:
        facts.append({"tone": "ok", "text": f"Eng yaxshi kun — {ddmm(bd[0])}: {money(bd[1])} sof sotuv"})
    if any(by_hour):
        h = max(range(24), key=lambda i: by_hour[i])
        facts.append(
            {
                "tone": "info",
                "text": f"Eng ko'p tushum soati — {h:02d}:00–{h + 1:02d}:00 ({pct(by_hour[h], sum(by_hour))}%)",
            }
        )
    if any(by_weekday):
        w = max(range(7), key=lambda i: by_weekday[i])
        facts.append({"tone": "info", "text": f"Eng savdoli hafta kuni — {WEEKDAYS[w].lower()}"})
    if top and net:
        facts.append(
            {
                "tone": "info",
                "text": f"Eng ko'p sotilgan tovar — {top[0]['name']}: {pct(top[0]['revenue'], net)}% tushum",
            }
        )
        share10 = pct(sum(p["revenue"] for p in top[:10]), net)
        facts.append({"tone": "info", "text": f"Top-10 tovar tushumning {share10}% ini beradi"})
    if old["net"]:
        g = pct(net - old["net"], old["net"])
        facts.append(
            {
                "tone": "ok" if g >= 0 else "bad",
                "text": f"Oldingi davrga nisbatan sof sotuv {'+' if g >= 0 else ''}{g}%",
            }
        )
    negative = [p for p in products.values() if p["revenue"] > 0 and p["profit"] < 0]
    if negative:
        facts.append(
            {"tone": "bad", "text": f"{len(negative)} ta tovar tannarxdan arzon sotilgan — narxlarni tekshiring"}
        )
    if cur["revenue"] and pct(cur["returnsTotal"], cur["revenue"]) > 5:
        facts.append({"tone": "warn", "text": f"Qaytarish ulushi yuqori: {pct(cur['returnsTotal'], cur['revenue'])}%"})
    if not n:
        facts = [{"tone": "info", "text": "Bu davrda sotuv bo'lmagan"}]
    product_cols = [
        ("Tovar", "text"),
        ("Miqdor", "num"),
        ("Tushum", "money"),
        ("Tannarx", "money"),
        ("Foyda", "money"),
        ("Marja %", "pct"),
        ("Ulush %", "pct"),
    ]

    def prow(p):
        return [p["name"], p["qty"], p["revenue"], p["cost"], p["profit"], p["margin"], pct(p["revenue"], net)]

    return {
        "kpis": kpis,
        "series": [
            series("net", "Sof sotuv", daily_net, d1, d2, prev=prev_net),
            series("profit", "Yalpi foyda", daily_profit, d1, d2),
        ],
        "breakdowns": [
            breakdown("category", "Kategoriyalar", share_rows(by_cat, 8), chart="treemap"),
            breakdown("payment", "To'lov turi", share_rows(by_pay), chart="strip"),
            breakdown("cashier", "Kassirlar", share_rows(by_cashier)),
            breakdown(
                "hour",
                "Soatlar bo'yicha tushum",
                [
                    {"name": f"{h:02d}", "value": v, "share": pct(v, sum(by_hour)), "hint": ""}
                    for h, v in enumerate(by_hour)
                ],
                chart="columns",
            ),
            breakdown(
                "weekday",
                "Hafta kunlari",
                [
                    {"name": WEEKDAYS[i][:2], "value": v, "share": pct(v, sum(by_weekday)), "hint": WEEKDAYS[i]}
                    for i, v in enumerate(by_weekday)
                ],
                chart="columns",
            ),
        ],
        "heatmap": None,
        "tables": [
            table(
                "top",
                "Eng ko'p sotilgan 25 tovar (tushum bo'yicha)",
                product_cols,
                [prow(p) for p in top[:25]],
                [
                    "Jami (barcha tovarlar)",
                    qty_total,
                    cur["revenue"] - cur["returnsTotal"],
                    cur["cost"],
                    profit,
                    pct(profit, net - cur["vat"]),
                    100.0,
                ],
            ),
            table("profit", "Eng ko'p foyda keltirgan 15 tovar", product_cols, [prow(p) for p in top_profit[:15]]),
            table("weak", "Marjasi eng past 15 tovar", product_cols, [prow(p) for p in weak[:15]]),
        ],
        "facts": facts,
    }


# ---------------------------------------------------------------- 2. Cheklar


async def receipts(session, d1: date, d2: date) -> dict:
    cur = await _sales_core(session, d1, d2)
    p1, p2 = previous(d1, d2)
    old = await _sales_core(session, p1, p2)
    names = await _names(session)
    start, end = bounds(d1, d2)
    line_counts = dict(
        (
            await session.execute(
                select(SaleLine.sale_id, func.count())
                .join(Sale, Sale.id == SaleLine.sale_id)
                .where(Sale.created_at >= start, Sale.created_at < end)
                .group_by(SaleLine.sale_id)
            )
        ).all()
    )
    fiscal_pending = int(
        await session.scalar(
            select(func.count())
            .select_from(Sale)
            .where(
                Sale.created_at >= start,
                Sale.created_at < end,
                Sale.status != "void",
                Sale.fiscal_status.in_(("pending", "error")),
            )
        )
        or 0
    )
    sales_rows = cur["sales"]
    totals = sorted(s.total for s in sales_rows)
    n = len(totals)
    heat = [[0] * 24 for _ in range(7)]
    daily_count: dict[str, float] = defaultdict(int)
    daily_sum: dict[str, float] = defaultdict(int)
    buckets: dict[str, float] = {label: 0 for _, label in CHECK_BUCKETS}
    cashier: dict[str, list[int]] = defaultdict(list)
    pay_count: dict[str, float] = defaultdict(int)
    mixed = 0
    for s in sales_rows:
        heat[s.created_at.weekday()][s.created_at.hour] += 1
        d = s.created_at.date().isoformat()
        daily_count[d] += 1
        daily_sum[d] += s.total
        for limit, label in CHECK_BUCKETS:
            if limit is None or s.total < limit:
                buckets[label] += 1
                break
        cashier[names.get(s.user_id or 0, "—")].append(s.total)
        used = [label for m, label in PAY.items() if getattr(s, f"paid_{m}") > 0]
        for label in used:
            pay_count[label] += 1
        mixed += len(used) > 1
    daily_avg = {d: money_share(daily_sum[d], 1, c) for d, c in daily_count.items() if c}
    old_count: dict[str, float] = defaultdict(int)
    for s in old["sales"]:
        old_count[s.created_at.date().isoformat()] += 1
    lines_avg = round(sum(line_counts.values()) / n, 2) if n else 0
    with_discount = sum(1 for s in sales_rows if s.discount > 0)
    on_credit = sum(1 for s in sales_rows if s.paid_credit > 0)
    voids = [r for r in cur["returns"] if r.is_void]
    refunds = [r for r in cur["returns"] if not r.is_void]
    avg = money_share(sum(totals), 1, n)
    old_avg = money_share(sum(s.total for s in old["sales"]), 1, old["count"])
    kpis = [
        kpi("count", "Cheklar soni", n, "int", prev=old["count"], spark="count"),
        kpi("avg", "Chek o‘rtachasi", avg, prev=old_avg, spark="avg", hint="qaytarishdan oldin"),
        kpi("median", "Median chek", money_share(totals[n // 2] + totals[(n - 1) // 2], 1, 2) if totals else 0, hint="cheklarning yarmi shundan kichik"),
        kpi("max", "Eng katta chek", max(totals) if totals else 0),
        kpi("lines", "Chekdagi tovar turi", lines_avg, "num", hint="o'rtacha qator"),
        kpi("perDay", "Kuniga chek", round(n / ((d2 - d1).days + 1), 1), "num"),
        kpi("discounted", "Chegirmali cheklar", with_discount, "int", hint=f"{pct(with_discount, n)}%"),
        kpi(
            "returns",
            "Qaytarish / bekor",
            len(refunds) + len(voids),
            "int",
            prev=len(old["returns"]),
            invert=True,
            hint=f"{len(voids)} ta bekor qilingan",
        ),
    ]
    facts = []
    if n:
        peak = max(((d, h) for d in range(7) for h in range(24)), key=lambda x: heat[x[0]][x[1]])
        facts.append(
            {
                "tone": "info",
                "text": f"Xaridorlar eng ko'p keladigan vaqt — {WEEKDAYS[peak[0]].lower()}, {peak[1]:02d}:00",
            }
        )
        quiet = [h for h in range(8, 21) if sum(heat[d][h] for d in range(7)) == 0]
        if quiet and (d2 - d1).days >= 6:  # bir-ikki kunlik davrda bo'sh soat — tasodif, xulosa emas
            facts.append(
                {
                    "tone": "info",
                    "text": "Ish vaqtida chek bo'lmagan soatlar: " + ", ".join(f"{h:02d}:00" for h in quiet[:6]),
                }
            )
        big = max(buckets, key=lambda k: buckets[k])
        facts.append({"tone": "info", "text": f"Ko'p uchraydigan chek — {big} so'm ({pct(buckets[big], n)}%)"})
        if mixed:
            facts.append({"tone": "info", "text": f"{mixed} ta chek aralash to'lov bilan (masalan, naqd + karta)"})
        if on_credit:
            facts.append({"tone": "warn", "text": f"{on_credit} ta chek nasiyaga berilgan ({pct(on_credit, n)}%)"})
    if fiscal_pending:
        facts.append(
            {"tone": "bad", "text": f"{fiscal_pending} ta chek fiskal apparatda urilmagan — Kassa → Urilmagan cheklar"}
        )
    if voids:
        facts.append({"tone": "warn", "text": f"{len(voids)} ta chek bekor qilingan — sababini jurnalda tekshiring"})
    if not n:
        facts = [{"tone": "info", "text": "Bu davrda chek bo'lmagan"}]
    big_checks = sorted(sales_rows, key=lambda s: -s.total)[:20]
    numbers = dict(
        (
            await session.execute(select(Sale.id, Sale.number).where(Sale.id.in_([s.id for s in big_checks] or [0])))
        ).all()
    )
    cashier_rows = sorted(
        ([k, len(v), sum(v), money_share(sum(v), 1, len(v)), max(v) if v else 0] for k, v in cashier.items()),
        key=lambda r: -r[2],
    )
    return {
        "kpis": kpis,
        "series": [
            series("count", "Cheklar soni", daily_count, d1, d2, "int", prev=old_count),
            series("avg", "O‘rtacha chek (qaytarishdan oldin)", daily_avg, d1, d2),
        ],
        "breakdowns": [
            breakdown(
                "size",
                "Chek summasi bo'yicha taqsimot",
                [{"name": k, "value": v, "share": pct(v, n), "hint": ""} for k, v in buckets.items()],
                "int",
                chart="columns",
            ),
            breakdown("payment", "To'lov usuli (cheklar soni)", share_rows(pay_count), "int", chart="strip"),
            breakdown(
                "clock",
                "Sutka davomida cheklar",
                [
                    {"name": f"{h:02d}", "value": c, "share": pct(c, n), "hint": f"{h:02d}:00–{h + 1:02d}:00"}
                    for h, c in enumerate(sum(heat[d][h] for d in range(7)) for h in range(24))
                ],
                "int",
                chart="clock",
            ),
        ],
        "heatmap": heat,
        "tables": [
            table(
                "cashiers",
                "Kassirlar bo'yicha cheklar",
                [
                    ("Kassir", "text"),
                    ("Cheklar", "int"),
                    ("Summa", "money"),
                    ("O'rtacha", "money"),
                    ("Eng katta", "money"),
                ],
                cashier_rows,
            ),
            table(
                "big",
                "Eng katta 20 chek",
                [
                    ("Chek", "text"),
                    ("Vaqt", "datetime"),
                    ("Kassir", "text"),
                    ("Summa", "money"),
                    ("Chegirma", "money"),
                    ("Nasiya", "money"),
                ],
                [
                    [
                        numbers.get(s.id, s.id),
                        s.created_at,
                        names.get(s.user_id or 0, "—"),
                        s.total,
                        s.discount,
                        s.paid_credit,
                    ]
                    for s in big_checks
                ],
            ),
            table(
                "returns",
                "Qaytarish va bekor qilishlar",
                [
                    ("Hujjat", "text"),
                    ("Chek", "text"),
                    ("Vaqt", "datetime"),
                    ("Turi", "text"),
                    ("Summa", "money"),
                    ("Sabab", "text"),
                    ("Xodim", "text"),
                ],
                [
                    [
                        r[10],
                        r[11],
                        r.created_at,
                        "Bekor" if r.is_void else "Qaytarish",
                        r.total,
                        r.reason or "—",
                        names.get(r.user_id or 0, "—"),
                    ]
                    for r in sorted(cur["returns"], key=lambda r: r.created_at, reverse=True)[:100]
                ],
            ),
        ],
        "facts": facts,
    }


# ---------------------------------------------------------------- 3. Pul va xarajatlar

async def _moves(session, d1: date, d2: date) -> list:
    start, end = bounds(d1, d2)
    moves = (
        await session.execute(
            select(CashMovement.created_at, CashMovement.account, CashMovement.method, CashMovement.amount, CashMovement.kind,
                   CashMovement.category_id, CashMovement.tax_type, CashMovement.note, CashMovement.user_id)
            .where(CashMovement.created_at >= start, CashMovement.created_at < end)
        )
    ).all()  # fmt: skip
    for fee in await session.execute(legacy_fees(start, end)):
        # Eski guruhdagi komissiya tranzitdan allaqachon yechilgan. Faqat
        # tashqi oqim hisobiga qo‘shamiz, hisob qoldig‘idan qayta ayirmaymiz.
        moves.append(SimpleNamespace(
            created_at=fee.created_at, account=None, method=fee.method, amount=-fee.fee,
            kind="expense", category_id=-1, tax_type=None, note=fee.note, user_id=fee.user_id,
        ))
    return moves


async def money_section(session, d1: date, d2: date) -> dict:
    moves = await _moves(session, d1, d2)
    p1, p2 = previous(d1, d2)
    old = await _moves(session, p1, p2)
    names = await _names(session)
    cats = dict((await session.execute(select(ExpenseCategory.id, ExpenseCategory.name))).all())
    cats[-1] = LEGACY_FEE
    start, _end = bounds(d1, d2)
    opening = dict(
        (
            await session.execute(
                select(CashMovement.account, func.coalesce(func.sum(CashMovement.amount), 0))
                .where(CashMovement.created_at < start)
                .group_by(CashMovement.account)
            )
        ).all()
    )

    def totals(rows):
        inc = sum(m.amount for m in rows if m.amount > 0 and m.kind not in INTERNAL)
        out = -sum(m.amount for m in rows if m.amount < 0 and m.kind not in INTERNAL)
        exp = -sum(m.amount for m in rows if m.kind == "expense")
        return inc, out, exp

    inc, out, exp = totals(moves)
    o_inc, o_out, o_exp = totals(old)
    revenue = (await _sales_core(session, d1, d2))["net"]
    daily_in: dict[str, float] = defaultdict(int)
    daily_out: dict[str, float] = defaultdict(int)
    balance_change: dict[str, float] = defaultdict(int)
    by_cat: dict[str, float] = defaultdict(int)
    in_kind: dict[str, float] = defaultdict(int)
    out_kind: dict[str, float] = defaultdict(int)
    by_method: dict[str, float] = defaultdict(int)
    taxes: dict[str, float] = defaultdict(int)
    for m in moves:
        d = m.created_at.date().isoformat()
        if m.account:
            balance_change[d] += m.amount
        if m.kind in INTERNAL:
            continue
        label = KIND_LABELS.get(m.kind, m.kind)
        if m.amount > 0:
            daily_in[d] += m.amount
            in_kind[label] += m.amount
            by_method[METHOD_LABELS.get(m.method, m.method)] += m.amount
        else:
            daily_out[d] -= m.amount
            out_kind[label] -= m.amount
        if m.kind == "expense":
            by_cat[cats.get(m.category_id or 0, "Boshqa")] -= m.amount
        if m.kind == "tax":
            taxes[TAX_LABELS.get(m.tax_type or "", "Boshqa")] -= m.amount
    running = sum(opening.values())
    balance: dict[str, float] = {}
    for d in days(d1, d2):
        running += balance_change.get(d, 0)
        balance[d] = running
    closing = {acc: opening.get(acc, 0) + sum(m.amount for m in moves if m.account == acc) for acc in ("cash", "bank", "transit")}
    supplier = -sum(m.amount for m in moves if m.kind in ("supplier_payment", "purchase") and m.amount < 0)
    tax_paid = sum(taxes.values())
    kpis = [
        kpi("in", "Kirim (tushum)", inc, prev=o_inc, spark="in"),
        kpi("out", "Chiqim", out, prev=o_out, invert=True, spark="out"),
        kpi("flow", "Sof pul oqimi", inc - out, prev=o_inc - o_out),
        kpi("expense", "Xarajatlar", exp, prev=o_exp, invert=True, hint=f"sotuvning {pct(exp, revenue)}%"),
        kpi("cash", "Kassa qoldig'i", closing["cash"], hint="davr oxirida"),
        kpi("bank", "Bank", closing["bank"], hint="5110 · davr oxirida"),
        kpi("transit", "Yo‘ldagi pul", closing["transit"], hint="5710 · karta va o‘tkazma"),
        kpi("closing", "Jami pul qoldig‘i", sum(closing.values()), hint="kassa + bank + yo‘lda"),
        *([kpi("salary", "Ish haqi va avans", -sum(m.amount for m in moves if m.kind in ("salary", "advance")), invert=True)]
          if get_settings().payroll_enabled else []),
        kpi("supplier", "Yetkazib beruvchilarga", supplier),
        kpi("tax", "Soliqlar to'landi", tax_paid),
    ]
    facts = []
    if exp and by_cat:
        top_cat = max(by_cat, key=lambda k: by_cat[k])
        facts.append(
            {
                "tone": "info",
                "text": f"Eng katta xarajat — {top_cat}: {money(by_cat[top_cat])} ({pct(by_cat[top_cat], exp)}%)",
            }
        )
    if revenue and pct(exp, revenue) > 25:
        facts.append(
            {"tone": "warn", "text": f"Xarajatlar sotuvning {pct(exp, revenue)}% ini tashkil qilyapti — yuqori"}
        )
    if o_exp and exp > o_exp * 1.2:
        facts.append({"tone": "warn", "text": f"Xarajatlar oldingi davrdan {pct(exp - o_exp, o_exp)}% ga oshgan"})
    grew = "ko'paydi" if inc >= out else "kamaydi"
    facts.append(
        {
            "tone": "ok" if inc >= out else "bad",
            "text": f"Davr bo'yicha pul {grew}: {money(abs(inc - out))}",
        }
    )
    if min(closing.values()) < 0:
        facts.append(
            {"tone": "bad", "text": "Qoldiq manfiy — boshlang'ich qoldiq yoki to'lovlar kiritilmagan bo'lishi mumkin"}
        )
    biggest = sorted((m for m in moves if m.kind == "expense"), key=lambda m: m.amount)[:20]
    kind_rows = []
    for kind in sorted({m.kind for m in moves if m.kind not in INTERNAL}):
        rows = [m for m in moves if m.kind == kind]
        kind_rows.append(
            [
                KIND_LABELS.get(kind, kind),
                len(rows),
                sum(m.amount for m in rows if m.amount > 0),
                -sum(m.amount for m in rows if m.amount < 0),
            ]
        )
    kind_rows.sort(key=lambda r: -(r[2] + r[3]))
    return {
        "kpis": kpis,
        "series": [
            series("in", "Kirim", daily_in, d1, d2),
            series("out", "Chiqim", daily_out, d1, d2),
            series("balance", "Kassa + bank + yo‘ldagi pul", balance, d1, d2),
        ],
        "breakdowns": [
            breakdown("expense", "Xarajatlar turlari", share_rows(by_cat, 10), chart="donut"),
            breakdown("out", "Chiqim qayerga ketdi", share_rows(out_kind, 10)),
            breakdown("in", "Kirim manbalari", share_rows(in_kind, 10)),
            breakdown("method", "Kirim usuli", share_rows(by_method), chart="strip"),
            breakdown("tax", "To'langan soliqlar", share_rows(taxes)),
        ],
        "heatmap": None,
        "tables": [
            table(
                "kinds",
                "Operatsiyalar (ichki o‘tkazmalardan tashqari)",
                [("Turi", "text"), ("Soni", "int"), ("Kirim", "money"), ("Chiqim", "money")],
                kind_rows,
                ["Jami", sum(r[1] for r in kind_rows), inc, out],
            ),
            table(
                "biggest",
                "Eng katta 20 xarajat",
                [("Vaqt", "datetime"), ("Turi", "text"), ("Summa", "money"), ("Izoh", "text"), ("Xodim", "text")],
                [
                    [
                        m.created_at,
                        cats.get(m.category_id or 0, "Boshqa"),
                        -m.amount,
                        m.note or "—",
                        names.get(m.user_id or 0, "—"),
                    ]
                    for m in biggest
                ],
            ),
        ],
        "facts": facts,
    }


# ---------------------------------------------------------------- 4. Yetkazib beruvchilar va kirim


async def suppliers(session, d1: date, d2: date) -> dict:
    start, end = bounds(d1, d2)
    p1, p2 = previous(d1, d2)
    ps, pe = bounds(p1, p2)

    async def posted(s, e):
        return (
            await session.execute(
                select(Purchase.id, Purchase.supplier_id, Purchase.total, Purchase.posted_at, Purchase.number)
                .where(Purchase.status == "posted", Purchase.kind == "purchase", Purchase.posted_at >= s, Purchase.posted_at < e)
            )
        ).all()  # fmt: skip

    cur, old = await posted(start, end), await posted(ps, pe)
    sup = {s.id: s for s in (await session.scalars(select(Supplier))).all()}
    paid_rows = (
        await session.execute(
            select(CashMovement.supplier_id, func.coalesce(func.sum(-CashMovement.amount), 0))
            .where(CashMovement.kind.in_(("supplier_payment", "purchase")), CashMovement.created_at >= start, CashMovement.created_at < end)
            .group_by(CashMovement.supplier_id)
        )
    ).all()  # fmt: skip
    paid = {k: int(v) for k, v in paid_rows}
    returned_rows = (
        await session.execute(
            select(Writeoff.supplier_id, func.sum(JournalLine.debit - JournalLine.credit))
            .join(JournalEntry, (JournalEntry.ref_type == "writeoff") & (JournalEntry.ref_id == Writeoff.id))
            .join(JournalLine, (JournalLine.entry_id == JournalEntry.id) & JournalLine.account.in_(("6010", "4310")))
            .where(Writeoff.reason == "supplier_return", Writeoff.created_at >= start, Writeoff.created_at < end)
            .group_by(Writeoff.supplier_id)
        )
    ).all()
    returned = {k: int(v) for k, v in returned_rows}
    last = dict(
        (
            await session.execute(
                select(Purchase.supplier_id, func.max(Purchase.posted_at))
                .where(Purchase.status == "posted")
                .group_by(Purchase.supplier_id)
            )
        ).all()
    )
    drafts = int(await session.scalar(select(func.count()).where(Purchase.status == "draft")) or 0)
    total = sum(p.total for p in cur)
    by_sup: dict[int | None, dict] = defaultdict(lambda: {"count": 0, "sum": 0})
    daily: dict[str, float] = defaultdict(int)
    for p in cur:
        by_sup[p.supplier_id]["count"] += 1
        by_sup[p.supplier_id]["sum"] += p.total
        daily[p.posted_at.date().isoformat()] += p.total
    prev_daily: dict[str, float] = defaultdict(int)
    for p in old:
        prev_daily[p.posted_at.date().isoformat()] += p.total
    debts = sum(max(0, s.debt) for s in sup.values())
    prepaid = -sum(min(0, s.debt) for s in sup.values())
    lines = (
        await session.execute(
            select(Product.name, func.sum(PurchaseLine.qty * PurchaseLine.factor), func.sum(PurchaseLine.total))
            .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
            .join(Product, Product.id == PurchaseLine.product_id)
            .where(Purchase.status == "posted", Purchase.kind == "purchase", Purchase.posted_at >= start, Purchase.posted_at < end)
            .group_by(Product.name)
            .order_by(func.sum(PurchaseLine.total).desc())
            .limit(20)
        )
    ).all()  # fmt: skip
    ids = set(by_sup) | set(paid) | set(returned) | {s.id for s in sup.values() if s.debt}
    sup_rows = []
    for sid in ids:
        s = sup.get(sid or 0)
        sup_rows.append([
            s.name if s else "Ko'rsatilmagan", by_sup[sid]["count"] if sid in by_sup else 0, by_sup[sid]["sum"] if sid in by_sup else 0,
            paid.get(sid, 0), returned.get(sid, 0), s.debt if s else 0, last.get(sid),
        ])  # fmt: skip
    sup_rows.sort(key=lambda r: -(r[2] + max(0, r[5])))
    kpis = [
        kpi("total", "Kirim (xarid) summasi", total, prev=sum(p.total for p in old), spark="purchases"),
        kpi("count", "Kirim hujjatlari", len(cur), "int", prev=len(old)),
        kpi("avg", "O'rtacha kirim", money_share(total, 1, len(cur))),
        kpi("suppliers", "Faol yetkazib beruvchi", len({p.supplier_id for p in cur if p.supplier_id}), "int"),
        kpi("paid", "To'landi", sum(paid.values())),
        kpi("debt", "Bizning qarzimiz (6010)", debts, invert=True, hint="hozirgi holat"),
        kpi("prepaid", "Bo'nak (4310)", prepaid, hint="oldindan to'langan"),
        kpi("returned", "Qaytarildi", sum(returned.values()), invert=True, hint="yetkazib beruvchi bilan hisob-kitob"),
    ]
    facts = []
    if total and by_sup:
        top = max(by_sup, key=lambda k: by_sup[k]["sum"])
        share = pct(by_sup[top]["sum"], total)
        name = sup[top].name if top in sup else "Ko'rsatilmagan"
        facts.append(
            {
                "tone": "warn" if share > 60 else "info",
                "text": f"Eng katta yetkazib beruvchi — {name}: {share}% kirim"
                + (" (bitta manbaga bog'liqlik yuqori)" if share > 60 else ""),
            }
        )
    if debts:
        biggest = max(sup.values(), key=lambda s: s.debt)
        facts.append({"tone": "warn", "text": f"Eng katta qarzimiz — {biggest.name}: {money(biggest.debt)}"})
    if drafts:
        facts.append({"tone": "warn", "text": f"{drafts} ta kirim hujjati qoralama holatida — omborga tushmagan"})
    if not cur:
        facts.append({"tone": "info", "text": "Bu davrda kirim bo'lmagan"})
    return {
        "kpis": kpis,
        "series": [series("purchases", "Kirim summasi", daily, d1, d2, prev=prev_daily)],
        "breakdowns": [
            breakdown(
                "supplier",
                "Yetkazib beruvchilar ulushi",
                share_rows({(sup[k].name if k in sup else "Ko'rsatilmagan"): v["sum"] for k, v in by_sup.items()}, 8),
                chart="treemap",
            ),
            breakdown("debt", "Qarzimiz kimga", share_rows({s.name: s.debt for s in sup.values() if s.debt > 0}, 10)),
        ],
        "heatmap": None,
        "tables": [
            table(
                "suppliers",
                "Yetkazib beruvchilar bo'yicha",
                [
                    ("Yetkazib beruvchi", "text"),
                    ("Kirimlar", "int"),
                    ("Kirim summasi", "money"),
                    ("To'landi", "money"),
                    ("Qaytarildi", "money"),
                    ("Qarz (hozir)", "money"),
                    ("Oxirgi kirim", "datetime"),
                ],
                sup_rows,
                ["Jami", len(cur), total, sum(paid.values()), sum(returned.values()), debts - prepaid, None],
            ),
            table(
                "products",
                "Eng ko'p xarid qilingan 20 tovar",
                [("Tovar", "text"), ("Miqdor", "num"), ("Summa", "money")],
                [[n, int(q or 0), int(s or 0)] for n, q, s in lines],
            ),
        ],
        "facts": facts,
    }


# ---------------------------------------------------------------- 5. Inventarizatsiya


async def counts(session, d1: date, d2: date) -> dict:
    start, end = bounds(d1, d2)
    when = func.coalesce(StockCount.closed_at, StockCount.created_at)
    rows = (
        await session.scalars(
            select(StockCount)
            .where(StockCount.status != "cancelled", when >= start, when < end)
            .order_by(when.desc())
        )
    ).all()
    ids = [c.id for c in rows] or [0]
    closed_ids = {c.id for c in rows if c.status == "closed"}
    old_costs = {(cid, bid): cost for cid, bid, cost in await session.execute(
        select(StockMove.ref_id, StockMove.batch_id, StockMove.cost)
        .where(StockMove.ref_type == "count", StockMove.ref_id.in_(ids))
    )}
    line_rows = (
        await session.execute(
            select(StockCountLine.count_id, StockCountLine.product_id, StockCountLine.expected, StockCountLine.counted, StockCountLine.posted_diff_cost, StockCountLine.batch_id, Product.name, Product.category_id)
            .join(Product, Product.id == StockCountLine.product_id)
            .where(StockCountLine.count_id.in_(ids))
        )
    ).all()  # fmt: skip
    cats = dict((await session.execute(select(Category.id, Category.name))).all())
    names = await _names(session)
    per: dict[int, dict] = defaultdict(lambda: {"lines": 0, "counted": 0, "match": 0, "short": 0, "surplus": 0})
    prod: dict[str, dict] = defaultdict(lambda: {"short": 0, "shortCost": 0, "surplus": 0})
    by_cat: dict[str, float] = defaultdict(int)
    for cid, _pid, expected, counted, posted_cost, batch_id, name, cat in line_rows:
        p = per[cid]
        p["lines"] += 1
        if counted is None or cid not in closed_ids:
            continue
        p["counted"] += 1
        diff = counted - expected
        if diff == 0:
            p["match"] += 1
        elif diff < 0:
            p["short"] += 1
            prod[name]["short"] += -diff
            cost = -int(posted_cost if posted_cost is not None else old_costs.get((cid, batch_id), 0))
            prod[name]["shortCost"] += cost
            by_cat[cats.get(cat or 0, "Kategoriyasiz")] += cost
        else:
            p["surplus"] += 1
            prod[name]["surplus"] += diff
    closed = [c for c in rows if c.status == "closed"]
    shortage = sum(c.shortage_cost for c in closed)
    surplus = sum(c.surplus_cost for c in closed)
    counted = sum(p["counted"] for p in per.values())
    matched = sum(p["match"] for p in per.values())
    accuracy = pct(matched, counted) if counted else None  # sanash bo'lmasa aniqlik noma'lum (0% emas)
    kpis = [
        kpi("done", "Yakunlangan", len(closed), "int"),
        kpi("open", "Ochiq", len(rows) - len(closed), "int", invert=True),
        kpi("lines", "Sanalgan partiya", counted, "int", hint="yakunlangan hujjatlarda"),
        kpi("accuracy", "Aniqlik", accuracy, "pct", hint="hisob bilan mos kelgan qatorlar"),
        kpi("shortage", "Kamomad", shortage, invert=True, hint="tannarxda"),
        kpi("surplus", "Ortiqcha", surplus, hint="tannarxda"),
        kpi("net", "Sof farq", surplus - shortage),
    ]
    facts = []
    if counted:
        facts.append(
            {
                "tone": "ok" if accuracy >= 98 else "warn" if accuracy >= 90 else "bad",
                "text": f"Ombor hisobi aniqligi {accuracy}% ({matched}/{counted} qator mos)",
            }
        )
    if prod:
        worst = max(prod, key=lambda k: prod[k]["shortCost"])
        if prod[worst]["shortCost"]:
            facts.append(
                {
                    "tone": "bad",
                    "text": f"Eng katta kamomad — {worst}: {prod[worst]['short']} birlik ({money(prod[worst]['shortCost'])})",
                }
            )
    if len(rows) - len(closed):
        facts.append(
            {
                "tone": "warn",
                "text": f"{len(rows) - len(closed)} ta inventarizatsiya yakunlanmagan — natija buxgalteriyaga tushmagan",
            }
        )
    if shortage:
        facts.append(
            {
                "tone": "info",
                "text": "Kamomadlar Buxgalteriya → Kamomadlar bo'limida — aybdorni belgilang yoki xarajatga o'tkazing",
            }
        )
    if not rows:
        facts = [
            {
                "tone": "info",
                "text": "Bu davrda inventarizatsiya o'tkazilmagan. Kamida oyda bir marta o'tkazish tavsiya etiladi",
            }
        ]
    top_short = sorted(prod.items(), key=lambda kv: -kv[1]["shortCost"])[:20]
    status = {"open": "Ochiq", "closed": "Yakunlangan"}
    return {
        "kpis": kpis,
        "series": [],
        "breakdowns": [
            breakdown(
                "result",
                "Sanash natijasi (qatorlar)",
                share_rows(
                    {
                        "Mos keldi": matched,
                        "Kam chiqdi": sum(p["short"] for p in per.values()),
                        "Ortiq chiqdi": sum(p["surplus"] for p in per.values()),
                    }
                ),
                "int",
                chart="strip",
            ),
            breakdown("category", "Kamomad kategoriyalar bo'yicha", share_rows(by_cat, 8), chart="donut"),
        ],
        "gauges": [gauge("accuracy", 98, 90)] if counted else [],
        "heatmap": None,
        "tables": [
            table(
                "counts",
                "Inventarizatsiyalar",
                [
                    ("Hujjat", "text"),
                    ("Sana", "datetime"),
                    ("Holat", "text"),
                    ("Qatorlar", "int"),
                    ("Mos", "int"),
                    ("Kam", "int"),
                    ("Ortiq", "int"),
                    ("Kamomad", "money"),
                    ("Ortiqcha", "money"),
                    ("Xodim", "text"),
                ],
                [
                    [
                        c.number,
                        c.closed_at or c.created_at,
                        status.get(c.status, c.status),
                        per[c.id]["lines"],
                        per[c.id]["match"],
                        per[c.id]["short"],
                        per[c.id]["surplus"],
                        c.shortage_cost,
                        c.surplus_cost,
                        names.get(c.user_id or 0, "—"),
                    ]
                    for c in rows
                ],
                [
                    "Jami",
                    None,
                    "",
                    sum(p["lines"] for p in per.values()),
                    matched,
                    sum(p["short"] for p in per.values()),
                    sum(p["surplus"] for p in per.values()),
                    shortage,
                    surplus,
                    "",
                ],
            ),
            table(
                "products",
                "Kamomadi eng katta 20 tovar",
                [("Tovar", "text"), ("Kam", "num"), ("Kamomad", "money"), ("Ortiq", "num")],
                [[k, v["short"], v["shortCost"], v["surplus"]] for k, v in top_short],
            ),
        ],
        "facts": facts,
    }


# ---------------------------------------------------------------- 6. Hisobdan chiqarish


async def writeoffs(session, d1: date, d2: date) -> dict:
    start, end = bounds(d1, d2)
    p1, p2 = previous(d1, d2)
    ps, pe = bounds(p1, p2)
    docs = (
        await session.scalars(
            select(Writeoff)
            .where(Writeoff.created_at >= start, Writeoff.created_at < end)
            .order_by(Writeoff.created_at.desc())
        )
    ).all()
    old_total = int(
        await session.scalar(
            select(func.coalesce(func.sum(Writeoff.total_cost), 0)).where(
                Writeoff.created_at >= ps, Writeoff.created_at < pe, Writeoff.reason != "supplier_return"
            )
        )
        or 0
    )
    ids = [w.id for w in docs] or [0]
    lines = (
        await session.execute(
            select(WriteoffLine.writeoff_id, Product.name, Product.category_id, WriteoffLine.qty, WriteoffLine.cost)
            .join(Product, Product.id == WriteoffLine.product_id)
            .where(WriteoffLine.writeoff_id.in_(ids))
        )
    ).all()
    cats = dict((await session.execute(select(Category.id, Category.name))).all())
    names = await _names(session)
    sup = dict((await session.execute(select(Supplier.id, Supplier.name))).all())
    reason_of = {w.id: w.reason for w in docs}
    losses = [w for w in docs if w.reason != "supplier_return"]
    loss_total = sum(w.total_cost for w in losses)
    returned = sum(w.total_cost for w in docs if w.reason == "supplier_return")
    by_reason: dict[str, float] = defaultdict(int)
    for w in docs:
        by_reason[ops.WRITEOFF_REASONS.get(w.reason, w.reason)] += w.total_cost
    by_cat: dict[str, float] = defaultdict(int)
    prod: dict[str, dict] = defaultdict(lambda: {"qty": 0, "cost": 0, "reasons": set()})
    qty = 0
    for wid, name, cat, q, cost in lines:
        if reason_of.get(wid) == "supplier_return":
            continue
        qty += q
        by_cat[cats.get(cat or 0, "Kategoriyasiz")] += cost
        prod[name]["qty"] += q
        prod[name]["cost"] += cost
        prod[name]["reasons"].add(ops.WRITEOFF_REASONS.get(reason_of.get(wid, ""), ""))
    daily: dict[str, float] = defaultdict(int)
    for w in losses:
        daily[w.created_at.date().isoformat()] += w.total_cost
    revenue = (await _sales_core(session, d1, d2))["net"]
    expired = sum(w.total_cost for w in docs if w.reason == "expired")
    kpis = [
        kpi(
            "loss", "Yo'qotish (tannarxda)", loss_total, prev=old_total, invert=True, hint="qaytarishsiz", spark="loss"
        ),
        kpi("docs", "Hujjatlar", len(docs), "int"),
        kpi("qty", "Chiqarilgan miqdor", qty, "num", hint="barcha birliklarda"),
        kpi("rate", "Sotuvga nisbatan", pct(loss_total, revenue), "pct", invert=True),
        kpi("expired", "Muddati o'tgan", expired, invert=True),
        kpi("returned", "Yetkazib beruvchiga qaytarildi", returned, hint="tovar tannarxida"),
    ]
    facts = []
    if loss_total:
        top = max(by_reason, key=lambda k: by_reason[k] if k != ops.WRITEOFF_REASONS["supplier_return"] else -1)
        facts.append({"tone": "info", "text": f"Asosiy sabab — {top.lower()}: {pct(by_reason[top], loss_total)}%"})
    if expired and loss_total and pct(expired, loss_total) > 40:
        facts.append(
            {
                "tone": "warn",
                "text": "Muddati o'tgan tovar ko'p — Ombor hisobotidagi «muddati yaqin» ro'yxatini haftada bir ko'ring va FEFO tartibida soting",
            }
        )
    if revenue and pct(loss_total, revenue) > 2:
        facts.append(
            {"tone": "bad", "text": f"Yo'qotish sotuvning {pct(loss_total, revenue)}% i — me'yor 1–2% dan yuqori"}
        )
    if old_total and loss_total < old_total:
        facts.append(
            {"tone": "ok", "text": f"Yo'qotish oldingi davrdan {pct(old_total - loss_total, old_total)}% ga kamaydi"}
        )
    if not docs:
        facts = [{"tone": "ok", "text": "Bu davrda hisobdan chiqarish bo'lmagan"}]
    top_prod = sorted(prod.items(), key=lambda kv: -kv[1]["cost"])[:20]
    return {
        "kpis": kpis,
        "series": [series("loss", "Yo'qotish", daily, d1, d2)],
        "breakdowns": [
            breakdown("reason", "Sabablar", share_rows(by_reason), chart="donut"),
            breakdown("category", "Kategoriyalar", share_rows(by_cat, 8), chart="treemap"),
        ],
        "gauges": [gauge("rate", 1, 2, invert=True, max_value=5)] if revenue else [],
        "heatmap": None,
        "tables": [
            table(
                "docs",
                "Hujjatlar",
                [
                    ("Hujjat", "text"),
                    ("Sana", "datetime"),
                    ("Sabab", "text"),
                    ("Summa", "money"),
                    ("Yetkazib beruvchi", "text"),
                    ("Izoh", "text"),
                    ("Xodim", "text"),
                ],
                [
                    [
                        w.number,
                        w.created_at,
                        ops.WRITEOFF_REASONS.get(w.reason, w.reason),
                        w.total_cost,
                        sup.get(w.supplier_id or 0, "—"),
                        w.note or "—",
                        names.get(w.user_id or 0, "—"),
                    ]
                    for w in docs
                ],
                ["Jami", None, "", sum(w.total_cost for w in docs), "", "", ""],
            ),
            table(
                "products",
                "Eng ko'p chiqarilgan 20 tovar",
                [("Tovar", "text"), ("Miqdor", "num"), ("Summa", "money"), ("Sabab", "text")],
                [[k, v["qty"], v["cost"], ", ".join(sorted(r for r in v["reasons"] if r))] for k, v in top_prod],
            ),
        ],
        "facts": facts,
    }


# ---------------------------------------------------------------- 7. Mijozlar


async def customers(session, d1: date, d2: date) -> dict:
    cur = await _sales_core(session, d1, d2)
    start, _ = bounds(d1, d2)
    first = dict(
        (
            await session.execute(
                select(Sale.customer_id, func.min(Sale.created_at))
                .where(Sale.customer_id.is_not(None))
                .group_by(Sale.customer_id)
            )
        ).all()
    )
    custs = {c.id: c for c in (await session.scalars(select(Customer))).all()}
    per: dict[int, dict] = defaultdict(lambda: {"count": 0, "sum": 0, "credit": 0})
    anon = {"count": 0, "sum": 0}
    for s in cur["sales"]:
        if s.customer_id:
            p = per[s.customer_id]
            p["count"] += 1
            p["sum"] += s.total
            p["credit"] += s.paid_credit
        else:
            anon["count"] += 1
            anon["sum"] += s.total
    for r in cur["returns"]:
        if r.customer_id:
            per[r.customer_id]["sum"] -= r.total
        else:
            anon["sum"] -= r.total
    new = [cid for cid in per if first.get(cid) and first[cid] >= start]
    debtors = [c for c in custs.values() if c.debt > 0]
    debt_total = sum(c.debt for c in debtors)
    t = today()
    overdue_days = int((await store.get(session, "customers"))["overdueDays"])
    overdue = [c for c in debtors if c.debt_since and (t - c.debt_since).days >= overdue_days]
    active = sum(1 for v in per.values() if v["count"])
    known_sum = sum(p["sum"] for p in per.values())
    kpis = [
        kpi("active", "Xarid qilgan mijozlar", active, "int", hint="ro'yxatdagi"),
        kpi("new", "Yangi mijozlar", len(new), "int"),
        kpi("repeat", "Qayta kelganlar", sum(1 for p in per.values() if p["count"] > 1), "int"),
        kpi("known", "Ro'yxatdagi mijozlar ulushi", pct(known_sum, known_sum + anon["sum"]), "pct"),
        kpi("avg", "Mijoz boshiga sof xarid", money_share(known_sum, 1, active), hint="sof sotuv / xarid qilgan mijozlar"),
        kpi("debt", "Nasiya qarzi", debt_total, invert=True, hint=f"{len(debtors)} ta mijoz"),
        kpi(
            "overdue",
            f"{overdue_days} kun va undan eski qarz",
            sum(c.debt for c in overdue),
            invert=True,
            hint=f"{len(overdue)} ta mijoz",
        ),
    ]
    top = sorted(per.items(), key=lambda kv: -kv[1]["sum"])[:25]
    facts = []
    if active and known_sum > 0:
        best = top[0]
        facts.append(
            {
                "tone": "info",
                "text": f"Eng faol mijoz — {custs[best[0]].name if best[0] in custs else '—'}: {money(best[1]['sum'])}",
            }
        )
        share = pct(sum(v["sum"] for _, v in top[:10]), known_sum)
        facts.append({"tone": "info", "text": f"Top-10 mijoz ro'yxatdagi mijozlar xaridining {share}% ini beradi"})
    if overdue:
        facts.append(
            {
                "tone": "bad",
                "text": f"{len(overdue)} ta mijozning qarzi kamida {overdue_days} kunlik — {money(sum(c.debt for c in overdue))}",
            }
        )
    if anon["count"] and not active:
        facts.append(
            {
                "tone": "info",
                "text": "Mijozlar ro'yxatga olinmayapti — sodiq xaridorlarni kassada tanlab, chegirma bering",
            }
        )
    t_rows = [
        [
            custs[cid].name if cid in custs else "—",
            custs[cid].phone if cid in custs else "",
            v["count"],
            v["sum"],
            v["credit"],
            custs[cid].debt if cid in custs else 0,
        ]
        for cid, v in top
    ]
    debt_rows = [
        [
            c.name,
            c.phone,
            c.debt,
            c.debt_since,
            (t - c.debt_since).days if c.debt_since else None,
            c.credit_limit or None,
        ]
        for c in sorted(debtors, key=lambda c: -c.debt)[:50]
    ]
    buckets = {"0–30 kun": 0, "31–60 kun": 0, "61–90 kun": 0, "90+ kun": 0}
    for c in debtors:
        age = (t - c.debt_since).days if c.debt_since else 0
        key = "0–30 kun" if age <= 30 else "31–60 kun" if age <= 60 else "61–90 kun" if age <= 90 else "90+ kun"
        buckets[key] += c.debt
    return {
        "kpis": kpis,
        "series": [],
        "breakdowns": [
            breakdown(
                "debtAge",
                "Qarzlar muddati bo'yicha",
                [{"name": k, "value": v, "share": pct(v, debt_total), "hint": ""} for k, v in buckets.items()],
                chart="strip",
            ),
            breakdown(
                "type",
                "Xaridorlar",
                share_rows({"Ro'yxatdagi mijozlar": known_sum, "Oddiy xaridorlar": anon["sum"]}),
                chart="strip",
            ),
            breakdown(
                "visits",
                "Mijozlar necha marta keldi",
                [
                    {"name": k, "value": v, "share": pct(v, active), "hint": ""}
                    for k, v in {
                        "1 marta": sum(1 for p in per.values() if p["count"] == 1),
                        "2–3 marta": sum(1 for p in per.values() if 2 <= p["count"] <= 3),
                        "4–9 marta": sum(1 for p in per.values() if 4 <= p["count"] <= 9),
                        "10+ marta": sum(1 for p in per.values() if p["count"] >= 10),
                    }.items()
                ],
                "int",
                chart="columns",
            ),
        ],
        "heatmap": None,
        "tables": [
            table(
                "top",
                "Eng faol 25 mijoz",
                [
                    ("Mijoz", "text"),
                    ("Telefon", "text"),
                    ("Cheklar", "int"),
                    ("Xarid", "money"),
                    ("Nasiyaga", "money"),
                    ("Qarz (hozir)", "money"),
                ],
                t_rows,
            ),
            table(
                "debts",
                "Qarzdorlar",
                [
                    ("Mijoz", "text"),
                    ("Telefon", "text"),
                    ("Qarz", "money"),
                    ("Qachondan", "date"),
                    ("Kun", "int"),
                    ("Limit", "money"),
                ],
                debt_rows,
                ["Jami", "", debt_total, None, None, None],
            ),
        ],
        "facts": facts,
    }


# ---------------------------------------------------------------- 8. Ombor


async def stock(session, d1: date, d2: date) -> dict:
    t = today()
    batches = (
        await session.execute(
            select(Batch.product_id, Batch.qty_left, Batch.unit_cost, Batch.expiry, Batch.batch_no, Product.name, Product.category_id, Product.min_stock, Product.base_unit)
            .join(Product, Product.id == Batch.product_id)
            .where(Batch.qty_left > 0)  # o'chirilgan tovar qoldig'i ham ombor (va 2920) qiymatiga kiradi
        )
    ).all()  # fmt: skip
    products = (
        await session.execute(
            select(Product.id, Product.name, Product.min_stock, Product.base_unit).where(Product.is_active.is_(True))
        )
    ).all()
    cats = dict((await session.execute(select(Category.id, Category.name))).all())
    value = 0
    per: dict[int, int] = defaultdict(int)
    sellable: dict[int, int] = defaultdict(int)
    by_cat: dict[str, float] = defaultdict(int)
    expired_v = soon_v = 0
    expiring = []
    shelf = {"Muddati o'tgan": 0, "0–30 kun": 0, "31–60 kun": 0, "61–90 kun": 0}
    for pid, left, cost, exp, bno, name, cat, _min, unit in batches:
        v = value_of(left, cost)
        value += v
        per[pid] += left
        if not exp or exp >= t:
            sellable[pid] += left
        by_cat[cats.get(cat or 0, "Kategoriyasiz")] += v
        if exp and exp < t:
            expired_v += v
            shelf["Muddati o'tgan"] += v
            expiring.append([name, bno or "—", exp, (exp - t).days, left, unit, v])
        elif exp and (exp - t).days <= 90:
            soon_v += v
            days_left = (exp - t).days
            shelf["0–30 kun" if days_left <= 30 else "31–60 kun" if days_left <= 60 else "61–90 kun"] += v
            expiring.append([name, bno or "—", exp, days_left, left, unit, v])
    low = [[name, sellable.get(pid, 0), mn, unit] for pid, name, mn, unit in products if mn and sellable.get(pid, 0) < mn]
    zero = [p for p in products if sellable.get(p[0], 0) == 0]
    start, end = bounds(d1, d2)
    cogs = (await _sales_core(session, d1, d2))["cost"]
    period_days = (d2 - d1).days + 1
    turnover_days = round(value / (cogs / period_days)) if cogs > 0 else None
    sold_ids = set(
        (
            await session.scalars(
                select(SaleLine.product_id)
                .join(Sale, Sale.id == SaleLine.sale_id)
                .where(Sale.created_at >= start, Sale.created_at < end)
                .distinct()
            )
        ).all()
    )
    dead_value = sum(value_of(left, cost) for pid, left, cost, *_ in batches if pid not in sold_ids)
    kpis = [
        kpi("value", "Ombor qiymati", value, hint="tannarxda"),
        kpi("sku", "Qoldig‘i bor tovar", len(per), "int", hint="barcha partiyalar"),
        kpi("turnover", "Aylanish (kun)", turnover_days, "int", invert=True, hint="qoldiq necha kunlik sotuvga yetadi"),
        kpi("low", "Kam qolgan", len(low), "int", invert=True, hint="minimal qoldiqdan past"),
        kpi("zero", "Sotuvda tugagan", len(zero), "int", invert=True, hint="yaroqli qoldiq yo‘q"),
        kpi("expired", "Muddati o'tgan", expired_v, invert=True),
        kpi("soon", "90 kunda muddati tugaydi", soon_v, invert=True),
        kpi("dead", "Davrda sotilmagan qoldiq", dead_value, invert=True),
    ]
    facts = []
    if turnover_days is not None:
        facts.append(
            {
                "tone": "ok" if turnover_days <= 60 else "warn",
                "text": f"Hozirgi qoldiq taxminan {turnover_days} kunlik sotuvga yetadi",
            }
        )
    if expired_v:
        facts.append(
            {"tone": "bad", "text": f"Muddati o'tgan tovar: {money(expired_v)} — sotuvdan oling va hisobdan chiqaring"}
        )
    if soon_v:
        facts.append({"tone": "warn", "text": f"90 kun ichida muddati tugaydigan tovar: {money(soon_v)}"})
    if low:
        facts.append({"tone": "warn", "text": f"{len(low)} ta tovar minimal qoldiqdan kam — buyurtma bering"})
    if value and pct(dead_value, value) > 30:
        facts.append(
            {
                "tone": "warn",
                "text": f"Ombor qiymatining {pct(dead_value, value)}% i davrda sotilmagan tovarlarda turibdi",
            }
        )
    expiring.sort(key=lambda r: r[2])
    return {
        "kpis": kpis,
        "series": [],
        "breakdowns": [
            breakdown("category", "Ombor qiymati kategoriyalar bo'yicha", share_rows(by_cat, 8), chart="treemap"),
            breakdown(
                "shelf",
                "Muddati tugashiga qancha qoldi (qiymat)",
                [{"name": k, "value": v, "share": pct(v, sum(shelf.values())), "hint": ""} for k, v in shelf.items()],
                chart="columns",
            ),
        ],
        "heatmap": None,
        "tables": [
            table(
                "expiring",
                "Muddati o'tgan va 90 kunda tugaydigan partiyalar",
                [
                    ("Tovar", "text"),
                    ("Partiya", "text"),
                    ("Muddati", "date"),
                    ("Kun qoldi", "int"),
                    ("Qoldiq", "num"),
                    ("Birlik", "text"),
                    ("Qiymati", "money"),
                ],
                expiring[:200],
            ),
            table(
                "low",
                "Kam qolgan tovarlar",
                [("Tovar", "text"), ("Qoldiq", "num"), ("Minimal", "num"), ("Birlik", "text")],
                sorted(low, key=lambda r: r[1] - r[2])[:200],
            ),
        ],
        "facts": facts,
    }


BUILDERS = {
    "sales": sales,
    "receipts": receipts,
    "money": money_section,
    "suppliers": suppliers,
    "counts": counts,
    "writeoffs": writeoffs,
    "customers": customers,
    "stock": stock,
}


async def build(session, key: str, d1: date, d2: date) -> dict:
    data = await BUILDERS[key](session, d1, d2)
    p1, p2 = previous(d1, d2)
    return {
        "key": key,
        "title": SECTIONS[key],
        "from": d1.isoformat(),
        "to": d2.isoformat(),
        "prevFrom": p1.isoformat(),
        "prevTo": p2.isoformat(),
        "gauges": [],
        **data,
    }


def _kind(kind: str) -> str:
    return {"days": "int"}.get(kind, kind)


def _hint(k: dict) -> str:
    d = reportdoc.delta(k["value"], k["prev"]) if k.get("prev") and k["kind"] != "pct" else ""
    return f"{d} oldingi davrga" if d else k.get("hint", "")


def to_report(data: dict, d1: date, d2: date, pharmacy: dict, generated: datetime) -> Report:
    """Bo'lim hisobotini PDF/Excel hujjatiga aylantiradi (raqamlar ekrandagi bilan bir xil)."""
    r = Report(f"hisobot-{data['key']}", "", data["title"], d1, d2, pharmacy=pharmacy, generated=generated)
    r.blocks.append(
        Stats(
            "Asosiy ko'rsatkichlar",
            [Stat(k["label"], k["value"], _kind(k["kind"]), _hint(k)) for k in data["kpis"] if k["value"] is not None],
        )
    )
    for b in data["breakdowns"]:
        if not any(row["value"] for row in b["rows"]):
            continue
        rows = [[row["hint"] or row["name"], row["value"], row["share"]] for row in b["rows"]]
        r.blocks.append(
            Table(
                b["title"],
                [("Nomi", "text"), ("Summa" if b["kind"] == "money" else "Soni", _kind(b["kind"])), ("Ulush", "pct")],
                rows,
                # Telegram matnida: ulushlar (soat/kun ustunlari faqat faylda — matnda 24 qator ortiqcha)
                text=None if b["chart"] in ("columns", "clock") else [0, 1, 2],
                text_limit=6,
            )
        )
    for t in data["tables"]:
        if not t["rows"]:
            continue
        r.blocks.append(
            Table(t["title"], [(c["label"], _kind(c["kind"])) for c in t["columns"]], t["rows"], t.get("totals"))
        )
    r.notes = [f["text"] for f in data["facts"]]
    return r
