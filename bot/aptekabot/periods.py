"""Hisobot davrlari: tayyor davrlar, oy / chorak / yil ro'yxati va qo'lda yozilgan sanani o'qish."""

import calendar
import re
from datetime import date, timedelta

MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]
ROMAN = ["I", "II", "III", "IV"]

MIN_DATE = date(2000, 1, 1)
MAX_DAYS = 3660  # backend ham shundan uzun davrni qabul qilmaydi

Span = tuple[date, date]


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def shift_month(d: date, n: int) -> date:
    """d oyidan n oy keyingi (manfiy — oldingi) oyning 1-sanasi."""
    k = d.year * 12 + d.month - 1 + n
    return date(k // 12, k % 12 + 1, 1)


def quarter_start(d: date) -> date:
    return date(d.year, (d.month - 1) // 3 * 3 + 1, 1)


def last_months(t: date, n: int) -> Span:
    """Bugungi kun bilan tugaydigan n oy (masalan 24.08 — 23.11 = 3 oy)."""
    start = shift_month(t, -n)
    day = min(t.day, calendar.monthrange(start.year, start.month)[1])
    return start.replace(day=day) + timedelta(days=1), t


def resolve(key: str, t: date) -> Span | None:
    """Tugmadagi davr kaliti → sanalar. Nisbiy davrlar ("bugun") bosilgan paytdagi sanaga qarab olinadi."""
    yesterday = t - timedelta(days=1)
    fixed = {
        "bugun": (t, t),
        "kecha": (yesterday, yesterday),
        "7": (t - timedelta(days=6), t),
        "30": (t - timedelta(days=29), t),
        "3oy": last_months(t, 3),
        "12oy": last_months(t, 12),
    }
    if key in fixed:
        return fixed[key]
    try:
        if m := re.fullmatch(r"(\d{8})-(\d{8})", key):
            d1, d2 = (parse_compact(x) for x in m.groups())
            return (d1, d2) if MIN_DATE <= d1 <= d2 <= t and (d2 - d1).days <= MAX_DAYS else None
        if m := re.fullmatch(r"o(\d{6})", key):  # oy: o202611
            d1 = date(int(m[1][:4]), int(m[1][4:]), 1)
            return check(d1, month_end(d1), t)
        if m := re.fullmatch(r"q(\d{4})([1-4])", key):  # chorak: q20264
            d1 = date(int(m[1]), int(m[2]) * 3 - 2, 1)
            return check(d1, month_end(shift_month(d1, 2)), t)
        if m := re.fullmatch(r"y(\d{4})", key):  # yil: y2026
            d1 = date(int(m[1]), 1, 1)
            return check(d1, date(d1.year, 12, 31), t)
    except ValueError:
        pass
    return None


def parse_compact(s: str) -> date:
    if not re.fullmatch(r"\d{8}", s):
        raise ValueError(s)
    return date(int(s[:4]), int(s[4:6]), int(s[6:]))


def span_key(d1: date, d2: date) -> str:
    return f"{d1:%Y%m%d}-{d2:%Y%m%d}"


def month_options(t: date) -> list[tuple[str, str]]:
    out = [("Oxirgi 30 kun", "30")]
    for i in range(5):
        d = shift_month(t, -i)
        name = f"{MONTHS[d.month - 1].capitalize()} {d.year}"
        out.append((f"{name} (shu oy)" if i == 0 else name, f"o{d:%Y%m}"))
    return out


def quarter_options(t: date) -> list[tuple[str, str]]:
    out = [("Oxirgi 3 oy", "3oy")]
    q = quarter_start(t)
    for i in range(5):
        d = shift_month(q, -3 * i)
        n = (d.month - 1) // 3 + 1
        name = f"{ROMAN[n - 1]} chorak {d.year}"
        out.append((f"{name} (shu chorak)" if i == 0 else name, f"q{d.year}{n}"))
    return out


def year_options(t: date) -> list[tuple[str, str]]:
    out = [("Oxirgi 12 oy", "12oy")]
    for i in range(3):
        y = t.year - i
        out.append((f"{y} (shu yil)" if i == 0 else str(y), f"y{y}"))
    return out


_DATE = re.compile(
    r"(?P<y1>\d{4})(?P<s1>[./-])(?P<m1>\d{1,2})(?P=s1)(?P<d1>\d{1,2})(?!\d)"
    r"|(?P<d2>\d{1,2})(?P<s2>[./-])(?P<m2>\d{1,2})(?:(?P=s2)(?P<y2>\d{4}|\d{2}))?(?!\d)"
)


def _date(m: re.Match) -> tuple[int | None, int, int]:
    if m["y1"]:
        return int(m["y1"]), int(m["m1"]), int(m["d1"])
    y = int(m["y2"]) if m["y2"] else None
    return (y if y is None or y > 99 else 2000 + y), int(m["m2"]), int(m["d2"])


def _make(y: int, m: int, d: int) -> date:
    try:
        return date(y, m, d)
    except ValueError as e:
        raise ValueError(f"Bunday sana yo'q: {d:02d}.{m:02d}.{y}") from e


def parse_range(text: str, t: date) -> Span:
    """«01.11.2026 - 15.11.2026», «1.11 — 15.11», «05.11.2026» yoki «2026-11-01 2026-11-15».

    Yil yozilmasa — eng yaqin o'tgan sana olinadi. Xato bo'lsa ValueError (foydalanuvchiga ko'rsatiladigan sababi bilan).
    """
    found = [_date(m) for m in _DATE.finditer(text)]
    if not 1 <= len(found) <= 2 or re.search(r"\d", _DATE.sub(" ", text)):
        raise ValueError("Sanani tushunmadim")
    (y1, m1, day1), (y2, m2, day2) = found[0], found[-1]
    if len(found) == 1:
        y2 = y1
    if y1 is None and y2 is not None:  # «1.11 - 15.11.2025»
        y1 = y2 if (m1, day1) <= (m2, day2) else y2 - 1
    d1 = _make(t.year if y1 is None else y1, m1, day1)
    if y1 is None and d1 > t:
        d1 = _make(t.year - 1, m1, day1)
    if len(found) == 1:
        return check(d1, d1, t)
    if y2 is None:  # «20.11.2025 - 10.01» → 10.01.2026
        y2 = d1.year if (m1, day1) <= (m2, day2) else d1.year + 1
    return check(d1, _make(y2, m2, day2), t)


def check(d1: date, d2: date, t: date) -> Span:
    if d1 > d2:
        d1, d2 = d2, d1
    if d1 < MIN_DATE:
        raise ValueError("Sana 2000-yildan oldin bo'lishi mumkin emas")
    if d1 > t:
        raise ValueError("Bu davr hali kelmagan")
    d2 = min(d2, t)
    if (d2 - d1).days > MAX_DAYS:
        raise ValueError("Davr juda uzun (10 yildan ko'p)")
    return d1, d2
