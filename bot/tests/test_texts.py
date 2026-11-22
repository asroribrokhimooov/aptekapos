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
