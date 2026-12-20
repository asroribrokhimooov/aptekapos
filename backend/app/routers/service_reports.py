"""Telegram bot hisobotlari: bo'lim × davr → matn / PDF / Excel (xizmat tokeni bilan).

Hisob-kitoblar panel hisobotlari bilan bir xil funksiyalardan olinadi — raqamlar panel bilan farq qilmaydi.
"""

import asyncio
from datetime import date, datetime, timedelta
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select

from app import bookkeeping, insights, integrity, ops, reportdoc, store, xlsx
from app.cashflow import INTERNAL, LEGACY_FEE, legacy_fees
from app.config import get_settings
from app.db import now, today
from app.deps import ServiceDep, Session
from app.models import (
    CashMovement,
    Category,
    Employee,
    ExpenseCategory,
    FixedAsset,
    PayrollRun,
    PeriodClose,
    Product,
    Purchase,
    PurchaseLine,
    Sale,
    SaleLine,
    SaleReturn,
    SaleReturnLine,
    Shift,
    Shortage,
    Supplier,
    User,
)
from app.reportdoc import Report, Stat, Stats, Table, delta, month_label
from app.routers import accounting, reports, taxes
from app.routers.cash import KIND_LABELS, METHOD_LABELS, balances
from app.routers.dashboard import alerts, day_summary, top_products
from app.stock import quantities

router = APIRouter(prefix="/service", tags=["service"], dependencies=[ServiceDep])

MAX_DAYS = 3660
MIN_DATE, MAX_DATE = date(2000, 1, 1), date(2100, 12, 31)
ROW_LIMIT = 20_000


def check_size(rows) -> None:
    if len(rows) > ROW_LIMIT:
        raise HTTPException(422, f"Hisobotda {ROW_LIMIT} dan ortiq qator bor. Davrni qisqartiring")


def _span(d1: date, d2: date) -> tuple[datetime, datetime]:
    return datetime.combine(d1, datetime.min.time()), datetime.combine(d2 + timedelta(days=1), datetime.min.time())


def _d(v) -> date | None:
    if not v:
        return None
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _dt(v) -> datetime | None:
    if not v:
        return None
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def _margin(profit: int, net: int) -> float:
    return round(profit / net * 100, 1) if net else 0.0


# ---------------------------------------------------------------- umumiy bloklar


async def _sales_blocks(session, d1: date, d2: date) -> tuple[dict, list[Stats]]:
    start, end = _span(d1, d2)
    length = end - start
    s = await day_summary(session, start, end)
    p = await day_summary(session, start - length, start)
    prev_label = "oldingi kun" if d1 == d2 else "oldingi shuncha davr"
    sales = Stats(
        "Savdo",
        [
            Stat("Cheklar soni", s["count"], "int", delta(s["count"], p["count"])),
            Stat("Sotuv (yalpi)", s["revenue"]),
            Stat("Chegirmalar", s["discount"]),
            Stat(f"Qaytarishlar ({s['returnsCount']} ta)", s["returns"]),
            Stat("Sof sotuv", s["net"], "money", delta(s["net"], p["net"])),
            Stat("Yalpi foyda", s["grossProfit"], "money", delta(s["grossProfit"], p["grossProfit"])),
            Stat("Marja", _margin(s["grossProfit"], s["net"] - s["vat"]), "pct"),
            Stat("O'rtacha chek", s["avgCheck"]),
            Stat(f"Taqqoslash: {prev_label}, sof sotuv", p["net"]),
        ],
    )
    pays = Stats(
        "To'lov turlari",
        [
            Stat("Naqd", s["cash"]),
            Stat("Karta (terminal)", s["card"]),
            Stat("O'tkazma (Click/Payme)", s["transfer"]),
            Stat("Nasiya (qarzga)", s["credit"]),
        ],
    )
    return s, [sales, pays]


async def _money_block(session, s: dict) -> Stats:
    b = await balances(session)
    return Stats(
        "Pul oqimi",
        [
            Stat("Xarajatlar", s["expenses"]),
            Stat("Mijozlar qarzini to'ladi", s["debtPaid"]),
            Stat("Hozir kassada (naqd)", b["cash"]),
            Stat("Hozir bankda", b["bank"]),
            Stat("Hozir yo‘lda (5710)", b["transit"]),
            Stat("Jami pul qoldig‘i", b["bank"] + b["cash"] + b["transit"]),
        ],
    )


async def _days_table(session, d1: date, d2: date) -> Table:
    cols = [("Cheklar", "int"), ("Sotuv", "money"), ("Qaytarish", "money"), ("Sof sotuv", "money"), ("Foyda", "money")]
    if d1 == d2:
        data = await reports.sales_report(session, d1, d2, "hour", "json")
        rows = [[i["key"], i["count"], i["revenue"], i["returns"], i["net"], i["profit"]] for i in data["items"]]
        title, first = "Soatlar bo'yicha", ("Soat", "text")
    elif (d2 - d1).days > 62:
        data = await reports.sales_report(session, d1, d2, "day", "json")
        months: dict[str, list] = {}
        for i in data["items"]:
            k = i["key"][:7]
            m = months.setdefault(k, [month_label(date.fromisoformat(k + "-01")), 0, 0, 0, 0, 0])
            for n, f in enumerate(("count", "revenue", "returns", "net", "profit"), 1):
                m[n] += i[f]
        rows = [months[k] for k in sorted(months)]
        title, first = "Oylar bo'yicha", ("Oy", "text")
    else:
        data = await reports.sales_report(session, d1, d2, "day", "json")
        rows = [
            [date.fromisoformat(i["key"]), i["count"], i["revenue"], i["returns"], i["net"], i["profit"]]
            for i in data["items"]
        ]
        title, first = "Kunlar bo'yicha", ("Sana", "date")
    t = data["totals"]
    return Table(
        title,
        [first, *cols],
        rows,
        totals=["Jami", t["count"], t["revenue"], t["returns"], t["net"], t["profit"]],
        text=[0, 4, 1],
        text_limit=12,
        text_last=d1 != d2,
    )


# Xarajat hisobi (buxgalteriya kodi) — "Hisob" ustunida pul qayerdan chiqqani emas, qaysi xarajat moddasi ekani
EXPENSE_ACCOUNTS = {"9410": "Sotish xarajatlari", "9420": "Ma'muriy xarajatlar", "9430": "Boshqa xarajatlar"}


async def _expenses_table(session, d1: date, d2: date) -> Table:
    data = await reports.expenses(session, d1, d2, "json")
    return Table(
        "Xarajatlar turlari bo'yicha",
        [("Xarajat turi", "text"), ("Hisob", "text"), ("Soni", "int"), ("Summa", "money"), ("Ulush", "pct")],
        [[i["category"], f'{i["account"]} {EXPENSE_ACCOUNTS.get(i["account"], "")}'.strip(), i["count"], i["amount"], i["share"]]
         for i in data["items"]],
        totals=["Jami", "", sum(i["count"] for i in data["items"]), data["total"], 100 if data["total"] else None],
        text=[0, 3, 4],
    )  # fmt: skip


async def _top_table(session, d1: date, d2: date, limit: int = 10) -> Table:
    start, end = _span(d1, d2)
    rows = await top_products(session, start, end, limit=limit)
    return Table(
        "Eng ko'p sotilgan tovarlar",
        [("Tovar", "text"), ("Birlik", "text"), ("Miqdor", "num"), ("Sotuv", "money")],
        [[r["name"], r["unit"], r["qty"], r["revenue"]] for r in rows],
        text=[0, 3, 2, 1],
    )


async def _shifts(session, d1: date, d2: date) -> tuple[list[Shift], Table]:
    start, end = _span(d1, d2)
    items = list(
        await session.scalars(
            select(Shift).where(Shift.opened_at >= start, Shift.opened_at < end).order_by(Shift.id).limit(ROW_LIMIT + 1)
        )
    )
    check_size(items)
    from app.routers.shifts import shift_sales

    agg = await shift_sales(session, [s.id for s in items])
    rows = []
    for s in items:
        c, n = agg.get(s.id, (0, 0))
        rows.append(
            [
                f"№{s.number}",
                (s.user.full_name or s.user.username) if s.user else "—",
                s.opened_at,
                s.closed_at if s.closed_at else "ochiq",
                c,
                n,
                s.difference,
            ]
        )
    table = Table(
        "Smenalar",
        [("Smena", "text"), ("Kassir", "text"), ("Ochildi", "datetime"), ("Yopildi", "datetime"), ("Cheklar", "int"),
         ("Sof sotuv", "money"), ("Kassa farqi", "money")],
        rows,
        totals=["Jami", "", "", "", sum(r[4] for r in rows), sum(r[5] for r in rows),
                sum(r[6] or 0 for r in rows)],
        text=[0, 5, 1, 6],
        text_last=True,
    )  # fmt: skip
    return items, table


def _months(d1: date, d2: date) -> list[date]:
    """Davrga tushgan oylar (1-sanalari)."""
    out, m = [], d1.replace(day=1)
    while m <= d2:
        out.append(m)
        m = (m + timedelta(days=32)).replace(day=1)
    return out


async def _tax_rows(session, d1: date, d2: date) -> tuple[list[list], dict]:
    months = _months(d1, d2)
    rows, totals, regime = [], {"amount": 0, "paid": 0}, ""
    for m in months:
        data = await taxes.calculate(session, f"{m:%Y-%m}")
        regime = data["regime"]
        for it in data["items"]:
            rows.append(
                [
                    month_label(m),
                    it["label"],
                    it["base"],
                    it["rate"],
                    it["amount"],
                    it["paid"],
                    it["amount"] - it["paid"],
                ]
            )
            totals["amount"] += it["amount"]
            totals["paid"] += it["paid"]
    totals["regime"] = regime
    totals["months"] = months
    return rows, totals


async def _tax_debts(session, d2: date) -> tuple[int, int]:
    t = await accounting.turnovers(session, None, _span(d2, d2)[1])

    def credit(code: str) -> int:
        d, c = t.get(code, (0, 0))
        return c - d

    from app.ledger import BUDGET_ACCOUNTS

    return sum(credit(c) for c in BUDGET_ACCOUNTS), credit("6520") + credit("6521")


async def _stock_snapshot(session) -> tuple[dict, list[list]]:
    value = await reports.batches_value(session, "json")
    q = await quantities(session)
    products = {p.id: p for p in await session.scalars(select(Product))}
    cats = dict((await session.execute(select(Category.id, Category.name))).all())
    rows = []
    for pid, s in q.items():
        if s["total"] <= 0:
            continue
        p = products.get(pid)
        rows.append(
            [
                p.name if p else "?",
                cats.get(p.category_id or 0, "") if p else "",
                p.base_unit if p else "",
                s["total"],
                s["sellable"],
                s["expired"],
                s["value"],
                s["nearestExpiry"],
            ]
        )
    rows.sort(key=lambda r: str(r[0]).lower())
    return value, rows


# ---------------------------------------------------------------- bo'limlar


async def build_kassa(session, r: Report) -> None:
    s, blocks = await _sales_blocks(session, r.d1, r.d2)
    r.blocks += blocks
    r.blocks.append(await _money_block(session, s))
    r.blocks.append(await _days_table(session, r.d1, r.d2))
    cashiers = await reports.sales_report(session, r.d1, r.d2, "cashier", "json")
    r.blocks.append(
        Table(
            "Kassirlar bo'yicha",
            [("Kassir", "text"), ("Cheklar", "int"), ("Sof sotuv", "money"), ("Foyda", "money")],
            [[i["key"], i["count"], i["net"], i["profit"]] for i in cashiers["items"]],
            text=[0, 2, 1],
        )
    )
    r.blocks.append(await _expenses_table(session, r.d1, r.d2))
    book = await reports.cashbook(session, r.d1, r.d2, "cash", "json")
    r.blocks.append(
        Table(
            "Kassa kitobi (naqd)",
            [("Sana", "date"), ("Kun boshiga", "money"), ("Kirim", "money"), ("Chiqim", "money"),
             ("Kun oxiriga", "money")],
            [[_d(i["date"]), i["opening"], i["income"], i["expense"], i["closing"]] for i in book["items"]],
            totals=["Jami", book["opening"], sum(i["income"] for i in book["items"]),
                    sum(i["expense"] for i in book["items"]), book["closing"]],
        )
    )  # fmt: skip


async def build_products(session, r: Report) -> None:
    data = await reports.sales_report(session, r.d1, r.d2, "product", "json")
    t = data["totals"]
    r.blocks.append(
        Stats(
            "Tovarlar savdosi",
            [
                Stat("Sotilgan tovar turlari", len(data["items"]), "int"),
                Stat("Sof sotuv", t["net"]),
                Stat("Tannarx", t["cost"]),
                Stat("Foyda", t["profit"]),
                Stat("Marja", t["margin"], "pct"),
            ],
        )
    )
    r.blocks.append(
        Table(
            "Tovarlar",
            [("Tovar", "text"), ("Miqdor", "num"), ("Sotuv", "money"), ("Chegirma", "money"), ("Qaytarish", "money"),
             ("Sof sotuv", "money"), ("Foyda", "money"), ("Marja", "pct")],
            [[i["key"], i["qty"], i["revenue"], i["discount"], i["returns"], i["net"], i["profit"], i["margin"]]
             for i in data["items"]],
            totals=["Jami", t["qty"], t["revenue"], t["discount"], t["returns"], t["net"], t["profit"],
                    t["margin"]],
            text=[0, 5, 1, 6],
            text_limit=12,
        )
    )  # fmt: skip
    cats = await reports.sales_report(session, r.d1, r.d2, "category", "json")
    r.blocks.append(
        Table(
            "Kategoriyalar bo'yicha",
            [("Kategoriya", "text"), ("Sof sotuv", "money"), ("Foyda", "money"), ("Marja", "pct")],
            [[i["key"], i["net"], i["profit"], i["margin"]] for i in cats["items"]],
            text=[0, 1, 3],
        )
    )
    an = await reports.products_analytics(session, r.d1, r.d2, "json")
    reorder = sorted((i for i in an["items"] if i["reorder"] > 0), key=lambda i: i["daysLeft"] or 0)
    r.blocks.append(
        Table(
            "Buyurtma qilish kerak (tez tugaydi)",
            [("Tovar", "text"), ("Birlik", "text"), ("Qoldiq", "num"), ("Kunga yetadi", "num"),
             ("Buyurtma", "num")],
            [[i["product"], i["unit"], i["stockUnit"], i["daysLeft"], i["reorder"]] for i in reorder],
            text=[0, 4, 1, 2],
        )
    )  # fmt: skip
    moved = [i for i in an["items"] if i["trend"] in ("up", "new", "down", "stopped")]
    moved.sort(key=lambda i: (i["trend"] in ("down", "stopped"), -abs(i["growth"] or 1e9)))
    r.blocks.append(
        Table(
            "Talab o'zgarishi (oldingi davrga nisbatan)",
            [("Tovar", "text"), ("Birlik", "text"), ("Oldingi davr", "num"), ("Shu davr", "num"),
             ("O'zgarish", "pct"), ("Talab", "text")],
            [[i["product"], i["baseUnit"], i["prevQty"], i["qty"], i["growth"], i["trendLabel"]] for i in moved],
            text=[0, 5, 2, 3, 1],
            text_limit=8,
        )
    )  # fmt: skip


async def build_accounting(session, r: Report) -> None:
    start, end = _span(r.d1, r.d2)
    p = await accounting.pnl(session, start, end)
    r.blocks.append(
        Stats(
            "Moliyaviy natijalar (2-shakl)",
            [
                Stat("Sotuvdan tushum", p["revenue"]),
                Stat("Qaytarishlar", p["returns"]),
                Stat("Sof tushum", p["netRevenue"]),
                Stat("Sotilgan tovar tannarxi", p["cogs"]),
                Stat("Yalpi foyda", p["grossProfit"]),
                Stat("Yalpi marja", p["grossMargin"], "pct"),
                Stat("Sotish xarajatlari", p["sellingExpenses"]),
                Stat("Ma'muriy xarajatlar", p["adminExpenses"]),
                Stat("Boshqa xarajatlar", p["otherExpenses"]),
                Stat("Boshqa daromadlar", p["otherIncome"]),
                Stat("Operatsion foyda", p["operatingProfit"]),
                Stat("Soliqlar (foyda + aylanma)", p["tax"]),
                Stat("Sof foyda", p["netProfit"]),
            ],
        )
    )
    bs = await accounting.balance_sheet(session, r.d2)
    r.blocks.append(
        Stats(
            f"Balans (1-shakl) — {r.d2:%d.%m.%Y} holatiga",
            [
                Stat("Aktivlar jami", bs["totalAssets"]),
                Stat("Majburiyatlar jami", bs["totalLiabilities"]),
                Stat("O'z kapitali jami", bs["totalEquity"]),
                Stat("Balans tengligi", "teng ✓" if bs["balanced"] else "teng EMAS — tekshiring", "text"),
            ],
        )
    )
    check = await integrity.check(session)
    r.blocks.append(
        Stats(
            "Hisob tekshiruvi (tizim = buxgalteriya)",
            [
                Stat(i["label"], "mos ✓" if i["ok"] else f"farq {reportdoc.fmt(i['diff'], 'money')}", "text")
                for i in check["items"]
            ]
            or [Stat("Natija", "mos ✓" if check["ok"] else "farq bor", "text")],
        )
    )
    rows = [["Aktiv", a["code"], a["name"], a["amount"]] for a in bs["assets"]]
    rows += [["Majburiyat", a["code"], a["name"], a["amount"]] for a in bs["liabilities"]]
    rows += [["Kapital", a["code"], a["name"], a["amount"]] for a in bs["equity"]]
    r.blocks.append(
        Table(
            "Balans moddalari",
            [("Bo'lim", "text"), ("Hisob", "text"), ("Nomi", "text"), ("Summa", "money")],
            [x for x in rows if x[3]],
            text=[2, 3],
            text_limit=15,
        )
    )
    tb = await accounting.trial_balance(session, start, end)
    keys = ("openingDebit", "openingCredit", "debit", "credit", "closingDebit", "closingCredit")
    r.blocks.append(
        Table(
            "Aylanma-saldo vedomosti",
            [("Hisob", "text"), ("Nomi", "text"), ("Bosh. qoldiq Dt", "money"), ("Bosh. qoldiq Kt", "money"),
             ("Aylanma Dt", "money"), ("Aylanma Kt", "money"), ("Oxirgi qoldiq Dt", "money"),
             ("Oxirgi qoldiq Kt", "money")],
            [[x["code"], x["name"], *(x[k] for k in keys)] for x in tb],
            totals=["Jami", "", *(sum(x[k] for x in tb) for k in keys)],
        )
    )  # fmt: skip
    r.blocks.append(await _expenses_table(session, r.d1, r.d2))
    await _bookkeeping_blocks(session, r, start, end)
    if not check["ok"]:
        r.notes.append("Hisob tekshiruvida farq bor — panelda Buxgalteriya → Tekshiruv bo'limini oching.")


async def _bookkeeping_blocks(session, r: Report, start: datetime, end: datetime) -> None:
    """Buxgalter tavsiyasidagi hisob guruhlari, kamomadlar, asosiy vositalar va oy yopilishi."""
    for g in await bookkeeping.groups(session, start, end):
        r.blocks.append(
            Table(
                g["title"],
                [("Hisob", "text"), ("Nomi", "text"), ("Bosh. qoldiq", "money"), ("Debet", "money"),
                 ("Kredit", "money"), ("Oxirgi qoldiq", "money")],
                [[a["code"], a["name"], a["opening"], a["debit"], a["credit"], a["closing"]] for a in g["accounts"]],
                text=[1, 5],
                text_limit=10,
            )
        )  # fmt: skip
    open_rows = list(
        await session.scalars(select(Shortage).where(Shortage.status == "open").order_by(Shortage.created_at))
    )
    if open_rows:
        r.blocks.append(
            Table(
                "Hal qilinmagan kamomadlar (5910)",
                [("Sana", "date"), ("Manba", "text"), ("Izoh", "text"), ("Summa", "money"), ("Qoldi", "money")],
                [[s.created_at, bookkeeping.SHORTAGE_SOURCES.get(s.source, s.source), s.description, s.amount,
                  s.amount - s.resolved] for s in open_rows],
                totals=["Jami", "", "", sum(s.amount for s in open_rows), sum(s.amount - s.resolved for s in open_rows)],
                text=[1, 4],
                text_limit=10,
            )
        )  # fmt: skip
        r.notes.append(
            f"{len(open_rows)} ta kamomad hal qilinmagan — panelda Buxgalteriya → Kamomadlar: aybdorga yoki xarajatga o'tkazing."
        )
    assets = list(await session.scalars(select(FixedAsset).where(FixedAsset.status == "active")))
    if assets:
        r.blocks.append(
            Table(
                "Asosiy vositalar va eskirish (01xx / 0200)",
                [("Nomi", "text"), ("Hisob", "text"), ("Qiymati", "money"), ("Eskirgan", "money"),
                 ("Qoldiq qiymat", "money"), ("Oylik eskirish", "money")],
                [[a.name, a.account, a.cost, a.accumulated, a.cost - a.accumulated,
                  bookkeeping.monthly_depreciation(a)] for a in assets],
                totals=["Jami", "", sum(a.cost for a in assets), sum(a.accumulated for a in assets),
                        sum(a.cost - a.accumulated for a in assets), ""],
                text=[0, 4],
                text_limit=10,
            )
        )  # fmt: skip
    closes = list(await session.scalars(select(PeriodClose).order_by(PeriodClose.period.desc()).limit(6)))
    if closes:
        r.blocks.append(
            Stats(
                "Oy yopilishi",
                [
                    Stat(
                        month_label(date.fromisoformat(c.period + "-01")),
                        f"yopilgan{' (avtomatik)' if c.auto else ''}: eskirish "
                        f"{reportdoc.fmt((c.summary or {}).get('depreciation', 0), 'money')}",
                        "text",
                    )
                    for c in closes
                ],
            )
        )


async def build_taxes(session, r: Report) -> None:
    rows, t = await _tax_rows(session, r.d1, r.d2)
    budget, social = await _tax_debts(session, r.d2)
    months = t["months"]
    r.blocks.append(
        Stats(
            "Soliqlar",
            [
                Stat(
                    "Soliq rejimi",
                    {"turnover": "Aylanmadan olinadigan soliq", "vat_simple": "Soddalashtirilgan QQS va foyda solig'i"}.get(
                        t["regime"], "QQS va foyda solig'i"
                    ),
                    "text",
                ),
                Stat("Oylar", f"{month_label(months[0])} — {month_label(months[-1])}" if len(months) > 1
                     else month_label(months[0]), "text"),
                Stat("Hisoblangan jami", t["amount"]),
                Stat("To'langan jami", t["paid"]),
                Stat("Farq (hisoblangan − to'langan)", t["amount"] - t["paid"]),
                Stat(f"Byudjetga qarz ({r.d2:%d.%m.%Y})", budget),
                *([Stat(f"Fondlarga qarz ({r.d2:%d.%m.%Y})", social)] if social else []),
            ],
        )
    )  # fmt: skip
    if len(months) > 1:
        kinds: dict[str, list] = {}
        for row in rows:
            k = kinds.setdefault(row[1], [0, 0])
            k[0] += row[4]
            k[1] += row[5]
        r.blocks.append(
            Table(
                "Soliq turlari bo'yicha (jami)",
                [("Soliq turi", "text"), ("Hisoblangan", "money"), ("To'langan", "money"), ("Farq", "money")],
                [[k, a, p, a - p] for k, (a, p) in kinds.items()],
                totals=["Jami", t["amount"], t["paid"], t["amount"] - t["paid"]],
                text=[0, 1, 2],
            )
        )
    r.blocks.append(
        Table(
            "Soliqlar oylar bo'yicha",
            [("Oy", "text"), ("Soliq turi", "text"), ("Baza", "money"), ("Stavka", "pct"), ("Hisoblangan", "money"),
             ("To'langan", "money"), ("Farq", "money")],
            rows,
            totals=["Jami", "", "", "", t["amount"], t["paid"], t["amount"] - t["paid"]],
            text=[1, 4, 0],
            text_limit=8,
            text_last=True,
        )
    )  # fmt: skip
    r.notes.append(
        "Soliqlar oylik hisoblanadi: tanlangan davrga tushgan har bir oy to'liq olinadi. "
        "Yakuniy deklaratsiyani buxgalter soliq.uz'da tasdiqlaydi."
    )


async def build_stock(session, r: Report) -> None:
    value, rows = await _stock_snapshot(session)
    al = await alerts(session, full=True)
    r.blocks.append(
        Stats(
            f"Ombor holati — {today():%d.%m.%Y}",
            [
                Stat("Qoldig'i bor tovarlar", len(rows), "int"),
                Stat("Tannarxdagi qiymati", value["cost"]),
                Stat("Sotuv narxidagi qiymati", value["retail"]),
                Stat("Kutilayotgan ustama", value["retail"] - value["cost"]),
                Stat("Muddati o'tgan (tannarxda)", value["expired"]),
                Stat("Muddati yaqin partiyalar", len(al["expiring"]), "int"),
                Stat("Kam qolgan tovarlar", len(al["lowStock"]), "int"),
            ],
        )
    )
    turn = await reports.stock_turnover(session, r.d1, r.d2, "json")
    tt = turn["totals"]
    r.blocks.append(
        Stats(
            "Davrdagi harakat (tannarxda)",
            [
                Stat("Davr boshiga qoldiq", tt["openingCost"]),
                Stat("Kirim", tt["inCost"]),
                Stat("Chiqim", tt["outCost"]),
                Stat("  shundan sotilgan", tt["soldCost"]),
                Stat("Davr oxiriga qoldiq", tt["closingCost"]),
            ],
        )
    )
    r.blocks.append(
        Table(
            "Kategoriyalar bo'yicha",
            [("Kategoriya", "text"), ("Tovarlar", "int"), ("Tannarxda", "money"), ("Sotuv narxida", "money"),
             ("Ustama", "money")],
            [[i["category"], i["products"], i["cost"], i["retail"], i["markup"]] for i in value["items"]],
            totals=["Jami", sum(i["products"] for i in value["items"]), value["cost"], value["retail"],
                    value["retail"] - value["cost"]],
            text=[0, 2, 1],
        )
    )  # fmt: skip
    r.blocks.append(
        Table(
            "Muddati yaqin / o'tgan",
            [("Tovar", "text"), ("Muddati", "date"), ("Qolgan kun", "int"), ("Miqdor", "num"), ("Birlik", "text")],
            [[e["product"], _d(e["expiry"]), e["daysLeft"], e["qty"], e["baseUnit"]] for e in al["expiring"]],
            text=[0, 1, 3, 4],
        )
    )
    r.blocks.append(
        Table(
            "Kam qolgan",
            [("Tovar", "text"), ("Bor", "num"), ("Minimum", "num"), ("Birlik", "text")],
            [[x["product"], x["have"], x["min"], x["baseUnit"]] for x in al["lowStock"]],
            text=[0, 1, 2, 3],
        )
    )
    dead = await reports.dead_stock(session, 90, "json")
    r.blocks.append(
        Table(
            "90 kundan beri sotilmagan",
            [("Tovar", "text"), ("Birlik", "text"), ("Qoldiq", "num"), ("Tannarx summasi", "money"),
             ("Oxirgi sotuv", "date"), ("Muddati", "date")],
            [[i["product"], i["baseUnit"], i["qty"], i["value"], _d(i["lastSale"]), _d(i["nearestExpiry"])]
             for i in dead["items"]],
            totals=["Jami", "", "", dead["value"], "", ""],
            text=[0, 3, 2, 1],
            text_limit=5,
        )
    )  # fmt: skip
    r.blocks.append(
        Table(
            "Barcha qoldiqlar",
            [("Tovar", "text"), ("Kategoriya", "text"), ("Birlik", "text"), ("Qoldiq", "num"), ("Sotiladigan", "num"),
             ("Muddati o'tgan", "num"), ("Tannarx summasi", "money"), ("Eng yaqin muddat", "date")],
            rows,
            totals=["Jami", "", "", "", "", "", sum(x[6] for x in rows), ""],
        )
    )  # fmt: skip
    r.blocks.append(
        Table(
            "Tovar aylanma vedomosti",
            [("Tovar", "text"), ("Birlik", "text"), ("Bosh. qoldiq", "num"), ("Kirim", "num"), ("Chiqim", "num"),
             ("Oxirgi qoldiq", "num"), ("Oxirgi qoldiq (so'm)", "money")],
            [[i["product"], i["baseUnit"], i["openingQty"], i["inQty"], i["outQty"], i["closingQty"],
              i["closingCost"]] for i in turn["items"]],
            totals=["Jami", "", "", "", "", "", tt["closingCost"]],
        )
    )  # fmt: skip
    r.notes.append("Ombor qoldig'i hisobot tuzilgan paytdagi holat; «Davrdagi harakat» — tanlangan davr bo'yicha.")


async def _paid_suppliers(session, start: datetime, end: datetime) -> int:
    return int(
        await session.scalar(
            select(func.coalesce(func.sum(-CashMovement.amount), 0)).where(
                CashMovement.kind.in_(("supplier_payment", "purchase")),
                CashMovement.created_at >= start,
                CashMovement.created_at < end,
            )
        )
        or 0
    )


async def build_debts(session, r: Report) -> None:
    data = await reports.debts(session, "json")
    start, end = _span(r.d1, r.d2)
    s = await day_summary(session, start, end)
    paid_suppliers = await _paid_suppliers(session, start, end)
    cfg = await store.get(session, "customers")
    overdue_days = int(cfg["overdueDays"])
    customers = [c for c in data["customers"] if c["debt"] > 0]
    suppliers = [s for s in data["suppliers"] if s["debt"] > 0]
    overdue = [c for c in customers if (c["days"] or 0) >= overdue_days]
    r.blocks.append(
        Stats(
            f"Qarzlar — {today():%d.%m.%Y} holatiga",
            [
                Stat(f"Mijozlar qarzi — debitorlik ({len(customers)} ta)", data["receivable"]),
                Stat(f"  shundan {overdue_days} kundan eski ({len(overdue)} ta)", sum(c["debt"] for c in overdue)),
                Stat(f"Yetkazib beruvchilarga qarz — kreditorlik ({len(suppliers)} ta)", data["payable"]),
                Stat("Berilgan bo‘naklar", data["supplierPrepaid"]),
                *([Stat("Olingan bo‘naklar", data["customerPrepaid"])] if data["customerPrepaid"] else []),
                Stat("Sof (debitorlik − kreditorlik)", data["receivable"] - data["payable"]),
            ],
        )
    )
    r.blocks.append(
        Stats(
            "Davrdagi harakat",
            [
                Stat("Nasiyaga sotildi", s["credit"]),
                Stat("Mijozlar to'ladi", s["debtPaid"]),
                Stat("Yetkazib beruvchilarga to'landi", paid_suppliers),
            ],
        )
    )
    r.blocks.append(
        Table(
            "Mijozlar qarzi",
            [("Mijoz", "text"), ("Telefon", "text"), ("Qarz", "money"), ("Qarz sanasi", "date"), ("Kun", "int")],
            [[c["name"], c["phone"], c["debt"], _d(c["since"]), c["days"]] for c in customers],
            totals=["Jami", "", data["receivable"], "", ""],
            text=[0, 2, 4],
            text_limit=15,
        )
    )
    r.blocks.append(
        Table(
            "Yetkazib beruvchilarga qarz",
            [("Yetkazib beruvchi", "text"), ("Telefon", "text"), ("Qarz", "money")],
            [[x["name"], x["phone"], x["debt"]] for x in suppliers],
            totals=["Jami", "", data["payable"]],
            text=[0, 2],
        )
    )


async def build_shifts(session, r: Report) -> None:
    items, table = await _shifts(session, r.d1, r.d2)
    diffs = [s.difference for s in items if s.difference]
    open_now = await ops.open_shift(session)
    r.blocks.append(
        Stats(
            "Smenalar",
            [
                Stat("Smenalar soni", len(items), "int"),
                Stat("Hozir ochiq smena", f"№{open_now.number}" if open_now else "yo'q", "text"),
                Stat("Sof sotuv (smenalarda)", sum(row[5] for row in table.rows)),
                Stat("Kamomad jami", sum(d for d in diffs if d < 0)),
                Stat("Ortiqcha jami", sum(d for d in diffs if d > 0)),
            ],
        )
    )
    r.blocks.append(table)
    r.blocks.append(await _shift_products(session, r.d1, r.d2))


async def _shift_products(session, d1: date, d2: date) -> Table:
    """Har smenada sotilgan tovarlar; qaytarish — qaysi smenada qaytarilgan bo'lsa, o'sha smenadan ayiriladi."""
    start, end = _span(d1, d2)
    acc: dict[tuple, list] = {}
    sold = (
        select(Shift.number, SaleLine.name, SaleLine.unit_name, func.sum(SaleLine.qty), func.sum(SaleLine.total))
        .select_from(SaleLine)
        .join(Sale, Sale.id == SaleLine.sale_id)
        .join(Shift, Shift.id == Sale.shift_id)
        .group_by(Shift.number, SaleLine.name, SaleLine.unit_name)
    )
    back = (
        select(
            Shift.number,
            SaleReturnLine.name,
            SaleReturnLine.unit_name,
            func.sum(SaleReturnLine.qty),
            func.sum(SaleReturnLine.total),
        )
        .select_from(SaleReturnLine)
        .join(SaleReturn, SaleReturn.id == SaleReturnLine.return_id)
        .join(Shift, Shift.id == SaleReturn.shift_id)
        .group_by(Shift.number, SaleReturnLine.name, SaleReturnLine.unit_name)
    )
    for stmt, at in ((sold, 0), (back, 2)):
        stmt = stmt.where(Shift.opened_at >= start, Shift.opened_at < end)
        for number, name, unit, qty, total in (await session.execute(stmt)).all():
            row = acc.setdefault((number, name, unit), [0, 0, 0, 0])
            row[at] += int(qty or 0)
            row[at + 1] += int(total or 0)
    check_size(acc)
    keys = sorted(acc, key=lambda k: (k[0], -(acc[k][1] - acc[k][3]), k[1]))
    rows = [[f"№{k[0]}", k[1], k[2], acc[k][0], acc[k][2], acc[k][1] - acc[k][3]] for k in keys]
    return Table(
        "Smenalarda sotilgan tovarlar",
        [("Smena", "text"), ("Tovar", "text"), ("Birlik", "text"), ("Sotildi", "num"), ("Qaytdi", "num"),
         ("Sof summa", "money")],
        rows,
        totals=["Jami", "", "", "", "", sum(x[5] for x in rows)],
        text=[1, 5, 3, 0] if len({k[0] for k in keys}) <= 2 else None,
        text_limit=20,
    )  # fmt: skip


async def build_purchases(session, r: Report) -> None:
    start, end = _span(r.d1, r.d2)
    posted = (
        Purchase.status == "posted",
        Purchase.kind == "purchase",
        Purchase.posted_at >= start,
        Purchase.posted_at < end,
    )
    docs = (
        await session.execute(
            select(Purchase.posted_at, Purchase.number, Supplier.name, Purchase.doc_number, Purchase.vat_total,
                   Purchase.total)
            .outerjoin(Supplier, Supplier.id == Purchase.supplier_id)
            .where(*posted)
            .order_by(Purchase.posted_at, Purchase.id)
            .limit(ROW_LIMIT + 1)
        )
    ).all()  # fmt: skip
    check_size(docs)
    by_supplier: dict[str, list] = {}
    for _, _, name, _, vat, total in docs:
        row = by_supplier.setdefault(name or "Ko'rsatilmagan", [0, 0, 0])
        row[0] += 1
        row[1] += vat
        row[2] += total
    lines = (
        await session.execute(
            select(Product.name, PurchaseLine.unit_name, func.sum(PurchaseLine.qty), func.sum(PurchaseLine.total))
            .select_from(PurchaseLine)
            .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
            .join(Product, Product.id == PurchaseLine.product_id)
            .where(*posted)
            .group_by(Product.id, Product.name, PurchaseLine.unit_name)
            .order_by(func.sum(PurchaseLine.total).desc())
            .limit(ROW_LIMIT + 1)
        )
    ).all()
    check_size(lines)
    balances = await reports.debts(session, "json")
    total, vat = sum(d[5] for d in docs), sum(d[4] for d in docs)
    r.blocks.append(
        Stats(
            "Kirim (xaridlar)",
            [
                Stat("Hujjatlar soni", len(docs), "int"),
                Stat("Kirim jami", total),
                Stat("  shundan QQS", vat),
                Stat("Yetkazib beruvchilarga to'landi", await _paid_suppliers(session, start, end)),
                Stat("Hozirgi qarz (kreditorlik)", balances["payable"]),
                Stat("Berilgan bo‘naklar", balances["supplierPrepaid"]),
            ],
        )
    )
    r.blocks.append(
        Table(
            "Yetkazib beruvchilar bo'yicha",
            [("Yetkazib beruvchi", "text"), ("Hujjatlar", "int"), ("QQS", "money"), ("Summa", "money")],
            [[k, *v] for k, v in sorted(by_supplier.items(), key=lambda x: -x[1][2])],
            totals=["Jami", len(docs), vat, total],
            text=[0, 3, 1],
        )
    )
    r.blocks.append(
        Table(
            "Kirim qilingan tovarlar",
            [("Tovar", "text"), ("Birlik", "text"), ("Miqdor", "num"), ("Summa", "money")],
            [[n, u, int(q), int(t)] for n, u, q, t in lines],
            totals=["Jami", "", "", sum(int(x[3]) for x in lines)],
            text=[0, 3, 2, 1],
        )
    )
    r.blocks.append(
        Table(
            "Kirim hujjatlari",
            [("Sana", "datetime"), ("Raqam", "text"), ("Yetkazib beruvchi", "text"), ("Hujjat №", "text"),
             ("QQS", "money"), ("Summa", "money")],
            [[at, num, name or "—", doc, v, t] for at, num, name, doc, v, t in docs],
            totals=["Jami", "", "", "", vat, total],
        )
    )  # fmt: skip


async def build_expenses(session, r: Report) -> None:
    start, end = _span(r.d1, r.d2)
    payroll = get_settings().payroll_enabled
    moves = (
        await session.execute(
            select(CashMovement.created_at, CashMovement.kind, ExpenseCategory.name, CashMovement.method,
                   CashMovement.note, CashMovement.amount, User.full_name, User.username)
            .outerjoin(ExpenseCategory, ExpenseCategory.id == CashMovement.category_id)
            .outerjoin(User, User.id == CashMovement.user_id)
            .where(
                CashMovement.kind.not_in(INTERNAL),
                CashMovement.amount < 0,
                CashMovement.created_at >= start,
                CashMovement.created_at < end,
            )
            .order_by(CashMovement.created_at, CashMovement.id)
        )
    ).all()  # fmt: skip
    fees = legacy_fees(start, end).subquery()
    legacy = await session.execute(
        select(fees, User.full_name, User.username).outerjoin(User, User.id == fees.c.user_id)
    )
    moves.extend((f.created_at, "expense", LEGACY_FEE, f.method, f.note, -f.fee, f.full_name, f.username) for f in legacy)
    moves.sort(key=lambda row: row[0])
    by_kind: dict[str, int] = {}
    for m in moves:
        by_kind[m[1]] = by_kind.get(m[1], 0) - m[5]
    if get_settings().payroll_enabled:
        salary_debt = int(await session.scalar(select(func.coalesce(func.sum(Employee.balance), 0))) or 0)
        runs = list(
            await session.scalars(
                select(PayrollRun)
                .where(
                    PayrollRun.period >= f"{r.d1:%Y-%m}",
                    PayrollRun.period <= f"{r.d2:%Y-%m}",
                    PayrollRun.status == "posted",
                )
                .order_by(PayrollRun.period)
            )
        )
    r.blocks.append(
        Stats(
            "Pul chiqimlari",
            [
                Stat("Xarajatlar", by_kind.get("expense", 0)),
                *([Stat("Ish haqi to'landi", by_kind.get("salary", 0))] if payroll else []),
                Stat("Soliqlar to'landi", by_kind.get("tax", 0)),
                Stat("Egasi oldi", by_kind.get("withdrawal", 0)),
                *(Stat(KIND_LABELS.get(k, k), v) for k, v in sorted(by_kind.items())
                  if k not in {"expense", "tax", "withdrawal", "salary"}),
                *([Stat("Avvalgi boshqa to‘lovlar", by_kind["salary"])] if not payroll and by_kind.get("salary") else []),
                Stat("Jami chiqim", sum(by_kind.values())),
                *([Stat("Xodimlarga ish haqi qarzi (hozir)", salary_debt)] if payroll else []),
            ],
        )
    )
    r.blocks.append(await _expenses_table(session, r.d1, r.d2))
    if get_settings().payroll_enabled:
        r.blocks.append(
            Table(
                "Ish haqi vedomostlari",
                [("Oy", "text"), ("Hisoblangan", "money"), ("JShDS", "money"), ("Ijtimoiy soliq", "money"),
                 ("Qo'lga", "money")],
                [[month_label(date.fromisoformat(x.period + "-01")), x.gross_total, x.pit_total, x.social_total,
                  x.net_total] for x in runs],
                totals=["Jami", sum(x.gross_total for x in runs), sum(x.pit_total for x in runs),
                        sum(x.social_total for x in runs), sum(x.net_total for x in runs)],
                text=[0, 1, 4],
            )
        )  # fmt: skip
    r.blocks.append(
        Table(
            "Chiqimlar ro'yxati",
            [("Sana", "datetime"), ("Turi", "text"), ("Xarajat turi", "text"), ("To'lov", "text"), ("Izoh", "text"),
             ("Kim", "text"), ("Summa", "money")],
            [[at, KIND_LABELS.get(k, k), cat or "", METHOD_LABELS.get(method, method), note, full or login or "", -a]
             for at, k, cat, method, note, a, full, login in moves],
            totals=["Jami", "", "", "", "", "", sum(by_kind.values())],
        )
    )  # fmt: skip


async def build_overview(session, r: Report) -> None:
    s, blocks = await _sales_blocks(session, r.d1, r.d2)
    r.blocks += blocks
    r.blocks.append(await _money_block(session, s))
    start, end = _span(r.d1, r.d2)
    p = await accounting.pnl(session, start, end)
    r.blocks.append(
        Stats(
            "Buxgalteriya (2-shakl)",
            [
                Stat("Sof tushum", p["netRevenue"]),
                Stat("Yalpi foyda", p["grossProfit"]),
                Stat("Xarajatlar", p["sellingExpenses"] + p["adminExpenses"] + p["otherExpenses"]),
                Stat("Sof foyda", p["netProfit"]),
            ],
        )
    )
    _, t = await _tax_rows(session, r.d1, r.d2)
    budget, _ = await _tax_debts(session, r.d2)
    months = t["months"]
    r.blocks.append(
        Stats(
            "Soliqlar (" + (month_label(months[0]) if len(months) == 1 else f"{len(months)} oy") + ")",
            [
                Stat("Hisoblangan", t["amount"]),
                Stat("To'langan", t["paid"]),
                Stat("Byudjetga qarz", budget),
            ],
        )
    )
    value = await reports.batches_value(session, "json")
    al = await alerts(session, full=True)
    r.blocks.append(
        Stats(
            "Ombor",
            [
                Stat("Tannarxdagi qiymati", value["cost"]),
                Stat("Sotuv narxidagi qiymati", value["retail"]),
                Stat("Muddati o'tgan (tannarxda)", value["expired"]),
                Stat("Muddati yaqin partiyalar", len(al["expiring"]), "int"),
                Stat("Kam qolgan tovarlar", len(al["lowStock"]), "int"),
            ],
        )
    )
    debts = await reports.debts(session, "json")
    r.blocks.append(
        Stats(
            "Qarzlar",
            [
                Stat("Mijozlar qarzi (debitorlik)", debts["receivable"]),
                Stat("Muddati o'tgan qarzdorlar", len(al["overdueDebts"]), "int"),
                Stat("Yetkazib beruvchilarga qarz", debts["payable"]),
                Stat("Berilgan bo‘naklar", debts["supplierPrepaid"]),
            ],
        )
    )
    r.blocks.append(await _top_table(session, r.d1, r.d2))
    _, shifts = await _shifts(session, r.d1, r.d2)
    r.blocks.append(shifts)
    r.blocks.append(await _days_table(session, r.d1, r.d2))
    if al.get("fiscalPending") or al.get("fiscalReturnsPending"):
        r.notes.append(
            f"Fiskal chek kutilmoqda: {al.get('fiscalPending', 0)} ta sotuv, "
            f"{al.get('fiscalReturnsPending', 0)} ta qaytarish — kassada ERA chekini skanerlang."
        )
    check = await integrity.check(session)
    if not check["ok"]:
        r.notes.append("Hisob tekshiruvida farq bor — panelda Buxgalteriya → Tekshiruv bo'limini oching.")


def _insight(key: str):
    """Panelning «Hisobotlar» bo'limidagi A–Z hisobot (KPI, taqsimotlar, jadvallar, xulosalar) — bot uchun ham."""

    async def build_section(session, r: Report) -> None:
        data = await insights.build(session, key, r.d1, r.d2)
        doc = insights.to_report(data, r.d1, r.d2, r.pharmacy, r.generated)
        r.blocks.extend(doc.blocks)
        r.notes.extend(doc.notes)

    return build_section


SECTIONS = {
    "all": ("📋", "Umumiy hisobot", build_overview),
    "kassa": ("💰", "Kassa va savdo", build_kassa),
    "tovar": ("🔥", "Tovarlar savdosi", build_products),
    "bux": ("📒", "Buxgalteriya", build_accounting),
    "soliq": ("🧾", "Soliqlar", build_taxes),
    "ombor": ("📦", "Ombor qoldiqlari", build_stock),
    "qarz": ("💳", "Qarzlar", build_debts),
    "smena": ("🔒", "Smenalar", build_shifts),
    "kirim": ("🚚", "Kirim (xaridlar)", build_purchases),
    "xarajat": ("💸", "Xarajatlar", build_expenses),
    "chek": ("🛒", "Cheklar va xaridorlar oqimi", _insight("receipts")),
    "mijoz": ("👥", "Mijozlar", _insight("customers")),
    "inv": ("🔎", "Inventarizatsiya", _insight("counts")),
    "spis": ("🗑", "Hisobdan chiqarish", _insight("writeoffs")),
}


async def build(session, section: str, d1: date, d2: date) -> Report:
    if section not in SECTIONS:
        raise HTTPException(422, "Hisobot bo'limi noto'g'ri")
    if d1 < MIN_DATE or d2 > MAX_DATE:
        raise HTTPException(422, "Sana noto'g'ri")
    if d1 > d2:
        raise HTTPException(422, "Boshlanish sanasi tugash sanasidan keyin bo'lishi mumkin emas")
    if (d2 - d1).days > MAX_DAYS:
        raise HTTPException(422, "Davr juda uzun (10 yildan ko'p)")
    icon, title, fn = SECTIONS[section]
    r = Report(section, icon, title, d1, d2, pharmacy=await store.get(session, "pharmacy"), generated=now())
    await fn(session, r)
    return r


@router.get("/report")
async def service_report(
    session: Session,
    section: str = "all",
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: str = "text",
):
    """Bot hisobotlari: ``format=text`` — Telegram HTML matni, ``pdf`` / ``xlsx`` — o'sha hisobot fayl ko'rinishida."""
    d2 = date_to or today()
    d1 = date_from or d2
    if format not in ("text", "pdf", "xlsx"):
        raise HTTPException(422, "Format noto'g'ri (text, pdf, xlsx)")
    r = await build(session, section, d1, d2)
    await session.close()  # fayl tayyorlanayotganda baza band bo'lmasin
    if format == "xlsx":
        return xlsx.response(await asyncio.to_thread(reportdoc.to_xlsx, r), r.filename + ".xlsx")
    if format == "pdf":
        return Response(
            await asyncio.to_thread(reportdoc.to_pdf, r),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(r.filename + '.pdf')}"},
        )
    return {
        "section": section,
        "title": r.title,
        "icon": r.icon,
        "from": d1.isoformat(),
        "to": d2.isoformat(),
        "period": r.period,
        "text": reportdoc.to_text(r),
    }
