"""Buxgalteriya: O'zbekiston BHMS 21 hisobvaraqlar rejasining apteka uchun kerakli qismi va avtomatik provodkalar.

Har bir operatsiya `post()` orqali ikki tomonlama yozuv bo'lib tushadi: debet yig'indisi = kredit yig'indisi.
Hisobotlar (aylanma-saldo, balans, moliyaviy natijalar) faqat shu jurnaldan quriladi.

Hisoblar buxgalter tavsiyasi bo'yicha guruhlangan (`GROUPS`): tovar va materiallar, xodimlar, yetkazib beruvchilar va
qarzdorlik, soliqlar, xarajat va yo'qotishlar. Tovar hisobi — sozlamaga ko'ra 2920 (chakana savdo) yoki 2810 (ombor):
operatsiyalar `GOODS` taxallusini yozadi, `post()` uni haqiqiy hisobga almashtiradi.
"""

from contextvars import ContextVar
from datetime import date as Date
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import now, today
from app.models import BalanceSnapshot, JournalEntry, JournalLine, PeriodClose

# Oyni yopish jarayonining o'z provodkalari (eskirish, rezerv) qulfdan o'tadi
closing: ContextVar[bool] = ContextVar("closing", default=False)
GRACE_DAY = 25  # avtomatik yopilgan oyga keyingi oyning shu kunigacha ish haqi/soliq yozish mumkin


def _grace_end(period: str) -> Date:
    y, m = int(period[:4]), int(period[5:7])
    y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return Date(y, m, GRACE_DAY)


async def check_open(session: AsyncSession, when: datetime | None) -> None:
    """Yopilgan oyga yozuv qo'shish/o'chirish taqiqlanadi: topshirilgan hisobot bazadagi raqamdan farq qilmasin.
    Qo'lda yopilgan oy — darhol qulf; avtomatik yopilgan oy — keyingi oyning 25-sanasigacha ochiq (ish haqi va
    soliq o'sha oy sanasi bilan yoziladi)."""
    if when is None or closing.get():
        return
    current = today().replace(day=1)
    if when.date() >= current:
        return
    period = f"{when:%Y-%m}"
    row = await session.get(PeriodClose, period)
    if row and (not row.auto or today() > _grace_end(period)):
        raise HTTPException(
            409,
            f"{period} oyi yopilgan — unga yozuv kiritib bo'lmaydi. Kerak bo'lsa, Buxgalteriya → Oy yopilishi "
            "bo'limida oyni qayta oching (buxgalter bilan kelishib).",
        )


# kod: (nomi, turi) — turi: A aktiv, C aktivni kamaytiruvchi (kontr-aktiv), L majburiyat, E kapital,
# R daromad, X xarajat
ACCOUNTS: dict[str, tuple[str, str]] = {
    "0130": ("Asosiy vositalar: mashina va uskunalar", "A"),
    "0140": ("Asosiy vositalar: mebel va ofis jihozlari", "A"),
    "0150": ("Asosiy vositalar: kompyuter va hisoblash texnikasi", "A"),
    "0160": ("Asosiy vositalar: transport vositalari", "A"),
    "0190": ("Boshqa asosiy vositalar", "A"),
    "0200": ("Asosiy vositalarning eskirishi (amortizatsiya)", "C"),
    "1010": ("Xom ashyo va materiallar", "A"),
    "1080": ("Inventar va xo'jalik jihozlari", "A"),
    "2810": ("Ombordagi tovarlar (tayyor mahsulot)", "A"),
    "2920": ("Chakana savdodagi tovarlar", "A"),
    "4010": ("Xaridorlardan olinadigan schyotlar (nasiya)", "A"),
    "4210": ("Xodimlarga berilgan bo'naklar (avans)", "A"),
    "4310": ("Yetkazib beruvchilarga berilgan bo'naklar", "A"),
    "4410": ("Byudjetga bo'nak to'lovlari (kirim QQS)", "A"),
    "4710": ("Xodimlarning boshqa operatsiyalar bo'yicha qarzi", "A"),
    "4810": ("Turli debitorlar", "A"),
    "4860": ("Kamomad va yo'qotishlar bo'yicha undiriladigan summalar", "A"),
    "4910": ("Shubhali qarzlar bo'yicha rezerv", "C"),
    "5010": ("Kassa (milliy valyutada)", "A"),
    "5110": ("Hisob-kitob schyoti (bank)", "A"),
    "5710": ("Yo'ldagi pul mablag'lari (karta/o'tkazma, bankka hali tushmagan)", "A"),
    "5910": ("Kamomad va qimmatliklarning buzilishidan yo'qotishlar", "A"),
    "6010": ("Yetkazib beruvchilarga to'lanadigan schyotlar", "L"),
    "6410": ("Byudjetga to'lovlar bo'yicha qarz (umumiy, eski yozuvlar)", "L"),
    "6411": ("Byudjetga qarz: aylanmadan olinadigan soliq", "L"),
    "6412": ("Byudjetga qarz: QQS", "L"),
    "6413": ("Byudjetga qarz: foyda solig'i", "L"),
    "6414": ("Byudjetga qarz: JShDS", "L"),
    "6415": ("Byudjetga qarz: mol-mulk, yer va boshqa soliqlar", "L"),
    "6416": ("Byudjetga qarz: dividend solig'i", "L"),
    "6520": ("Davlat maqsadli fondlariga to'lovlar (ijtimoiy soliq)", "L"),
    "6521": ("Davlat maqsadli fondlari: INPS (jamg'arib boriladigan pensiya)", "L"),
    "6610": ("Ta'sischilarga dividendlar bo'yicha qarz", "L"),
    "6710": ("Mehnatga haq to'lash bo'yicha xodimlarga qarz", "L"),
    "8330": ("Ta'sischilarning ulushlari (qo'shilgan mablag')", "E"),
    "8710": ("Taqsimlanmagan foyda (qoplanmagan zarar)", "E"),
    "9020": ("Tovarlarni sotishdan daromad", "R"),
    "9040": ("Sotilgan tovarlarning qaytarilishi", "R"),
    "9120": ("Sotilgan tovarlar tannarxi", "X"),
    "9210": ("Asosiy vositalarning chiqib ketishi (oraliq hisob)", "X"),
    "9310": ("Asosiy vositalar chiqib ketishidan foyda", "R"),
    "9390": ("Boshqa operatsion daromadlar", "R"),
    "9410": ("Sotish xarajatlari", "X"),
    "9420": ("Ma'muriy xarajatlar", "X"),
    "9430": ("Boshqa operatsion xarajatlar", "X"),
    "9810": ("Daromad (foyda) solig'i bo'yicha xarajatlar", "X"),
    "9820": ("Foydadan to'lanadigan boshqa soliqlar (aylanma solig'i)", "X"),
}

# Buxgalter tavsiyasi: savdoda eng kerakli schyotlar shu guruhlarda kuzatiladi (panel va hisobot to'plami)
GROUPS: list[tuple[str, str, list[str]]] = [
    ("goods", "Tovar va materiallar hisobi", ["2810", "2920", "1010", "1080"]),
    ("staff", "Xodimlar bilan hisob-kitoblar", ["4210", "4710", "6710"]),
    ("partners", "Yetkazib beruvchilar va qarzdorlik", ["4310", "4860", "4810", "4910", "6010"]),
    ("taxes", "Soliq va majburiy to'lovlar", ["6411", "6412", "6413", "6414", "6415", "6416", "6410", "6520", "6521"]),
    ("losses", "Xarajatlar va yo'qotishlar", ["5910", "9430", "0200"]),
]

ASSET_ACCOUNTS = ("0130", "0140", "0150", "0160", "0190")
GOODS_ACCOUNTS = ("2810", "2920")
MATERIAL_ACCOUNTS = ("1010", "1080")
EXPENSE_ACCOUNTS = ("9410", "9420", "9430")

CASH = "5010"
BANK = "5110"
TRANSIT = "5710"  # karta/o'tkazma bilan tushgan, bankka hali o'tmagan pul (ekvayring)

# Soliq turi -> byudjet oldidagi qarz subhisobi (har soliq bo'yicha qarz alohida ko'rinadi)
TAX_SUB: dict[str, str] = {
    "turnover": "6411",
    "vat": "6412",
    "profit": "6413",
    "pit": "6414",
    "property": "6415",
    "land": "6415",
    "other": "6415",
    "dividend": "6416",
    "social": "6520",
    "sole_social": "6520",
    "inps": "6521",
}
BUDGET_ACCOUNTS = ("6410", "6411", "6412", "6413", "6414", "6415", "6416")
GOODS = "GOODS"  # taxallus: sozlamadagi tovar hisobi (2920 yoki 2810)
DEFAULT_GOODS = "2920"


def money_account(method: str) -> str:
    return CASH if method == "cash" else BANK


class Unbalanced(ValueError):
    pass


async def goods_account(session: AsyncSession) -> str:
    from app import store

    cfg = await store.get(session, "accounting")
    acc = str(cfg.get("stockAccount") or DEFAULT_GOODS)
    return acc if acc in GOODS_ACCOUNTS else DEFAULT_GOODS


async def post(
    session: AsyncSession,
    ref_type: str,
    ref_id: int | None,
    description: str,
    lines: list[tuple[str, int, int]],
    *,
    user_id: int | None = None,
    date: datetime | None = None,
) -> JournalEntry | None:
    """lines: [(hisob, debet, kredit)]. Nol qatorlar tashlanadi; hammasi nol bo'lsa yozuv yaratilmaydi."""
    await check_open(session, date)  # bo'sh yozuv ham: yopilgan oyning hujjatlari (soliq, ish haqi) o'zgarmasin
    clean = [(a, int(d), int(c)) for a, d, c in lines if int(d) or int(c)]
    if not clean:
        return None
    if any(a == GOODS for a, _, _ in clean):
        goods = await goods_account(session)
        clean = [(goods if a == GOODS else a, d, c) for a, d, c in clean]
    for a, _, _ in clean:
        if a not in ACCOUNTS:
            raise ValueError(f"Noma'lum hisob: {a}")
    # Bir hisobning qatorlari birlashtiriladi va sof qiymatga keltiriladi (manfiy summa qarama-qarshi tomonga o'tadi)
    net: dict[str, int] = {}
    for a, d, c in clean:
        net[a] = net.get(a, 0) + d - c
    norm = [(a, v, 0) if v > 0 else (a, 0, -v) for a, v in net.items() if v]
    if sum(d for _, d, _ in norm) != sum(c for _, _, c in norm):
        raise Unbalanced(f"Provodka muvozanatda emas: {norm}")
    if not norm:
        return None
    entry = JournalEntry(
        date=date or now(),
        ref_type=ref_type,
        ref_id=ref_id,
        description=description[:300],
        user_id=user_id,
        lines=[JournalLine(account=a, debit=d, credit=c) for a, d, c in norm],
    )
    session.add(entry)
    await session.flush()
    await invalidate_snapshots(session, entry.date)
    return entry


async def remove(session: AsyncSession, entry_id: int | None) -> None:
    if entry_id:
        entry = await session.get(JournalEntry, entry_id)
        if entry is not None:
            await check_open(session, entry.date)
            await invalidate_snapshots(session, entry.date)
        await session.execute(delete(JournalEntry).where(JournalEntry.id == entry_id))


# ---------------------------------------------------------------- balans snapshotlari


async def invalidate_snapshots(session: AsyncSession, when: datetime | None = None) -> None:
    """`when` dan keyin tugaydigan snapshotlar eskiradi (when=None — hammasi). Joriy oy yozuvlari uchun so'rov yo'q:
    snapshot faqat yopilgan (o'tgan) oylar uchun bo'ladi."""
    if when is not None and when >= datetime.combine(today().replace(day=1), datetime.min.time()):
        return
    stmt = delete(BalanceSnapshot)
    if when is not None:
        stmt = stmt.where(BalanceSnapshot.cutoff > when)
    await session.execute(stmt)


async def take_snapshot(session: AsyncSession, period: str, cutoff: datetime) -> None:
    """`cutoff` gacha bo'lgan barcha provodkalar aylanmasi (oldingi snapshot + oradagi yozuvlar)."""
    base = await session.scalar(
        select(BalanceSnapshot).where(BalanceSnapshot.cutoff <= cutoff).order_by(BalanceSnapshot.cutoff.desc()).limit(1)
    )
    totals: dict[str, list[int]] = {a: list(v) for a, v in (base.data if base else {}).items()}
    stmt = (
        select(JournalLine.account, func.coalesce(func.sum(JournalLine.debit), 0), func.coalesce(func.sum(JournalLine.credit), 0))
        .join(JournalEntry)
        .where(JournalEntry.date < cutoff)
        .group_by(JournalLine.account)
    )  # fmt: skip
    if base:
        stmt = stmt.where(JournalEntry.date >= base.cutoff)
    for a, d, c in (await session.execute(stmt)).all():
        row = totals.setdefault(a, [0, 0])
        row[0] += int(d)
        row[1] += int(c)
    row = await session.get(BalanceSnapshot, period)
    if row:
        row.cutoff, row.data = cutoff, totals
    else:
        session.add(BalanceSnapshot(period=period, cutoff=cutoff, data=totals))
    await session.flush()


async def snapshot_before(session: AsyncSession, end: datetime) -> BalanceSnapshot | None:
    return await session.scalar(
        select(BalanceSnapshot).where(BalanceSnapshot.cutoff <= end).order_by(BalanceSnapshot.cutoff.desc()).limit(1)
    )


def split_vat(amount: int, rate: int | float) -> int:
    """Narx ichidagi QQS: amount * r / (100 + r)."""
    if not rate or not amount:
        return 0
    # Butun sonlarda, yarmi yuqoriga (float va Python round() ning 0.5 → juft xatosisiz)
    r = round(rate * 100)
    return (2 * amount * r + 10_000 + r) // (2 * (10_000 + r))
