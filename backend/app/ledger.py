"""Buxgalteriya: O'zbekiston BHMS 21 hisobvaraqlar rejasining soddalashtirilgan qismi va avtomatik provodkalar.

Har bir operatsiya `post()` orqali ikki tomonlama yozuv bo'lib tushadi: debet yig'indisi = kredit yig'indisi.
Hisobotlar (aylanma-saldo, balans, moliyaviy natijalar) faqat shu jurnaldan quriladi.
"""

from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import now
from app.models import JournalEntry, JournalLine

# kod: (nomi, turi) — turi: A aktiv, L majburiyat, E kapital, R daromad, X xarajat
ACCOUNTS: dict[str, tuple[str, str]] = {
    "2900": ("Tovarlar", "A"),
    "4010": ("Xaridorlardan olinadigan schyotlar (nasiya)", "A"),
    "4410": ("Byudjetga bo'nak to'lovlari (kirim QQS)", "A"),
    "5010": ("Kassa (milliy valyutada)", "A"),
    "5110": ("Hisob-kitob schyoti (karta, o'tkazma)", "A"),
    "6010": ("Yetkazib beruvchilarga to'lanadigan schyotlar", "L"),
    "6410": ("Byudjetga to'lovlar bo'yicha qarz (soliqlar)", "L"),
    "6520": ("Ijtimoiy soliq bo'yicha qarz", "L"),
    "6710": ("Mehnatga haq to'lash bo'yicha xodimlarga qarz", "L"),
    "8710": ("Taqsimlanmagan foyda / ta'sischi mablag'i", "E"),
    "9020": ("Tovarlarni sotishdan daromad", "R"),
    "9040": ("Sotilgan tovarlarning qaytarilishi", "R"),
    "9120": ("Sotilgan tovarlar tannarxi", "X"),
    "9390": ("Boshqa operatsion daromadlar", "R"),
    "9410": ("Sotish xarajatlari", "X"),
    "9420": ("Ma'muriy xarajatlar", "X"),
    "9430": ("Boshqa operatsion xarajatlar", "X"),
    "9810": ("Soliq xarajatlari (aylanma / foyda solig'i)", "X"),
}

CASH = "5010"
BANK = "5110"


def money_account(method: str) -> str:
    return CASH if method == "cash" else BANK


class Unbalanced(ValueError):
    pass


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
    clean = [(a, int(d), int(c)) for a, d, c in lines if int(d) or int(c)]
    if not clean:
        return None
    for a, _, _ in clean:
        if a not in ACCOUNTS:
            raise ValueError(f"Noma'lum hisob: {a}")
    # Bir qatordagi debet/kredit sof qiymatga keltiriladi (manfiy summa qarama-qarshi tomonga o'tadi)
    norm: list[tuple[str, int, int]] = []
    for a, d, c in clean:
        net = d - c
        if net > 0:
            norm.append((a, net, 0))
        elif net < 0:
            norm.append((a, 0, -net))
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
    return entry


async def remove(session: AsyncSession, entry_id: int | None) -> None:
    if entry_id:
        await session.execute(delete(JournalEntry).where(JournalEntry.id == entry_id))


def split_vat(amount: int, rate: int | float) -> int:
    """Narx ichidagi QQS: amount * r / (100 + r)."""
    if not rate or not amount:
        return 0
    # Butun sonlarda, yarmi yuqoriga (float va Python round() ning 0.5 → juft xatosisiz)
    r = round(rate * 100)
    return (2 * amount * r + 10_000 + r) // (2 * (10_000 + r))
