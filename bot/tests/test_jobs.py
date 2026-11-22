"""Rejalashtiruvchi: qaysi vaqtda qaysi hisobot ketishi."""

from datetime import datetime

from aptekabot import handlers, main

DAY = {
    "count": 1, "revenue": 10, "returns": 0, "returnsCount": 0, "net": 10, "grossProfit": 3, "cash": 10, "card": 0,
    "transfer": 0, "credit": 0, "discount": 0, "expenses": 0, "debtPaid": 0, "avgCheck": 10,
}  # fmt: skip
PERIOD = {"from": "2026-11-16", "to": "2026-11-22", "summary": DAY, "previous": DAY, "top": [], "balances": {}}


class FakeApi:
    def __init__(self):
        self.calls = []

    async def summary(self, day=None):
        return {"date": day or "2026-11-23", "day": DAY, "month": DAY, "top": [], "balances": {}, "shift": None,
                "settings": {"dailyReportTime": "21:00", "morningReportTime": "09:00", "weeklyReportDay": 0}}  # fmt: skip

    async def alerts(self):
        return {"expiring": [], "lowStock": [], "overdueDebts": []}

    async def integrity(self):
        return {"ok": True, "items": []}

    async def period(self, d1, d2):
        self.calls.append(("period", d1, d2))
        return PERIOD

    async def analytics(self, days):
        return {
            "summary": {"days": days, "growing": 0, "falling": 0, "notSelling": 0},
            "growing": [],
            "falling": [],
            "reorder": [],
        }

    async def xlsx(self, kind, d1=None, d2=None):
        self.calls.append(("xlsx", kind, d1, d2))
        return b"PK"


class FakeBot:
    def __init__(self):
        self.messages, self.docs = [], []

    async def send_message(self, chat_id, text):
        self.messages.append(text)

    async def send_document(self, chat_id, doc, caption=""):
        self.docs.append(doc.filename)


async def test_jobs(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(handlers, "api", fake)
    monkeypatch.setattr(main.get_settings(), "admin_ids", [1])
    bot = FakeBot()
    state = {}
    # 2026-12-01 — seshanba, oyning 1-kuni, 09:10: ertalabgi va oylik hisobot
    sent = await main.run_jobs(bot, datetime(2026, 12, 1, 9, 10), state)
    assert sent == ["morning", "monthly"]
    assert ("period", "2026-11-01", "2026-11-30") in fake.calls
    assert bot.docs == ["oy-2026-11.xlsx"]
    # Takror yuborilmaydi
    assert await main.run_jobs(bot, datetime(2026, 12, 1, 9, 30), state) == []
    # Kechqurun — kunlik hisobot Excel bilan
    assert await main.run_jobs(bot, datetime(2026, 12, 1, 21, 0), state) == ["daily"]
    assert bot.docs[-1] == "savdo-2026-12-01.xlsx"
    # Dushanba ertalab — haftalik (o'tgan 7 kun)
    state = {}
    sent = await main.run_jobs(bot, datetime(2026, 11, 23, 9, 5), state)
    assert sent == ["morning", "weekly"]
    assert ("period", "2026-11-16", "2026-11-22") in fake.calls
