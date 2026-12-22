"""Inline tugmalar. callback_data qisqa (Telegram: 64 bayt) va holatsiz — bot qayta ishga tushsa ham eski tugmalar ishlaydi.

menu                      bosh menyu
s:<bo'lim>                davr tanlash
g:<bo'lim>:<o|q|y>        oylar / choraklar / yillar ro'yxati
r:<bo'lim>:<davr>         hisobot (matn)
f:<pdf|xlsx>:<bo'lim>:<davr>   o'sha hisobot fayl ko'rinishida
b:<davr>                  shu davr uchun boshqa bo'lim
c:<bo'lim>:<yyyymm>:<boshlanish|0>   kalendar
d:<bo'lim>:<boshlanish|0>:<yyyymmdd> kalendarda kun tanlandi
pk                        buxgalteriya to'plami: davr tanlash
p:<davr>                  buxgalteriya to'plami: PDF + Excel birdaniga
now                       hozirgi holat (bugungi savdo, pul, ochiq smena)
al / al:<exp|low|debt>    ogohlantirishlar va ularning to'liq ro'yxati
q                         tovar qidirish (nom yozib yuboriladi)
tk                        hisob tekshiruvi (kassa, bank, ombor ↔ buxgalteriya)
"""

import calendar
from datetime import date

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from aptekabot import periods

SECTIONS = {
    "all": "📋 Umumiy hisobot",
    "kassa": "💰 Kassa va savdo",
    "bux": "📒 Buxgalteriya",
    "soliq": "🧾 Soliqlar",
    "ombor": "📦 Ombor qoldiqlari",
    "tovar": "🔥 Tovarlar savdosi",
    "kirim": "🚚 Kirim (xaridlar)",
    "xarajat": "💸 Xarajatlar",
    "qarz": "💳 Qarzlar",
    "smena": "🔒 Smenalar",
    "chek": "🛒 Cheklar",
    "mijoz": "👥 Mijozlar",
    "inv": "🔎 Inventarizatsiya",
    "spis": "🗑 Hisobdan chiqarish",
}
GROUPS = {
    "o": ("📆 Oylik", periods.month_options),
    "q": ("📆 Choraklik", periods.quarter_options),
    "y": ("📆 Yillik", periods.year_options),
}
WEEKDAYS = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]


def _b(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _pairs(buttons: list[InlineKeyboardButton]) -> list[list[InlineKeyboardButton]]:
    return [buttons[i : i + 2] for i in range(0, len(buttons), 2)]


def _sections(make) -> list[list[InlineKeyboardButton]]:
    items = list(SECTIONS.items())
    key, title = items[0]
    return [[_b(title, make(key))], *_pairs([_b(t, make(k)) for k, t in items[1:]])]


QUICK = [
    [("📈 Ubox tahlili", "u:trend:30:1"), ("📦 Aqlli ombor", "u:need:30:1")],
    [("💵 Moliya rejasi", "u:cash:30:1"), ("🛍 Xaridlar", "u:orders:30:1")],
    [("⚡ Hozirgi holat", "now"), ("🔔 Ogohlantirishlar", "al")],
    [("🔍 Tovar qidirish", "q"), ("✅ Hisob tekshiruvi", "tk")],
]

BRIEFS = {
    "trend": "Tahlil",
    "need": "Aqlli ombor",
    "risk": "Muddat xavfi",
    "demand": "Talab",
    "cash": "Moliya rejasi",
    "orders": "Xaridlar",
}
PERIODS = (7, 30, 90)


def brief(view: str, days: int, page: int, pages: int) -> InlineKeyboardMarkup:
    rows = []
    if pages > 1:
        rows.append(
            [
                _b("‹ Oldingi", f"u:{view}:{days}:{page - 1}" if page > 1 else "x"),
                _b(f"{page} / {pages}", "x"),
                _b("Keyingi ›", f"u:{view}:{days}:{page + 1}" if page < pages else "x"),
            ]
        )
    if view != "orders":
        rows.append([_b(("✓ " if days == n else "") + f"{n} kun", f"u:{view}:{n}:1") for n in PERIODS])
    rows += _pairs([_b(label, f"u:{key}:{days}:1") for key, label in BRIEFS.items() if key != view])
    rows.append([_b("🔄 Yangilash", f"u:{view}:{days}:{page}"), _b("⬅️ Bosh menyu", "menu")])
    return _kb(rows)


def menu() -> InlineKeyboardMarkup:
    quick = [[_b(t, d) for t, d in row] for row in QUICK]
    return _kb([*quick, *_sections(lambda k: f"s:{k}"), [_b("📥 Buxgalteriya to'plami (PDF + Excel)", "pk")]])


def now_kb() -> InlineKeyboardMarkup:
    return _kb(
        [
            [_b("🔄 Yangilash", "now"), _b("📋 Bugungi hisobot", "r:all:bugun")],
            [_b("🔔 Ogohlantirishlar", "al"), _b("⬅️ Bosh menyu", "menu")],
        ]
    )


def alerts_kb(current: str = "") -> InlineKeyboardMarkup:
    items = [("⏳ Muddati yaqin", "al:exp"), ("📉 Kam qolgan", "al:low"), ("💳 Nasiya", "al:debt")]
    rows = [[_b(("• " if d == current else "") + t, d) for t, d in items]]
    rows.append([_b("🔄 Yangilash", f"al:{current}" if current else "al"), _b("⬅️ Bosh menyu", "menu")])
    return _kb(rows)


def search_kb() -> InlineKeyboardMarkup:
    return _kb([[_b("📦 Ombor qoldiqlari", "s:ombor"), _b("⬅️ Bosh menyu", "menu")]])


def back_kb() -> InlineKeyboardMarkup:
    return _kb([[_b("🔄 Yangilash", "tk"), _b("⬅️ Bosh menyu", "menu")]])


def pack_menu(t: date) -> InlineKeyboardMarkup:
    """Tayyor buxgalteriya hisobotlari: balans, 2-shakl, aylanma-saldo, hisob guruhlari — bir bosishda ikkala fayl."""
    months = [(name, key) for name, key in periods.month_options(t) if key.startswith("o")][:4]
    quarters = periods.quarter_options(t)[:2]
    years = periods.year_options(t)[:1]
    rows = _pairs([_b(name, f"p:{key}") for name, key in months])
    rows += [[_b(name, f"p:{key}") for name, key in quarters + years]]
    rows.append([_b("⬅️ Bosh menyu", "menu")])
    return _kb(rows)


def period_menu(section: str) -> InlineKeyboardMarkup:
    return _kb(
        [
            [_b("Bugun", f"r:{section}:bugun"), _b("Kecha", f"r:{section}:kecha"), _b("7 kun", f"r:{section}:7")],
            [_b(title.split(" ", 1)[1], f"g:{section}:{k}") for k, (title, _) in GROUPS.items()],
            [_b("🗓 Maxsus davr", f"c:{section}:0:0")],
            [_b("⬅️ Bo'limlar", "menu")],
        ]
    )


def group_menu(section: str, group: str, t: date) -> InlineKeyboardMarkup:
    options = GROUPS[group][1](t)
    return _kb([*_pairs([_b(name, f"r:{section}:{key}") for name, key in options]), [_b("⬅️ Orqaga", f"s:{section}")]])


def report(section: str, d1: date, d2: date) -> InlineKeyboardMarkup:
    key = periods.span_key(d1, d2)
    return _kb(
        [
            [_b("📄 PDF", f"f:pdf:{section}:{key}"), _b("📊 Excel", f"f:xlsx:{section}:{key}")],
            [_b("🔄 Yangilash", f"r:{section}:{key}"), _b("📅 Boshqa davr", f"s:{section}")],
            [_b("🗂 Shu davr: boshqa bo'lim", f"b:{key}"), _b("⬅️ Bosh menyu", "menu")],
        ]
    )


def same_period(d1: date, d2: date) -> InlineKeyboardMarkup:
    key = periods.span_key(d1, d2)
    return _kb([*_sections(lambda k: f"r:{k}:{key}"), [_b("⬅️ Bosh menyu", "menu")]])


def scheduled(d1: date, d2: date) -> InlineKeyboardMarkup:
    """O'zi yuborilgan hisobot ostida: fayllar va shu davrning barcha bo'limlari (xabarning o'zi o'zgarmaydi)."""
    key = periods.span_key(d1, d2)
    rows = [[_b("📄 PDF", f"f:pdf:all:{key}"), _b("📊 Excel", f"f:xlsx:all:{key}")]]
    rows += _pairs([_b(t, f"n:{k}:{key}") for k, t in SECTIONS.items() if k != "all"])
    return _kb(rows)


def calendar_kb(section: str, month: date, start: date | None, t: date) -> InlineKeyboardMarkup:
    s = f"{start:%Y%m%d}" if start else "0"
    rows = [[_b(f"{periods.MONTHS[month.month - 1].capitalize()} {month.year}", "x")]]
    rows.append([_b(w, "x") for w in WEEKDAYS])
    for week in calendar.Calendar().monthdatescalendar(month.year, month.month):
        row = []
        for d in week:
            if d.month != month.month or d > t or d < periods.MIN_DATE:
                row.append(_b(" ", "x"))
            else:
                label = f"·{d.day}·" if d == t else str(d.day)
                row.append(_b(f"✅{d.day}" if d == start else label, f"d:{section}:{s}:{d:%Y%m%d}"))
        rows.append(row)
    prev, nxt = periods.shift_month(month, -1), periods.shift_month(month, 1)
    nav = []
    for label, target in (("« Yil", periods.shift_month(month, -12)), ("‹ Oy", prev), ("Oy ›", nxt),
                          ("Yil »", periods.shift_month(month, 12))):  # fmt: skip
        ok = periods.MIN_DATE <= target <= t
        nav.append(_b(label if ok else " ", f"c:{section}:{target:%Y%m}:{s}" if ok else "x"))
    rows.append(nav)
    if start:
        rows.append([_b("✖️ Boshlanishni qayta tanlash", f"c:{section}:{month:%Y%m}:0")])
    rows.append([_b("⬅️ Orqaga", f"s:{section}")])
    return _kb(rows)
