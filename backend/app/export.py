"""Ma'lumotlarni yuklab olish (zaxira paketi): bo'limlar × formatlar.

Bo'limlar: kassa, klientlar, ombor, hisobotlar, hujjatlar. Formatlar: xlsx, pdf, csv, html, json.
Paket (ZIP) ichida, so'ralsa, bazaning to'liq nusxasi ham bo'ladi (`baza/uboxpos.db`): uni boshqa kompyuterdagi
Ubox POS'ga «Zaxiradan tiklash» orqali yuklasangiz — ish qayerda to'xtagan bo'lsa, o'sha yerdan davom etadi
(ochiq smena, kechiktirilgan cheklar, raqamlash, qarzlar, buxgalteriya — hammasi).
Excel/PDF/CSV — odam o'qishi va boshqa dasturlarga berish uchun; tiklash faqat bazadan.
"""

import csv
import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from html import escape
from pathlib import Path

from sqlalchemy import func, select

from app import reportdoc, store
from app.db import now, today
from app.models import (
    Barcode,
    Batch,
    CashMovement,
    Category,
    Customer,
    ExpenseCategory,
    JournalEntry,
    JournalLine,
    Product,
    ProductUnit,
    Purchase,
    PurchaseLine,
    Sale,
    SaleLine,
    SaleReturn,
    Shift,
    StockCount,
    Supplier,
    User,
    Writeoff,
)
from app.reportdoc import Report, Stats, Table
from app.stock import value_of

SECTIONS: dict[str, str] = {
    "kassa": "Kassa",
    "klientlar": "Klientlar",
    "ombor": "Ombor",
    "hisobotlar": "Hisobotlar",
    "hujjatlar": "Hujjatlar",
}
FORMATS: dict[str, str] = {"xlsx": "Excel", "pdf": "PDF", "csv": "CSV", "html": "HTML", "json": "JSON"}
FORMAT_ORDER = list(FORMATS)

STATUS = {"completed": "Sotilgan", "returned": "Qaytarilgan", "partial_return": "Qisman qaytarilgan", "void": "Bekor"}
FISCAL = {"none": "—", "pending": "Urilmagan", "done": "Urilgan", "error": "Xato"}
PURCHASE_STATUS = {"draft": "Qoralama", "posted": "Kirim qilingan", "cancelled": "Bekor"}
COUNT_STATUS = {"open": "Ochiq", "closed": "Yakunlangan", "cancelled": "Bekor"}
METHODS = {
    "cash": "Naqd",
    "card": "Karta",
    "transfer": "O'tkazma",
    "bank": "Bank",
    "credit": "Nasiya",
    "mixed": "Aralash",
}


def _yes(v: bool) -> str:
    return "ha" if v else "yo'q"


async def _users(session) -> dict[int, str]:
    return {u.id: u.full_name or u.username for u in await session.scalars(select(User))}


async def _first_day(session) -> date:
    first = await session.scalar(select(func.min(Sale.created_at)))
    other = await session.scalar(select(func.min(CashMovement.created_at)))
    days = [d.date() for d in (first, other) if d]
    return min(days) if days else today()


# ---------------------------------------------------------------- bo'limlar


async def kassa(session) -> list[Table]:
    from app.routers.cash import KIND_LABELS

    users = await _users(session)
    customers = {c.id: c.name for c in await session.scalars(select(Customer))}
    shifts = {s.id: s.number for s in await session.scalars(select(Shift))}
    sales = list(await session.scalars(select(Sale).order_by(Sale.id)))
    numbers = {s.id: s.number for s in sales}
    t_sales = Table(
        "Cheklar",
        [
            ("Chek №", "text"),
            ("Sana", "datetime"),
            ("Kassir", "text"),
            ("Mijoz", "text"),
            ("Smena", "int"),
            ("Chegirma", "money"),
            ("Jami", "money"),
            ("QQS", "money"),
            ("Naqd", "money"),
            ("Karta", "money"),
            ("O'tkazma", "money"),
            ("Nasiya", "money"),
            ("Qaytarilgan", "money"),
            ("Holati", "text"),
            ("Fiskal", "text"),
        ],
        [
            [
                s.number,
                s.created_at,
                users.get(s.user_id or 0, ""),
                customers.get(s.customer_id or 0, ""),
                shifts.get(s.shift_id or 0),
                s.discount,
                s.total,
                s.vat_total,
                s.paid_cash,
                s.paid_card,
                s.paid_transfer,
                s.paid_credit,
                s.returned_total,
                STATUS.get(s.status, s.status),
                FISCAL.get(s.fiscal_status, s.fiscal_status) + (f" № {s.fiscal_number}" if s.fiscal_number else ""),
            ]
            for s in sales
        ],
    )
    t_sales.totals = [
        "Jami",
        None,
        None,
        None,
        None,
        *[sum(r[i] or 0 for r in t_sales.rows) for i in range(5, 13)],
        None,
        None,
    ]
    lines = (await session.execute(select(SaleLine).order_by(SaleLine.sale_id, SaleLine.id))).scalars().all()
    created = {s.id: s.created_at for s in sales}
    t_lines = Table(
        "Chek qatorlari",
        [
            ("Chek №", "text"),
            ("Sana", "datetime"),
            ("Tovar", "text"),
            ("MXIK", "text"),
            ("Miqdor", "int"),
            ("Birlik", "text"),
            ("Narx", "money"),
            ("Chegirma", "money"),
            ("Summa", "money"),
            ("QQS", "money"),
            ("Tannarx", "money"),
            ("Qaytarildi", "int"),
        ],
        [
            [
                numbers.get(x.sale_id, ""),
                created.get(x.sale_id),
                x.name,
                x.ikpu_code,
                x.qty,
                x.unit_name,
                x.price,
                x.discount,
                x.total,
                x.vat,
                x.cost,
                x.returned_qty,
            ]
            for x in lines
        ],
    )
    returns = list(await session.scalars(select(SaleReturn).order_by(SaleReturn.id)))
    t_returns = Table(
        "Qaytarishlar",
        [
            ("№", "text"),
            ("Sana", "datetime"),
            ("Asl chek", "text"),
            ("Summa", "money"),
            ("Usul", "text"),
            ("Bekor qilish", "text"),
            ("Sabab", "text"),
            ("Kim", "text"),
            ("Fiskal", "text"),
        ],
        [
            [
                r.number,
                r.created_at,
                numbers.get(r.sale_id, ""),
                r.total,
                METHODS.get(r.method, r.method),
                _yes(r.is_void),
                r.reason,
                users.get(r.user_id or 0, ""),
                FISCAL.get(r.fiscal_status, r.fiscal_status) + (f" № {r.fiscal_number}" if r.fiscal_number else ""),
            ]
            for r in returns
        ],
    )
    t_shifts = Table(
        "Smenalar",
        [
            ("Smena", "int"),
            ("Kassir", "text"),
            ("Ochildi", "datetime"),
            ("Yopildi", "datetime"),
            ("Holati", "text"),
            ("Boshlang'ich naqd", "money"),
            ("Bo'lishi kerak", "money"),
            ("Sanalgan", "money"),
            ("Farq", "money"),
            ("Izoh", "text"),
        ],
        [
            [
                s.number,
                users.get(s.user_id, ""),
                s.opened_at,
                s.closed_at,
                "Ochiq" if s.status == "open" else "Yopilgan",
                s.opening_cash,
                s.expected_cash,
                s.counted_cash,
                s.difference,
                s.note,
            ]
            for s in await session.scalars(select(Shift).order_by(Shift.number))
        ],
    )
    cats = {c.id: c.name for c in await session.scalars(select(ExpenseCategory))}
    accounts = {"cash": "Kassa", "bank": "Bank", "transit": "Yo‘ldagi pul (5710)"}
    t_cash = Table(
        "Pul harakatlari",
        [
            ("Sana", "datetime"),
            ("Hisob", "text"),
            ("Usul", "text"),
            ("Turi", "text"),
            ("Summa", "money"),
            ("Xarajat turi", "text"),
            ("Izoh", "text"),
            ("Kim", "text"),
            ("ID", "int"),
            ("Asos hujjati", "text"),
            ("Xarajat QQS", "money"),
            ("Amal guruhi", "text"),
        ],
        [
            [
                m.created_at,
                accounts.get(m.account, m.account),
                METHODS.get(m.method, m.method),
                KIND_LABELS.get(m.kind, m.kind),
                m.amount,
                cats.get(m.category_id or 0, ""),
                m.note,
                users.get(m.user_id or 0, ""),
                m.id,
                m.evidence,
                m.expense_vat,
                m.group_id,
            ]
            for m in await session.scalars(select(CashMovement).order_by(CashMovement.id))
        ],
    )
    return [t_sales, t_lines, t_returns, t_shifts, t_cash]


async def klientlar(session) -> list[Table]:
    from app.routers.cash import KIND_LABELS

    customers = list(await session.scalars(select(Customer).order_by(Customer.name)))
    names = {c.id: c.name for c in customers}
    t_customers = Table(
        "Mijozlar",
        [
            ("ID", "int"),
            ("Ism / ferma", "text"),
            ("Telefon", "text"),
            ("Manzil", "text"),
            ("Hayvonlar", "text"),
            ("Chegirma %", "int"),
            ("Nasiya limiti", "money"),
            ("Qarzi", "money"),
            ("Olingan bo‘nak", "money"),
            ("Qarz sanasi", "date"),
            ("Faol", "text"),
            ("Qo'shilgan", "datetime"),
            ("Izoh", "text"),
        ],
        [
            [
                c.id,
                c.name,
                c.phone,
                c.address,
                ", ".join(map(str, c.animals or [])),
                c.discount_pct,
                c.credit_limit,
                max(c.debt, 0),
                max(-c.debt, 0),
                c.debt_since,
                _yes(c.is_active),
                c.created_at,
                c.note,
            ]
            for c in customers
        ],
    )
    t_customers.totals = [
        "",
        "Jami",
        None,
        None,
        None,
        None,
        None,
        sum(max(c.debt, 0) for c in customers),
        sum(max(-c.debt, 0) for c in customers),
        None,
        None,
        None,
        None,
    ]
    credit_sales = (
        await session.execute(
            select(Sale.created_at, Sale.number, Sale.customer_id, Sale.paid_credit)
            .where(Sale.paid_credit > 0)
            .order_by(Sale.id)
        )
    ).all()
    payments = list(
        await session.scalars(
            select(CashMovement)
            .where(CashMovement.customer_id.is_not(None), CashMovement.kind == "customer_payment")
            .order_by(CashMovement.id)
        )
    )
    history = [[d, names.get(c or 0, ""), f"Nasiyaga sotuv (chek {n})", v, None] for d, n, c, v in credit_sales] + [
        [m.created_at, names.get(m.customer_id or 0, ""), KIND_LABELS.get(m.kind, m.kind), None, m.amount]
        for m in payments
    ]
    # Qarzni qaytarish va hisobdan chiqarish ham kamaytiradi, lekin pul kelmaydi.
    for when, cid, number, amount in await session.execute(
        select(SaleReturn.created_at, Sale.customer_id, SaleReturn.number, SaleReturn.paid_credit)
        .join(Sale, Sale.id == SaleReturn.sale_id)
        .where(SaleReturn.paid_credit > 0)
    ):
        history.append([when, names.get(cid, ""), f"Qaytarish {number}", None, amount])
    for when, cid, kind, amount in await session.execute(
        select(JournalEntry.date, JournalEntry.ref_id, JournalEntry.ref_type, JournalLine.debit - JournalLine.credit)
        .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
        .where(JournalEntry.ref_type.in_(("opening", "baddebt")), JournalLine.account == "4010")
    ):
        label = "Boshlang‘ich qarz" if kind == "opening" else "Umidsiz qarz hisobdan chiqarildi"
        history.append([when, names.get(cid, ""), label, max(amount, 0), max(-amount, 0)])
    history.sort(key=lambda r: r[0])
    t_history = Table(
        "Nasiya va to'lovlar",
        [("Sana", "datetime"), ("Mijoz", "text"), ("Amal", "text"), ("Qarzga yozildi", "money"), ("Qarz kamaydi", "money")],
        history,
    )
    suppliers = list(await session.scalars(select(Supplier).order_by(Supplier.name)))
    t_suppliers = Table(
        "Yetkazib beruvchilar",
        [
            ("ID", "int"),
            ("Nomi", "text"),
            ("Telefon", "text"),
            ("STIR", "text"),
            ("Manzil", "text"),
            ("Bizning qarzimiz", "money"),
            ("Berilgan bo‘nak", "money"),
            ("Faol", "text"),
            ("Izoh", "text"),
        ],
        [
            [s.id, s.name, s.phone, s.inn, s.address, max(s.debt, 0), max(-s.debt, 0), _yes(s.is_active), s.note]
            for s in suppliers
        ],
        totals=["", "Jami", None, None, None, sum(max(s.debt, 0) for s in suppliers),
                sum(max(-s.debt, 0) for s in suppliers), None, None],
    )
    return [t_customers, t_history, t_suppliers]


async def ombor(session) -> list[Table]:
    from app import ops

    products = list(await session.scalars(select(Product).order_by(Product.name)))
    pnames = {p.id: p.name for p in products}
    cats = {c.id: c.name for c in await session.scalars(select(Category))}
    units: dict[int, list[ProductUnit]] = {}
    for u in await session.scalars(select(ProductUnit).order_by(ProductUnit.factor)):
        units.setdefault(u.product_id, []).append(u)
    codes: dict[int, list[str]] = {}
    for b in await session.scalars(select(Barcode)):
        codes.setdefault(b.product_id, []).append(b.code)
    # Har partiya uchun hisobga olingan butun so‘mni yig‘amiz (stock.change_cost bilan bir xil).
    batches = list(await session.scalars(select(Batch).order_by(Batch.product_id, Batch.expiry, Batch.id)))
    left: dict[int, int] = {}
    value: dict[int, int] = {}
    for b in batches:
        left[b.product_id] = left.get(b.product_id, 0) + b.qty_left
        value[b.product_id] = value.get(b.product_id, 0) + value_of(b.qty_left, b.unit_cost)
    t_products = Table(
        "Tovarlar",
        [
            ("ID", "int"),
            ("Nomi", "text"),
            ("Kod", "text"),
            ("Kategoriya", "text"),
            ("Ishlab chiqaruvchi", "text"),
            ("Ta'sir etuvchi modda", "text"),
            ("Birliklar va narxlar", "text"),
            ("Shtrix-kodlar", "text"),
            ("MXIK", "text"),
            ("QQS %", "int"),
            ("Qoldiq (asosiy birlik)", "int"),
            ("Asosiy birlik", "text"),
            ("Qoldiq tannarxi", "money"),
            ("Min. qoldiq", "int"),
            ("Faol", "text"),
        ],
        [
            [
                p.id,
                p.name,
                p.code or "",
                cats.get(p.category_id or 0, ""),
                p.manufacturer,
                p.active_substance,
                "; ".join(
                    f"{u.name}{f' (={u.factor} {p.base_unit})' if u.factor > 1 else ''}: {u.price}"
                    for u in units.get(p.id, [])
                ),
                ", ".join(codes.get(p.id, [])),
                p.ikpu_code,
                p.vat_rate,
                left.get(p.id, 0),
                p.base_unit,
                value.get(p.id, 0),
                p.min_stock,
                _yes(p.is_active),
            ]
            for p in products
        ],
    )
    t_products.totals = ["", "Jami", *[None] * 10, sum(r[12] for r in t_products.rows), None, None]
    t_batches = Table(
        "Partiyalar (qoldiq va muddat)",
        [
            ("Tovar", "text"),
            ("Partiya", "text"),
            ("Yaroqlilik muddati", "date"),
            ("Kelgan", "int"),
            ("Qolgan", "int"),
            ("Birlik tannarxi", "num"),
            ("Qoldiq tannarxi", "money"),
            ("Qabul qilingan", "datetime"),
        ],
        [
            [
                pnames.get(b.product_id, ""),
                b.batch_no,
                b.expiry,
                b.qty_in,
                b.qty_left,
                b.unit_cost,
                value_of(b.qty_left, b.unit_cost),
                b.received_at,
            ]
            for b in batches
        ],
    )
    suppliers = {s.id: s.name for s in await session.scalars(select(Supplier))}
    purchases = list(await session.scalars(select(Purchase).order_by(Purchase.id)))
    pnum = {p.id: p.number for p in purchases}
    t_purchases = Table(
        "Kirimlar",
        [
            ("№", "text"),
            ("Sana", "datetime"),
            ("Yetkazib beruvchi", "text"),
            ("Hujjat №", "text"),
            ("Hujjat sanasi", "date"),
            ("Holati", "text"),
            ("Jami", "money"),
            ("QQS", "money"),
            ("Izoh", "text"),
        ],
        [
            [
                p.number,
                p.created_at,
                suppliers.get(p.supplier_id or 0, ""),
                p.doc_number,
                p.doc_date,
                PURCHASE_STATUS.get(p.status, p.status),
                p.total,
                p.vat_total,
                p.note,
            ]
            for p in purchases
        ],
    )
    t_plines = Table(
        "Kirim qatorlari",
        [
            ("Kirim №", "text"),
            ("Tovar", "text"),
            ("Miqdor", "int"),
            ("Birlik", "text"),
            ("Narx", "money"),
            ("QQS %", "int"),
            ("Summa", "money"),
            ("Partiya", "text"),
            ("Muddat", "date"),
        ],
        [
            [
                pnum.get(x.purchase_id, ""),
                pnames.get(x.product_id, ""),
                x.qty,
                x.unit_name,
                x.cost,
                x.vat_rate,
                x.total,
                x.batch_no,
                x.expiry,
            ]
            for x in await session.scalars(select(PurchaseLine).order_by(PurchaseLine.purchase_id, PurchaseLine.id))
        ],
    )
    t_writeoffs = Table(
        "Hisobdan chiqarish",
        [("№", "text"), ("Sana", "datetime"), ("Sabab", "text"), ("Tannarx", "money"), ("Izoh", "text")],
        [
            [w.number, w.created_at, ops.WRITEOFF_REASONS.get(w.reason, w.reason), w.total_cost, w.note]
            for w in await session.scalars(select(Writeoff).order_by(Writeoff.id))
        ],
    )
    t_counts = Table(
        "Inventarizatsiya",
        [
            ("№", "text"),
            ("Boshlandi", "datetime"),
            ("Yakunlandi", "datetime"),
            ("Holati", "text"),
            ("Qamrov", "text"),
            ("Kamomad", "money"),
            ("Ortiqcha", "money"),
        ],
        [
            [
                c.number,
                c.created_at,
                c.closed_at,
                COUNT_STATUS.get(c.status, c.status),
                c.scope,
                c.shortage_cost,
                c.surplus_cost,
            ]
            for c in await session.scalars(select(StockCount).order_by(StockCount.id))
        ],
    )
    return [t_products, t_batches, t_purchases, t_plines, t_writeoffs, t_counts]


async def hisobotlar(session, d1: date, d2: date) -> list:
    """Butun davr uchun umumiy, buxgalteriya va soliq hisobotlari (bot va paneldagi bilan bir xil raqamlar)."""
    from app.routers import service_reports

    blocks: list = []
    for key in ("all", "bux", "soliq"):
        r = await service_reports.build(session, key, d1, d2)
        blocks += r.blocks
    seen: set[str] = set()
    unique = []
    for b in blocks:  # bo'limlar orasida takrorlangan jadval/ko'rsatkichlar bir marta
        title = getattr(b, "title", "")
        if title in seen:
            continue
        seen.add(title)
        unique.append(b)
    return unique


async def hujjatlar(session) -> list[Table]:
    from app.routers.documents import CATEGORIES, all_files

    files = await all_files(session)
    return [
        Table(
            "Hujjatlar ro'yxati",
            [
                ("Turi", "text"),
                ("Nomi", "text"),
                ("Raqami", "text"),
                ("Sanasi", "date"),
                ("Amal qilish muddati", "date"),
                ("Tomon / bergan idora", "text"),
                ("Fayl", "text"),
                ("Hajmi, KB", "int"),
            ],
            [
                [
                    CATEGORIES.get(d.category, d.category),
                    d.title,
                    d.number,
                    d.doc_date,
                    d.valid_until,
                    d.party,
                    d.file_name,
                    round(d.size / 1024),
                ]
                for d, _ in files
            ],
        )
    ]


# ---------------------------------------------------------------- ko'rinishlar


def _plain(v, kind: str):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%d.%m.%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, float) and kind in ("money", "int"):
        return round(v)
    return v


def to_csv(t: Table) -> bytes:
    """UTF-8 (BOM bilan — Excel o'zbek/kirill harflarini to'g'ri ochadi), ajratuvchi «;» (Excel standart sozlamasi)."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([name for name, _ in t.columns])
    for row in t.rows:
        out = []
        for v, (_, kind) in zip(row, t.columns, strict=False):
            v = _plain(v, kind)
            if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") and not v.lstrip("-").replace(".", "").isdigit():
                v = "'" + v  # Excel'da formula bo'lib bajarilmasin
            out.append(v)
        w.writerow(out)
    if t.totals:
        w.writerow([_plain(v, kind) for v, (_, kind) in zip(t.totals, t.columns, strict=False)])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def _json_value(v):
    if isinstance(v, datetime | date):
        return v.isoformat()
    return v


def to_json(r: Report) -> bytes:
    out: dict = {
        "title": r.title,
        "pharmacy": r.pharmacy.get("name"),
        "generated": r.generated.isoformat(),
        "tables": {},
        "stats": {},
    }
    for b in r.blocks:
        if isinstance(b, Table):
            names = [n for n, _ in b.columns]
            out["tables"][b.title] = [dict(zip(names, map(_json_value, row), strict=False)) for row in b.rows]
        elif isinstance(b, Stats):
            out["stats"][b.title] = {s.label: _json_value(s.value) for s in b.items}
    return json.dumps(out, ensure_ascii=False, indent=1).encode("utf-8")


HTML_STYLE = """
body{font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;color:#1f1e1c;margin:24px;background:#fff}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 8px}.muted{color:#6e6a63}
table{border-collapse:collapse;width:100%;font-size:12.5px;margin-bottom:6px}
th{background:#eceae6;text-align:left;position:sticky;top:0}th,td{padding:4px 7px;border-bottom:1px solid #e3e0da;vertical-align:top}
td.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}tr.t td{font-weight:700;background:#f5f4f1}
nav a{margin-right:12px}@media print{th{position:static}}
"""


def to_html(r: Report) -> bytes:
    tables = [b for b in r.blocks if isinstance(b, Table)]
    parts = [
        "<!doctype html><html lang='uz'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{escape(r.title)}</title><style>{HTML_STYLE}</style></head><body>",
        f"<h1>{escape(r.title)}</h1>",
        f"<p class='muted'>{escape(r.pharmacy.get('name') or '')} · {escape(r.period)} · tuzildi {r.generated:%d.%m.%Y %H:%M} · Ubox POS</p>",
    ]
    if len(tables) > 1:
        parts.append(
            "<nav>" + "".join(f"<a href='#t{i}'>{escape(t.title)}</a>" for i, t in enumerate(tables)) + "</nav>"
        )
    n = 0
    for b in r.blocks:
        if isinstance(b, Stats):
            parts.append(f"<h2>{escape(b.title)}</h2><table>")
            for s in b.items:
                parts.append(
                    f"<tr><td>{escape(s.label)}</td><td class='n'>{escape(reportdoc.fmt(s.value, s.kind, unit=s.kind == 'money'))}</td>"
                    f"<td class='muted'>{escape(s.hint)}</td></tr>"
                )
            parts.append("</table>")
        elif isinstance(b, Table):
            parts.append(
                f"<h2 id='t{n}'>{escape(b.title)} <span class='muted'>({len(b.rows)})</span></h2><table><thead><tr>"
            )
            n += 1
            parts += [f"<th>{escape(name)}</th>" for name, _ in b.columns]
            parts.append("</tr></thead><tbody>")
            for row in b.rows:
                cells = []
                for v, (_, kind) in zip(row, b.columns, strict=False):
                    cls = " class='n'" if kind in reportdoc.NUMERIC else ""
                    cells.append(f"<td{cls}>{escape(reportdoc.fmt(v, kind)) if v not in (None, '') else ''}</td>")
                parts.append("<tr>" + "".join(cells) + "</tr>")
            if b.totals:
                parts.append(
                    "<tr class='t'>"
                    + "".join(
                        f"<td{' class=n' if kind in reportdoc.NUMERIC else ''}>{escape(reportdoc.fmt(v, kind)) if v not in (None, '') else ''}</td>"
                        for v, (_, kind) in zip(b.totals, b.columns, strict=False)
                    )
                    + "</tr>"
                )
            if not b.rows:
                parts.append(f"<tr><td colspan='{len(b.columns)}' class='muted'>Ma'lumot yo'q</td></tr>")
            parts.append("</tbody></table>")
    for note in r.notes:
        parts.append(f"<p class='muted'>• {escape(note)}</p>")
    parts.append("</body></html>")
    return "".join(parts).encode("utf-8")


def slug(title: str) -> str:
    out = "".join(ch if ch.isalnum() else "-" for ch in title.lower().replace("'", "").replace("ʻ", ""))
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-")[:60] or "jadval"


def render(r: Report, fmt: str) -> list[tuple[str, bytes]]:
    """Bitta bo'lim — bitta formatda: [(fayl nomi, mazmun)]. CSV — har jadval alohida fayl."""
    if fmt == "xlsx":
        return [(f"{r.key}.xlsx", reportdoc.to_xlsx(r))]
    if fmt == "pdf":
        return [(f"{r.key}.pdf", reportdoc.to_pdf(r))]
    if fmt == "html":
        return [(f"{r.key}.html", to_html(r))]
    if fmt == "json":
        return [(f"{r.key}.json", to_json(r))]
    if fmt == "csv":
        files = [(f"csv/{slug(b.title)}.csv", to_csv(b)) for b in r.blocks if isinstance(b, Table)]
        stats = [b for b in r.blocks if isinstance(b, Stats)]
        if stats:
            t = Table("Ko'rsatkichlar", [("Bo'lim", "text"), ("Ko'rsatkich", "text"), ("Qiymat", "text")], [])
            t.rows = [[s.title, x.label, reportdoc.fmt(x.value, x.kind)] for s in stats for x in s.items]
            files.insert(0, ("csv/korsatkichlar.csv", to_csv(t)))
        return files
    raise ValueError(fmt)


@dataclass
class Plan:
    sections: list[str]
    formats: list[str]
    with_db: bool


def parse(sections: str | None, formats: str | None, db: bool) -> Plan:
    sec = [s for s in (sections or "").split(",") if s] or list(SECTIONS)
    fmt = [f for f in (formats or "").split(",") if f] or ["xlsx", "pdf", "csv"]
    bad = [s for s in sec if s not in SECTIONS] + [f for f in fmt if f not in FORMATS]
    if bad:
        raise ValueError(f"Noma'lum bo'lim yoki format: {', '.join(bad)}")
    return Plan([s for s in SECTIONS if s in sec], [f for f in FORMAT_ORDER if f in fmt], db)


async def build_reports(session, plan: Plan) -> list[Report]:
    pharmacy = await store.get(session, "pharmacy")
    d1, d2 = await _first_day(session), today()
    out = []
    for key in plan.sections:
        r = Report(key, "", f"{SECTIONS[key]} — barcha ma'lumotlar", d1, d2, pharmacy=pharmacy, generated=now())
        if key == "kassa":
            r.blocks = await kassa(session)
        elif key == "klientlar":
            r.blocks = await klientlar(session)
        elif key == "ombor":
            r.blocks = await ombor(session)
            r.d1 = r.d2 = d2
            r.title = f"Ombor — {d2:%d.%m.%Y} holatiga"
        elif key == "hisobotlar":
            r.title = "Hisobotlar (umumiy, buxgalteriya, soliqlar)"
            r.blocks = await hisobotlar(session, d1, d2)
        elif key == "hujjatlar":
            r.title = "Korxona hujjatlari"
            r.blocks = await hujjatlar(session)
        if (
            any(isinstance(b, Table) and len(b.rows) > reportdoc.PDF_ROW_LIMIT for b in r.blocks)
            and "pdf" in plan.formats
        ):
            r.notes.append(
                f"PDF da har jadvalning birinchi {reportdoc.PDF_ROW_LIMIT} qatori; to'liq ro'yxat Excel va CSV faylda."
            )
        out.append(r)
    return out


README = """Ubox POS — zaxira paketi
========================

Tuzildi: {created}
Apteka: {pharmacy}

Papkalar:
{folders}

{db_note}

Excel, PDF, CSV, HTML va JSON fayllar — o'qish, chop etish va boshqa dasturlarga berish uchun.
Tiklash (boshqa kompyuterga ko'chirish) faqat bazadan bo'ladi: shu ZIP faylning o'zini tanlang.
"""

DB_NOTE = """BAZA (to'liq nusxa): {db}
Yangi kompyuterda: Ubox POS → Sozlamalar → «Zaxiradan tiklash» → shu ZIP faylni tanlang.
Ish qayerda to'xtagan bo'lsa (ochiq smena, kechiktirilgan cheklar, qarzlar, qoldiqlar, buxgalteriya,
hujjatlar) — o'sha yerdan davom etadi. Kirish loginlari va parollar ham nusxadagidek bo'ladi."""


def write_package(target: Path, reports: list[Report], plan: Plan, db_file: Path | None, docs: list) -> dict:
    """ZIP paketni diskka yozadi (katta baza xotirada ushlanmaydi). Manifest qaytaradi."""
    from app.routers.documents import CATEGORIES, folder_name, unique_path

    manifest: dict = {
        "app": "Ubox POS",
        "kind": "uboxpos-backup",
        "version": 1,
        "created": now().isoformat(),
        "sections": plan.sections,
        "formats": plan.formats,
        "files": [],
    }
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for r in reports:
            folder = SECTIONS[r.key]
            for fmt in plan.formats:
                for name, data in render(r, fmt):
                    path = f"{folder}/{name}"
                    z.writestr(path, data)
                    manifest["files"].append(path)
        doc_files: dict[str, str] = {}
        if docs:
            used: set[str] = set()
            for d, data in docs:
                path = unique_path(used, "Hujjatlar/fayllar/" + folder_name(CATEGORIES.get(d.category, d.category)), d)
                z.writestr(path, data)
                manifest["files"].append(path)
                if d.sha256:
                    doc_files.setdefault(d.sha256, path)
        if db_file:
            from app.backup import add_docs

            # Tiklash uchun: paketda hali yo'q hujjat fayllari xesh nomi bilan
            add_docs(z, db_file, skip=set(doc_files))
            manifest["docFiles"] = doc_files
            sha = hashlib.sha256()
            with db_file.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    sha.update(chunk)
            z.write(db_file, "baza/uboxpos.db")
            manifest["db"] = {"path": "baza/uboxpos.db", "sha256": sha.hexdigest(), "size": db_file.stat().st_size}
        folders = "\n".join(f"  {SECTIONS[s]}/" for s in plan.sections) + ("\n  baza/" if db_file else "")
        z.writestr(
            "O'QING.txt",
            README.format(
                created=f"{now():%d.%m.%Y %H:%M}",
                pharmacy=reports[0].pharmacy.get("name", "") if reports else "",
                folders=folders,
                db_note=DB_NOTE.format(db="baza/uboxpos.db")
                if db_file
                else "Bu paketda baza yo'q — undan tiklab bo'lmaydi.",
            ).replace("\n", "\r\n"),
        )
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    return manifest
