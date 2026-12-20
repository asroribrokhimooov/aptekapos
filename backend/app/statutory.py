"""Majburiy hisobotlar kalendari: O'zbekiston qonunchiligi bo'yicha kichik korxona (MChJ, mikrofirma) — chakana
veterinariya aptekasi uchun davriy soliq va moliyaviy hisobotlar, ularning muddati va tayyor hujjati (PDF / Excel).

Manbalar (2026-yil noyabr holatiga):
- Soliq kodeksi: 470-modda 3-qism (aylanmadan olinadigan soliq — har oy, keyingi oyning 15-sanasigacha; yillik —
  15-fevral), 389-modda 1-qism va 407-modda 4-qism (JShDS va ijtimoiy soliq — har oy 15-sanagacha; yillik —
  15-fevral), 273-modda (QQS — keyingi oyning 20-sanasigacha), 339-modda 5-qism (foyda solig'i — choraklik
  20-aprel/iyul/oktabr, yillik 1-mart), 417-modda (mol-mulk solig'i — yillik 1-mart), 431-modda (yer solig'i —
  joriy yil uchun 20-yanvar).
- Moliya vazirligining 181-son buyrug'i bilan tasdiqlangan Nizom (AV 3567-son, 2025-yil 1-yanvardan): BHMS bo'yicha
  yillik moliyaviy hisobot hisobot yilidan keyingi yilning 1-martigacha; mikrofirma va kichik korxonalar faqat
  buxgalteriya balansi (1-shakl) va moliyaviy natijalar to'g'risidagi hisobot (2-shakl)ni topshiradi (7- va 10-bandlar).
  Choraklik moliyaviy hisobot 2023-yildan bekor qilingan (PQ-419, 10.11.2022).
Muddat dam olish kuniga (shanba/yakshanba) to'g'ri kelsa — keyingi ish kuniga suriladi (bayram kunlari hisobga
olinmagan: soliq.uz kalendarini tekshiring). Hisobotlar my.soliq.uz orqali elektron topshiriladi — tizim
topshirishga tayyor raqamlar va hujjatni beradi, yakuniy tasdiqni buxgalter qiladi.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select

from app import store
from app.config import get_settings
from app.db import now, today
from app.models import Employee, JournalEntry, JournalLine, PayrollRun, Setting, TaxAccrual
from app.money import percent
from app.reportdoc import MONTHS, Report, Stat, Stats, Table

DONE_KEY = "statutory_done"  # topshirildi deb belgilanganlar (sozlamalar jadvalida, panelga alohida)
QUARTERS = {1: "I", 2: "II", 3: "III", 4: "IV"}


# Sanasi o'zgarmaydigan bayramlar (oy, kun). Ramazon va Qurbon hayiti har yili boshqa kunga tushadi —
# ular avtomatik hisoblanmaydi (kerak bo'lsa `extra` orqali beriladi).
FIXED_HOLIDAYS = {(1, 1), (3, 8), (3, 21), (5, 9), (9, 1), (10, 1), (12, 8)}


def work_day(d: date, extra: frozenset[date] = frozenset()) -> date:
    """Muddat dam olish yoki bayram kuniga tushsa — keyingi ish kuniga ko'chadi."""
    while d.weekday() >= 5 or (d.month, d.day) in FIXED_HOLIDAYS or d in extra:
        d += timedelta(days=1)
    return d


def work_days(start: date, end: date) -> int:
    """[start, end] oralig'idagi ish kunlari (dushanba–juma, sanasi o'zgarmaydigan bayramlarsiz): tabel normasi."""
    n, d = 0, start
    while d <= end:
        if d.weekday() < 5 and (d.month, d.day) not in FIXED_HOLIDAYS:
            n += 1
        d += timedelta(days=1)
    return n


def next_month(y: int, m: int, day: int) -> date:
    return date(y + (m == 12), 1 if m == 12 else m + 1, day)


@dataclass
class Period:
    code: str  # 2026-10 | 2026-Q3 | 2026
    start: date
    end: date
    label: str


def month_period(y: int, m: int) -> Period:
    end = next_month(y, m, 1) - timedelta(days=1)
    return Period(f"{y}-{m:02d}", date(y, m, 1), end, f"{MONTHS[m - 1]} {y}")


def quarter_period(y: int, q: int) -> Period:
    start = date(y, 3 * q - 2, 1)
    end = next_month(y, 3 * q, 1) - timedelta(days=1)
    return Period(f"{y}-Q{q}", start, end, f"{y}-yil {QUARTERS[q]} chorak")


def year_period(y: int) -> Period:
    return Period(str(y), date(y, 1, 1), date(y, 12, 31), f"{y}-yil")


def parse_period(code: str) -> Period:
    try:
        if "-Q" in code:
            y, q = code.split("-Q")
            if int(q) not in QUARTERS:
                raise ValueError
            return quarter_period(int(y), int(q))
        if "-" in code:
            y, m = code.split("-")
            return month_period(int(y), int(m))
        return year_period(int(code))
    except (ValueError, IndexError) as e:
        raise ValueError("Davr noto'g'ri: 2026-10, 2026-Q3 yoki 2026") from e


@dataclass
class Kind:
    key: str
    title: str
    freq: str  # month | quarter | year
    law: str
    due: Callable[[Period], date]
    regimes: tuple[str, ...] = ("turnover", "vat")
    where: str = "my.soliq.uz"
    note: str = ""
    conditional: bool = False  # faqat shunday soliq ob'ekti bo'lsa (mol-mulk, yer)


KINDS: dict[str, Kind] = {
    k.key: k
    for k in (
        Kind(
            "aylanma",
            "Aylanmadan olinadigan soliq hisob-kitobi",
            "month",
            "Soliq kodeksi 470-modda 3-qism",
            lambda p: next_month(p.start.year, p.start.month, 15),
            ("turnover",),
            note="Soliq hisobot muddatidan kechiktirmay to'lanadi (470-modda 5-qism).",
        ),
        Kind(
            "qqs",
            "Qo'shilgan qiymat solig'i (QQS) hisoboti",
            "month",
            "Soliq kodeksi 273-modda",
            lambda p: next_month(p.start.year, p.start.month, 20),
            ("vat",),
        ),
        Kind(
            "jshds",
            "JShDS va ijtimoiy soliq hisoboti",
            "month",
            "Soliq kodeksi 389-modda 1-qism, 407-modda 4-qism",
            lambda p: next_month(p.start.year, p.start.month, 15),
            note="Ish haqi to'lanmagan oyda ham hisobot topshiriladi (nol ko'rsatkich bilan).",
        ),
        Kind(
            "foyda",
            "Foyda solig'i hisob-kitobi (chorak, o'sib boruvchi)",
            "quarter",
            "Soliq kodeksi 339-modda 5-qism",
            lambda p: next_month(p.end.year, p.end.month, 20),
            ("vat",),
        ),
        Kind(
            "aylanma-yillik",
            "Aylanmadan olinadigan soliq — yillik hisob-kitob",
            "year",
            "Soliq kodeksi 470-modda 3-qism 2-band",
            lambda p: date(p.start.year + 1, 2, 15),
            ("turnover",),
        ),
        Kind(
            "jshds-yillik",
            "JShDS va ijtimoiy soliq — yillik hisobot",
            "year",
            "Soliq kodeksi 389-modda 1-qism 2-band, 407-modda 4-qism",
            lambda p: date(p.start.year + 1, 2, 15),
        ),
        Kind(
            "moliyaviy",
            "Yillik moliyaviy hisobot: buxgalteriya balansi (1-shakl) va moliyaviy natijalar (2-shakl)",
            "year",
            "Moliya vazirligi Nizomi (AV 3567-son), 7- va 10-bandlar; «Buxgalteriya hisobi to'g'risida»gi qonun",
            lambda p: date(p.start.year + 1, 3, 1),
            where="my.soliq.uz (moliyaviy hisobot)",
            note="Rahbar va bosh buxgalter imzolaydi (Nizom 4-band). Mikrofirma/kichik korxona — faqat 1- va 2-shakl.",
        ),
        Kind(
            "foyda-yillik",
            "Foyda solig'i — yillik hisob-kitob",
            "year",
            "Soliq kodeksi 339-modda 5-qism 2-band",
            lambda p: date(p.start.year + 1, 3, 1),
            ("vat",),
        ),
        Kind(
            "mol-mulk",
            "Mol-mulk solig'i — yillik hisob-kitob",
            "year",
            "Soliq kodeksi 417-modda 2-qism",
            lambda p: date(p.start.year + 1, 3, 1),
            note="Korxona balansida bino/inshoot bo'lsa. Summani Soliqlar → «Mol-mulk solig'i» da kiriting.",
            conditional=True,
        ),
        Kind(
            "yer",
            "Yer solig'i (qishloq xo'jaligiga mo'ljallanmagan yer) — joriy yil uchun hisob-kitob",
            "year",
            "Soliq kodeksi 431-modda 1-qism",
            lambda p: date(p.start.year, 1, 20),
            note="Korxonada yer uchastkasi bo'lsa. Summani Soliqlar → «Yer solig'i» da kiriting.",
            conditional=True,
        ),
        Kind(
            "statistika",
            "Yillik statistika hisoboti (kichik korxona)",
            "year",
            "Statistika agentligi shakli (1-KB o'rniga yangi shakl, BHMS yurituvchilar uchun)",
            lambda p: date(p.start.year + 1, 4, 1),
            where="stat.uz (e-statistika)",
            note="Shakl va muddat har yili stat.uz da e'lon qilinadi — topshirishdan oldin tekshiring.",
        ),
    )
}


def enabled(key: str) -> bool:
    return key in KINDS and (get_settings().payroll_enabled or key not in {"jshds", "jshds-yillik"})


def periods(kind: Kind, year: int) -> list[Period]:
    if kind.freq == "month":
        return [month_period(year, m) for m in range(1, 13)]
    if kind.freq == "quarter":
        return [quarter_period(year, q) for q in (1, 2, 3)]  # IV chorak — yillik hisob-kitob bilan
    return [year_period(year)]


async def done_marks(session) -> dict:
    row = await session.get(Setting, DONE_KEY)
    return dict(row.value) if row and isinstance(row.value, dict) else {}


async def set_done(session, key: str, period: str, done: bool) -> None:
    row = await session.get(Setting, DONE_KEY)
    marks = dict(row.value) if row and isinstance(row.value, dict) else {}
    ident = f"{key}:{period}"
    if done:
        marks[ident] = now().isoformat()
    else:
        marks.pop(ident, None)
    if row:
        row.value = marks
    else:
        session.add(Setting(key=DONE_KEY, value=marks))


async def calendar(session, year: int) -> dict:
    """Shu yilda topshiriladigan yoki shu yil davriga tegishli barcha hisobotlar, muddati bo'yicha tartibda."""
    tax = await store.get(session, "tax")
    regime = "vat" if tax["regime"] == "vat_simple" else tax["regime"]
    marks = await done_marks(session)
    d0 = today()
    # Tizim ishlatila boshlangan kundan oldingi davrlar ko'rsatilmaydi (ular uchun ma'lumot yo'q — eski dasturda topshirilgan)
    first = await session.scalar(select(func.min(JournalEntry.date)))
    started = first.date() if first else d0
    items = []
    for kind in KINDS.values():
        if not enabled(kind.key) or regime not in kind.regimes:
            continue
        for y in (year - 1, year):
            for p in periods(kind, y):
                due = work_day(kind.due(p))
                if not (due.year == year or p.start.year == year) or p.end < started or due < started:
                    continue
                mark = marks.get(f"{kind.key}:{p.code}")
                left = (due - d0).days
                if mark:
                    status = "done"
                elif d0 <= p.end and kind.key != "yer":
                    status = "open"  # davr hali tugamagan — hujjat oraliq ko'rinishda
                elif left < 0:
                    status = "overdue"
                elif left <= 7:
                    status = "soon"
                else:
                    status = "ready"
                items.append(
                    {
                        "key": kind.key,
                        "title": kind.title,
                        "freq": kind.freq,
                        "period": p.code,
                        "periodLabel": p.label,
                        "from": p.start.isoformat(),
                        "to": p.end.isoformat(),
                        "due": due.isoformat(),
                        "daysLeft": left,
                        "status": status,
                        "doneAt": mark,
                        "law": kind.law,
                        "where": kind.where,
                        "note": kind.note,
                        "conditional": kind.conditional,
                    }
                )
    items.sort(key=lambda i: (i["due"], i["key"]))
    return {
        "year": year,
        "regime": regime,
        "items": items,
        "next": next((i for i in items if i["status"] in ("soon", "ready", "overdue")), None),
        "overdue": sum(1 for i in items if i["status"] == "overdue"),
        "since": started.isoformat(),
    }


# ---------------------------------------------------------------- hujjatlar


def _dt(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def _head(r: Report, kind: Kind, p: Period, pharmacy: dict) -> None:
    due = work_day(kind.due(p))
    r.blocks.append(
        Stats(
            "Rekvizitlar",
            [
                Stat("Korxona", pharmacy.get("legalName") or pharmacy.get("name") or "", "text"),
                Stat("STIR", pharmacy.get("inn") or "— (Sozlamalarda kiriting)", "text"),
                Stat("Manzil", pharmacy.get("address") or "", "text"),
                Stat("Hisobot davri", p.label, "text"),
                Stat("Topshirish muddati", due, "date"),
                Stat("Qayerga", kind.where, "text"),
                Stat("Asos", kind.law, "text"),
            ],
        )
    )


async def _turnover_month(session, p: Period) -> dict:
    from app.routers import taxes

    calc = await taxes.calculate(session, p.code)
    item = next((i for i in calc["items"] if i["type"] == "turnover"), None) or {}
    return {"calc": calc, "item": item}


async def build_aylanma(session, r: Report, p: Period) -> None:
    from app.routers import reports

    data = await _turnover_month(session, p)
    calc, it = data["calc"], data["item"]
    amount = it.get("amount", 0)
    r.blocks.append(
        Stats(
            "Soliq hisob-kitobi",
            [
                Stat("Sotuvdan tushum (qaytarishlar ayirilgan)", calc["revenue"]),
                Stat("Boshqa daromadlar", max(calc["otherIncome"], 0)),
                Stat("Soliq solinadigan baza", it.get("base", 0)),
                Stat("Soliq stavkasi", it.get("rate", 0), "pct"),
                Stat("Hisoblangan soliq", amount),
                Stat("Buxgalteriyada hisoblab yozilgan", it.get("accrued") or 0),
                Stat("Shu oyda to'langan", it.get("paid", 0)),
                Stat("To'lanishi kerak (qoldiq)", max(amount - it.get("paid", 0), 0)),
            ],
        )
    )
    sales = await reports.sales_report(session, p.start, p.end, "day", "json")
    t = sales["totals"]
    r.blocks.append(
        Table(
            "Kunlar bo'yicha tushum",
            [("Sana", "date"), ("Cheklar", "int"), ("Sotuv", "money"), ("Qaytarish", "money"), ("Sof tushum", "money")],
            [[date.fromisoformat(i["key"]), i["count"], i["revenue"], i["returns"], i["net"]] for i in sales["items"]],
            totals=["Jami", t["count"], t["revenue"], t["returns"], t["net"]],
        )
    )
    if not it.get("accrued"):
        r.notes.append(
            "Soliq buxgalteriyada hali hisoblab yozilmagan: Soliqlar bo'limida «Hisoblash» tugmasini bosing."
        )


async def build_aylanma_year(session, r: Report, p: Period) -> None:
    rows = []
    for m in range(1, 13):
        mp = month_period(p.start.year, m)
        if mp.start > today():
            break
        data = await _turnover_month(session, mp)
        it = data["item"]
        rows.append(
            [
                mp.label,
                data["calc"]["revenue"],
                it.get("base", 0),
                it.get("rate", 0),
                it.get("amount", 0),
                it.get("paid", 0),
            ]
        )
    r.blocks.append(
        Table(
            "Oylar bo'yicha",
            [
                ("Oy", "text"),
                ("Tushum", "money"),
                ("Soliq bazasi", "money"),
                ("Stavka", "pct"),
                ("Hisoblangan", "money"),
                ("To'langan", "money"),
            ],
            rows,
            totals=[
                "Jami",
                sum(x[1] for x in rows),
                sum(x[2] for x in rows),
                None,
                sum(x[4] for x in rows),
                sum(x[5] for x in rows),
            ],
        )
    )


async def build_qqs(session, r: Report, p: Period) -> None:
    from app.routers import taxes

    calc = await taxes.calculate(session, p.code)
    it = next((i for i in calc["items"] if i["type"] == "vat"), {})
    r.blocks.append(
        Stats(
            "QQS hisob-kitobi",
            [
                Stat("Sotuvdan tushum (QQS bilan)", calc["revenue"]),
                Stat("Sotuv bo'yicha QQS (hisoblangan)", it.get("outputVat", 0)),
                Stat("Kirim bo'yicha QQS (hisobga olinadigan)", it.get("inputVat", 0)),
                Stat("Oldingi davrlardan o'tgan", it.get("carriedVat", 0)),
                Stat("Byudjetga to'lanadigan QQS", it.get("amount", 0)),
                Stat("To'langan", it.get("paid", 0)),
            ],
        )
    )
    from app.models import Purchase, Sale, SaleLine, SaleReturn, SaleReturnLine, Supplier

    d1, d2 = _dt(p.start), _dt(p.end + timedelta(days=1))
    # 1-ilova: realizatsiya QQS stavkalari bo'yicha (qaytarishlar ayirilgan)
    by_rate: dict[int, list[int]] = {}
    sold = await session.execute(
        select(SaleLine.vat_rate, func.sum(SaleLine.total), func.sum(SaleLine.vat))
        .join(Sale, Sale.id == SaleLine.sale_id)
        .where(Sale.created_at >= d1, Sale.created_at < d2)
        .group_by(SaleLine.vat_rate)
    )
    for rate, total, vat in sold.all():
        row = by_rate.setdefault(int(rate or 0), [0, 0])
        row[0] += int(total or 0) - int(vat or 0)
        row[1] += int(vat or 0)
    back = await session.execute(
        select(SaleLine.vat_rate, func.sum(SaleReturnLine.total), func.sum(SaleReturnLine.vat))
        .join(SaleReturn, SaleReturn.id == SaleReturnLine.return_id)
        .join(SaleLine, SaleLine.id == SaleReturnLine.line_id)
        .where(SaleReturn.created_at >= d1, SaleReturn.created_at < d2)
        .group_by(SaleLine.vat_rate)
    )
    for rate, total, vat in back.all():
        row = by_rate.setdefault(int(rate or 0), [0, 0])
        row[0] -= int(total or 0) - int(vat or 0)
        row[1] -= int(vat or 0)
    rows = [
        [f"{rate}%" if rate else "QQSsiz (0% / ozod)", base, vat, base + vat]
        for rate, (base, vat) in sorted(by_rate.items(), reverse=True)
    ]
    r.blocks.append(
        Table(
            "1-ilova. Realizatsiya QQS stavkalari bo'yicha",
            [("Stavka", "text"), ("Soliq bazasi (QQSsiz)", "money"), ("QQS", "money"), ("QQS bilan", "money")],
            rows,
            totals=["Jami", sum(x[1] for x in rows), sum(x[2] for x in rows), sum(x[3] for x in rows)],
            text=[0, 2],
        )
    )
    # 2-ilova: hisobga olinadigan QQS — xaridlar bo'yicha hisob-fakturalar (ESF) reestri
    purchases = (
        await session.execute(
            select(Purchase, Supplier.name, Supplier.inn)
            .outerjoin(Supplier, Supplier.id == Purchase.supplier_id)
            .where(Purchase.status == "posted", Purchase.kind == "purchase", Purchase.vat_total > 0)
            .where(Purchase.posted_at >= d1, Purchase.posted_at < d2)
            .order_by(Purchase.posted_at)
        )
    ).all()
    esf_label = {"none": "yo'q", "pending": "kutilmoqda", "confirmed": "tasdiqlangan", "rejected": "rad etilgan"}
    prow = [
        [
            name or "—",
            inn or "—",
            pu.esf_number or pu.doc_number or "—",
            pu.esf_date or pu.doc_date,
            esf_label.get(pu.esf_status or "none", pu.esf_status),
            pu.total - pu.vat_total,
            pu.vat_total,
        ]
        for pu, name, inn in purchases
    ]
    r.blocks.append(
        Table(
            "2-ilova. Xaridlar bo'yicha hisob-fakturalar reestri (kirim QQS)",
            [
                ("Yetkazib beruvchi", "text"),
                ("STIR", "text"),
                ("ESF raqami", "text"),
                ("Sana", "date"),
                ("ESF holati", "text"),
                ("Qiymati (QQSsiz)", "money"),
                ("QQS", "money"),
            ],
            prow,
            totals=["Jami", None, None, None, None, sum(x[5] for x in prow), sum(x[6] for x in prow)],
        )
    )
    unconfirmed = [x for x in prow if x[4] != "tasdiqlangan"]
    if unconfirmed:
        r.notes.append(
            f"{len(unconfirmed)} ta kirimda ESF tasdiqlanmagan (QQS {sum(x[6] for x in unconfirmed):,} so'm): "
            "kirim QQSni hisobga olish uchun ESF Didox/Faktura.uz da tasdiqlangan bo'lishi shart."
        )
    expense_vat = int(
        await session.scalar(
            select(func.coalesce(func.sum(JournalLine.debit), 0))
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
            .where(JournalLine.account == "4410", JournalEntry.ref_type == "cash")
            .where(JournalEntry.date >= d1, JournalEntry.date < d2)
        )
        or 0
    )
    if expense_vat:
        r.notes.append(
            f"Xarajatlar (ijara, kommunal va h.k.) bo'yicha kirim QQS: {expense_vat:,} so'm (2-ilovaga qo'shiladi)."
        )


async def _pnl_block(session, title: str, d1: date, d2: date) -> tuple[dict, Stats]:
    from app.routers.accounting import pnl

    data = await pnl(session, _dt(d1), _dt(d2 + timedelta(days=1)))
    return data, Stats(
        title,
        [
            Stat("Sof tushum", data["netRevenue"]),
            Stat("Sotilgan tovarlar tannarxi", data["cogs"]),
            Stat("Yalpi foyda", data["grossProfit"]),
            Stat("Davr xarajatlari", data["sellingExpenses"] + data["adminExpenses"] + data["otherExpenses"]),
            Stat("Boshqa daromadlar", data["otherIncome"]),
            Stat("Soliq to'lagunga qadar foyda", data["profitBeforeTax"]),
        ],
    )


async def build_foyda(session, r: Report, p: Period) -> None:
    tax = await store.get(session, "tax")
    data, block = await _pnl_block(session, f"Yil boshidan {p.end:%d.%m.%Y} gacha", date(p.start.year, 1, 1), p.end)
    base = max(0, data["profitBeforeTax"])
    rate = float(tax["profitRate"])
    block.items += [Stat("Soliq stavkasi", rate, "pct"), Stat("Hisoblangan foyda solig'i", percent(base, rate))]
    r.blocks.append(block)


async def _payroll(session, d1: date, d2: date) -> list[PayrollRun]:
    codes = []
    d = d1
    while d <= d2:
        codes.append(f"{d:%Y-%m}")
        d = next_month(d.year, d.month, 1)
    return list(
        await session.scalars(
            select(PayrollRun)
            .where(PayrollRun.period.in_(codes), PayrollRun.status == "posted")
            .order_by(PayrollRun.period)
        )
    )


async def build_jshds(session, r: Report, p: Period) -> None:
    runs = await _payroll(session, p.start, p.end)
    tax = await store.get(session, "tax")
    per: dict[int, list] = {}
    for run in runs:
        for line in run.lines:
            e = line.employee
            row = per.setdefault(e.id, [e.full_name, e.pinfl, e.position, 0, 0, 0, 0, 0])
            row[3] += line.gross
            row[4] += line.pit
            row[5] += line.inps or 0
            row[6] += line.social
            row[7] += line.net
    rows = sorted(per.values(), key=lambda x: x[0])
    headcount = len(rows) or int(
        await session.scalar(select(func.count()).select_from(Employee).where(Employee.is_active.is_(True))) or 0
    )
    r.blocks.append(
        Stats(
            "Jami",
            [
                Stat("Xodimlar soni", headcount, "int"),
                Stat("Hisoblangan ish haqi", sum(x[3] for x in rows)),
                Stat(f"JShDS ({tax['pitRate']}%)", sum(x[4] for x in rows)),
                Stat("shu jumladan INPS (shaxsiy jamg'arib boriladigan pensiya)", sum(x[5] for x in rows)),
                Stat(f"Ijtimoiy soliq ({tax['socialRate']}%)", sum(x[6] for x in rows)),
                Stat("Qo'lga to'lanadigan", sum(x[7] for x in rows)),
            ],
        )
    )
    r.blocks.append(
        Table(
            "Xodimlar bo'yicha",
            [
                ("F.I.Sh.", "text"),
                ("JShShIR (PINFL)", "text"),
                ("Lavozimi", "text"),
                ("Hisoblangan", "money"),
                ("JShDS", "money"),
                ("sh.j. INPS", "money"),
                ("Ijtimoiy soliq", "money"),
                ("Qo'lga", "money"),
            ],
            rows,
            totals=["Jami", None, None, *[sum(x[i] for x in rows) for i in range(3, 8)]],
        )
    )
    if not runs:
        r.notes.append("Bu davrda ish haqi vedomosti tasdiqlanmagan — hisobot nol ko'rsatkich bilan topshiriladi.")
    missing = [x[0] for x in rows if not x[1]]
    if missing:
        r.notes.append("JShShIR (PINFL) kiritilmagan: " + ", ".join(missing) + " — Ish haqi → Xodimlar da to'ldiring.")


async def build_moliyaviy(session, r: Report, p: Period) -> None:
    """Yillik moliyaviy hisobot: 1- va 2-shakl (majburiy), 4- va 5-shakl (kichik korxona uchun ixtiyoriy)."""
    from app import forms

    y = p.start.year
    for n in (1, 2, 4, 5):
        f = await forms.build(session, n, y, on=p.end)
        cols = [(c, "money") for c in f["columns"]]
        rows = [
            [x["code"], ("    " if x["kind"] == "sub" else "") + x["name"], *(x["values"] or [None] * len(cols))]
            for x in f["rows"]
        ]
        r.blocks.append(Table(f["title"], [("Satr kodi", "text"), ("Ko'rsatkich", "text"), *cols], rows))
        if not f["ok"]:
            r.notes.append(f"{f['title']}: nazorat tenglamasi bajarilmadi — Buxgalteriya → Tekshiruv bo'limini oching.")
    r.notes += [
        "Mikrofirma va kichik korxonalar faqat 1- va 2-shaklni topshiradi; 4- va 5-shakl ichki tahlil uchun.",
        "Shakllar Moliya vazirligining 140-son buyrug'i tuzilmasida (satr kodlari bilan); my.soliq.uz dagi rasmiy "
        "elektron shaklga buxgalter ko'chiradi va rahbar bilan imzolaydi.",
    ]


async def build_manual_tax(session, r: Report, p: Period, tax_type: str) -> None:
    rows = list(
        await session.scalars(
            select(TaxAccrual)
            .where(TaxAccrual.tax_type == tax_type, TaxAccrual.period.like(f"{p.start.year}-%"))
            .order_by(TaxAccrual.period)
        )
    )
    r.blocks.append(
        Table(
            "Hisoblangan summalar",
            [("Davr", "text"), ("Soliq bazasi", "money"), ("Summa", "money"), ("Izoh", "text")],
            [[a.period, a.base, a.amount, a.note] for a in rows],
            totals=["Jami", None, sum(a.amount for a in rows), None],
        )
    )
    if not rows:
        r.notes.append(
            "Bu yil uchun summa kiritilmagan. Soliq ob'ekti (bino, yer) bo'lmasa — hisobot talab qilinmaydi."
        )


async def build_statistika(session, r: Report, p: Period) -> None:
    from app.routers.accounting import balance_sheet

    data, block = await _pnl_block(session, "Yillik ko'rsatkichlar", p.start, p.end)
    bal = await balance_sheet(session, p.end)
    staff = 0
    if get_settings().payroll_enabled:
        staff = int(
            await session.scalar(select(func.count()).select_from(Employee).where(Employee.is_active.is_(True))) or 0
        )
    block.items += [
        Stat("Sof foyda", data["netProfit"]),
        Stat("Aktivlar jami (yil oxiriga)", bal["totalAssets"]),
        *([Stat("Xodimlar soni (faol)", staff, "int")] if get_settings().payroll_enabled else []),
    ]
    r.blocks.append(block)


BUILDERS: dict[str, Callable[..., Awaitable[None]]] = {
    "aylanma": build_aylanma,
    "aylanma-yillik": build_aylanma_year,
    "qqs": build_qqs,
    "jshds": build_jshds,
    "jshds-yillik": build_jshds,
    "foyda": build_foyda,
    "foyda-yillik": build_foyda,
    "moliyaviy": build_moliyaviy,
    "mol-mulk": lambda s, r, p: build_manual_tax(s, r, p, "property"),
    "yer": lambda s, r, p: build_manual_tax(s, r, p, "land"),
    "statistika": build_statistika,
}


async def build(session, key: str, code: str) -> Report:
    if not enabled(key):
        raise ValueError("Hisobot turi noto'g'ri")
    kind = KINDS[key]
    p = parse_period(code)
    expected = {"month": "-" in code and "-Q" not in code, "quarter": "-Q" in code, "year": "-" not in code}[kind.freq]
    if not expected:
        raise ValueError("Bu hisobot uchun davr turi mos emas")
    pharmacy = await store.get(session, "pharmacy")
    r = Report(f"{key}-{p.code}", "", f"{kind.title} — {p.label}", p.start, p.end, pharmacy=pharmacy, generated=now())
    _head(r, kind, p, pharmacy)
    await BUILDERS[key](session, r, p)
    if today() <= p.end:
        r.notes.insert(0, "Davr hali tugamagan — raqamlar oraliq (bugungi holat bo'yicha).")
    if kind.note:
        r.notes.append(kind.note)
    return r
