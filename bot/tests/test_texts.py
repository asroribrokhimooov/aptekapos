from datetime import date, datetime

import pytest

from aptekabot import keyboards as kb
from aptekabot import periods, texts

T = date(2026, 11, 24)


def test_resolve_periods():
    r = periods.resolve
    assert r("bugun", T) == (T, T)
    assert r("kecha", T) == (date(2026, 11, 23), date(2026, 11, 23))
    assert r("7", T) == (date(2026, 11, 18), T)
    assert r("30", T) == (date(2026, 10, 26), T)
    assert r("3oy", T) == (date(2026, 8, 25), T)
    assert r("12oy", T) == (date(2025, 11, 25), T)
    assert r("o202611", T) == (date(2026, 11, 1), T)
    assert r("o202602", T) == (date(2026, 2, 1), date(2026, 2, 28))
    assert r("q20264", T) == (date(2026, 10, 1), T)
    assert r("q20261", T) == (date(2026, 1, 1), date(2026, 3, 31))
    assert r("y2026", T) == (date(2026, 1, 1), T)
    assert r("y2025", T) == (date(2025, 1, 1), date(2025, 12, 31))
    assert r("20261101-20261115", T) == (date(2026, 11, 1), date(2026, 11, 15))
    for invalid in ["q20271", "o199912", "y2027", "20000101-20261124", "20261101-20261130"]:
        assert r(invalid, T) is None
    for bad in ("", "x", "o202613", "q20265", "20261115-20261101", "20261301-20261301", "y0000"):
        assert r(bad, T) is None, bad
    assert periods.last_months(date(2026, 5, 31), 3) == (date(2026, 3, 1), date(2026, 5, 31))


def test_options_resolve():
    for t in (T, date(2026, 1, 1), date(2028, 2, 29), date(2026, 12, 31)):
        for options in (periods.month_options, periods.quarter_options, periods.year_options):
            for name, key in options(t):
                d1, d2 = periods.resolve(key, t)
                assert d1 <= d2 <= t, name


@pytest.mark.parametrize(
    ("text", "d1", "d2"),
    [
        ("01.11.2026 - 15.11.2026", (2026, 11, 1), (2026, 11, 15)),
        ("01.11.2026-15.11.2026", (2026, 11, 1), (2026, 11, 15)),
        ("2026-11-01 2026-11-15", (2026, 11, 1), (2026, 11, 15)),
        ("1.11 — 15.11", (2026, 11, 1), (2026, 11, 15)),
        ("1.11-15.11", (2026, 11, 1), (2026, 11, 15)),
        ("1/11/26 dan 15/11/26 gacha", (2026, 11, 1), (2026, 11, 15)),
        ("05.11.2026", (2026, 11, 5), (2026, 11, 5)),
        ("5.12", (2025, 12, 5), (2025, 12, 5)),
        ("15.11.2026 - 01.11.2026", (2026, 11, 1), (2026, 11, 15)),
        ("20.12.2025 - 10.01", (2025, 12, 20), (2026, 1, 10)),
        ("25.12 - 10.01", (2025, 12, 25), (2026, 1, 10)),
        ("1.11 - 15.11.2025", (2025, 11, 1), (2025, 11, 15)),
        ("20.11 - 30.11", (2026, 11, 20), (2026, 11, 24)),  # kelajak qismi bugungacha kesiladi
        ("01.01.2026 - 31.12.2026", (2026, 1, 1), (2026, 11, 24)),
    ],
)
def test_parse_range(text, d1, d2):
    assert periods.parse_range(text, T) == (date(*d1), date(*d2))


@pytest.mark.parametrize(
    "text",
    ["", "salom", "31.02.2026", "99.99", "01.11.20265", "01.12.2026 - 05.12.2026", "1.1 2.1 3.1", "01.01.1999",
     "01.01.2005 - 01.11.2026", "01.11.2026 5 kun", "0.0.0"],
)  # fmt: skip
def test_parse_range_errors(text):
    with pytest.raises(ValueError):
        periods.parse_range(text, T)


def _buttons(markup):
    return [b for row in markup.inline_keyboard for b in row]


def test_callback_data_fits_telegram():
    for s in kb.SECTIONS:
        marks = [kb.menu(), kb.period_menu(s), kb.report(s, T, T), kb.same_period(T, T), kb.scheduled(T, T)]
        marks += [kb.group_menu(s, g, T) for g in kb.GROUPS]
        marks += [kb.calendar_kb(s, T.replace(day=1), x, T) for x in (None, T)]
        marks.append(kb.calendar_kb(s, date(2000, 1, 1), None, T))
        for m in marks:
            assert all(len(row) <= 8 for row in m.inline_keyboard)
            for b in _buttons(m):
                assert b.text and 1 <= len(b.callback_data.encode()) <= 64


def test_calendar_has_no_future_days():
    days = [
        b.callback_data
        for b in _buttons(kb.calendar_kb("all", date(2026, 11, 1), None, T))
        if b.callback_data[0] == "d"
    ]
    assert days[0].endswith("20261101") and days[-1].endswith("20261124") and len(days) == 24


def test_texts():
    assert "&lt;A&gt;" in texts.welcome("<A>") and "so'm" in texts.money(1)
    assert "01.11.2026" in texts.choose_dates("X", date(2026, 11, 1))
    assert texts.stamped("a", datetime(2026, 11, 24, 9, 5)).endswith("24.11.2026 09:05 holatiga</i>")
    assert texts.stamped("a" * 4090, datetime(2026, 11, 24)) == "a" * 4090
    assert "✅" in texts.integrity_text({"ok": True})
    assert "farq 5 so'm" in texts.integrity_text({"ok": False, "items": [{"label": "Kassa", "ok": False, "diff": 5}]})
    assert len(texts.cut("x\n" * 5000)) <= texts.LIMIT + 2
    day = {"date": "2026-11-23", "day": {"net": 5, "count": 1, "grossProfit": 2}}
    assert "Hammasi joyida" in texts.morning_text(day, {}, {"ok": True})
    assert "ERA'da urilmagan cheklar: 3" in texts.morning_text(
        day, {"fiscalPending": 2, "fiscalReturnsPending": 1}, None
    )
    assert "Hamma" in texts.low_text({"lowStock": []})
