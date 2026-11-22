from datetime import datetime

from aptekabot import texts
from aptekabot.main import due

DAY = {
    "count": 12, "revenue": 1_250_000, "returns": 50_000, "returnsCount": 1, "net": 1_200_000, "grossProfit": 310_000,
    "cash": 700_000, "card": 300_000, "transfer": 150_000, "credit": 100_000, "discount": 5_000, "expenses": 40_000,
    "debtPaid": 20_000, "avgCheck": 104_167,
}  # fmt: skip


def test_day_report():
    text = texts.day_report(
        {
            "date": "2026-11-22",
            "day": DAY,
            "month": DAY,
            "top": [{"name": "Ivermek <1%>", "qty": 3, "unit": "flakon", "revenue": 126000}],
            "balances": {"cash": 1, "bank": 2},
        }
    )
    assert "22-noyabr" in text
    assert "1 200 000 so'm" in text
    assert "&lt;1%&gt;" in text  # HTML xavfsiz


def test_lists():
    assert "yo'q" in texts.expiry_text({"expiring": []})
    t = texts.expiry_text({"expiring": [{"product": "A", "qty": 5, "baseUnit": "ml", "daysLeft": -2}]})
    assert "❌" in t and "o'tgan" in t
    assert "Hamma" in texts.low_text({"lowStock": []})
    assert "Fermer" in texts.debts_text(
        {"total": 10, "items": [{"name": "Fermer", "phone": "", "debt": 10, "days": 3}]}
    )
    assert "topilmadi" in texts.stock_text("x", [])


def test_due():
    now = datetime(2026, 11, 22, 21, 5)
    assert due(now, "21:00", None)
    assert not due(now, "21:00", "2026-11-22")
    assert not due(now, "22:00", None)


def test_due_window():
    assert not due(datetime(2026, 11, 23, 9, 0), "21:00", None)  # hali erta
    assert not due(datetime(2026, 11, 22, 23, 59), "09:00", None)  # kechikish oralig'i o'tgan
    assert due(datetime(2026, 11, 22, 11, 30), "09:00", "2026-11-21")


SHIFT = {
    "id": 3, "number": 3, "status": "closed", "cashier": "Kassir", "openedAt": "2026-11-22T09:00:00",
    "closedAt": "2026-11-22T21:00:00", "countedCash": 90_000, "difference": -10_000, "salesNet": 100_000,
    "report": {
        "net": 100_000, "salesCount": 4, "cash": 100_000, "card": 0, "transfer": 0, "credit": 0, "returnsTotal": 0,
        "grossProfit": 30_000, "expectedCash": 100_000,
        "products": [
            {"name": "Ivermek", "unit": "flakon", "netQty": 2, "returnedQty": 1, "net": 84_000},
            {"name": "Shprits", "unit": "dona", "netQty": 0, "returnedQty": 0, "net": 0},
        ],
    },
}  # fmt: skip


def test_shift_detail():
    t = texts.shift_detail(SHIFT)
    assert "Smena #3" in t and "Kamomad" in t and "10 000 so'm" in t
    assert "Ivermek — 2 flakon (qaytdi 1)" in t
    assert "Shprits" not in t
    assert texts.shift_button({**SHIFT, "openedAt": "2026-11-22T09:00:00"}).startswith("🔒 #3 · 22.11")


def test_period_and_analytics_texts():
    prev = {**DAY, "net": 1_000_000, "grossProfit": 300_000}
    t = texts.period_report(
        {"from": "2026-11-16", "to": "2026-11-22", "summary": DAY, "previous": prev, "top": [], "balances": {}}, "Hafta"
    )
    assert "🔺+20%" in t and "16-noyabr" in t
    a = {
        "from": "2026-10-24", "to": "2026-11-22",
        "summary": {"days": 30, "growing": 1, "falling": 1, "notSelling": 0},
        "topQty": [{"product": "A", "unit": "dona", "unitQty": 5, "revenue": 10, "growth": None, "trend": "new"}],
        "topProfit": [], "growing": [{"product": "A", "unit": "dona", "unitQty": 5, "prevUnitQty": 0, "growth": None}],
        "falling": [{"product": "B", "unit": "dona", "unitQty": 1, "prevUnitQty": 4, "growth": -75.0}],
        "reorder": [{"product": "C", "unit": "quti", "stockUnit": 1, "daysLeft": 2, "reorder": 6}],
    }  # fmt: skip
    assert "🆕" in texts.top_text(a)
    d = texts.demand_text(a)
    assert "yangi" in d and "-75%" in d
    assert "6 quti" in texts.reorder_text(a)
    assert "Hamma dori" in texts.reorder_text({"reorder": []})
    assert "✅" in texts.integrity_text({"ok": True})
    assert "farq" in texts.integrity_text({"ok": False, "items": [{"label": "Kassa", "ok": False, "diff": 5}]})
    assert len(texts.cut("x\n" * 5000)) <= texts.LIMIT + 2
