"""Rejalashtiruvchi: qaysi vaqtda qaysi hisobot ketishi, o'tkazib yuborilgan va yetib bormagan hisobotlar."""

from datetime import date, datetime

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError

from aptekabot import handlers, main
from aptekabot.api import ApiError

DAY = {"count": 1, "net": 10, "grossProfit": 3}


class FakeApi:
    def __init__(self):
        self.reports, self.files, self.low, self.fail = [], [], [], set()

    async def summary(self, day=None):
        return {"date": day or "2026-11-23", "day": DAY,
                "settings": {"dailyReportTime": "21:00", "morningReportTime": "09:00", "weeklyReportDay": 0}}  # fmt: skip

    async def recipients(self):
        return [2]

    async def alerts(self):
        return {"expiring": [], "lowStock": self.low, "overdueDebts": []}

    async def integrity(self):
        return {"ok": True, "items": []}

    async def report(self, section, d1, d2):
        if "report" in self.fail:
            raise ApiError("yo'q")
        self.reports.append((section, d1, d2))
        return {"text": "matn"}

    async def report_file(self, section, d1, d2, fmt):
        if fmt in self.fail:
            raise ApiError("yo'q")
        self.files.append((fmt, d1, d2))
        return b"%PDF-" if fmt == "pdf" else b"PK"


class FakeBot:
    def __init__(self):
        self.messages, self.docs, self.error = [], [], None

    async def send_message(self, chat_id, text, reply_markup=None):
        if self.error:
            raise self.error
        self.messages.append((chat_id, text))

    async def send_document(self, chat_id, doc, caption=""):
        self.docs.append((chat_id, doc.filename))


@pytest.fixture
def env(monkeypatch):
    fake, bot = FakeApi(), FakeBot()
    monkeypatch.setattr(handlers, "api", fake)
    monkeypatch.setattr(main.get_settings(), "admin_ids", [1])

    async def no_sleep(_):
        return None

    monkeypatch.setattr(main.asyncio, "sleep", no_sleep)
    return fake, bot


async def test_schedule(env):
    fake, bot = env
    state = {}
    # 2026-12-01 — seshanba, oyning 1-kuni, 09:10: ertalabgi va oylik hisobot
    assert await main.run_jobs(bot, datetime(2026, 12, 1, 9, 10), state) == ["morning", "monthly", "monthly_bux"]
    assert fake.reports == [("all", date(2026, 11, 1), date(2026, 11, 30))]
    # .env dagi ega (1) va paneldagi xodim (2) — ikkalasiga matn, PDF va Excel
    assert {c for c, _ in bot.messages} == {1, 2}
    docs = [n for c, n in bot.docs if c == 1]
    assert docs[:2] == [
        "Umumiy-hisobot-01.11.2026-30.11.2026.pdf",
        "Umumiy-hisobot-01.11.2026-30.11.2026.xlsx",
    ]
    # Keyin o'tgan oyning buxgalteriya to'plami (PDF + Excel)
    assert len(docs) == 4 and all(
        n.endswith(("01.11.2026-30.11.2026.pdf", "01.11.2026-30.11.2026.xlsx")) for n in docs[2:]
    )
    assert await main.run_jobs(bot, datetime(2026, 12, 1, 9, 30), state) == []  # takror yuborilmaydi
    assert await main.run_jobs(bot, datetime(2026, 12, 1, 21, 0), state) == ["daily"]
    assert bot.docs[-1][1] == "Umumiy-hisobot-01.12.2026.xlsx"
    assert await main.run_jobs(bot, datetime(2026, 12, 1, 23, 59), state) == []
    # Dushanba ertalab — haftalik (o'tgan 7 kun)
    assert await main.run_jobs(bot, datetime(2026, 11, 23, 9, 5), {}) == ["morning", "weekly"]
    assert fake.reports[-1] == ("all", date(2026, 11, 16), date(2026, 11, 22))


async def test_missed_daily_is_delivered(env):
    fake, bot = env
    # Kechqurun kompyuter o'chiq edi — ertalab 8:00 da kechagi hisobot baribir keladi
    state = {"daily": "2026-11-23"}
    assert await main.run_jobs(bot, datetime(2026, 11, 25, 8, 0), state) == ["daily"]
    assert fake.reports == [("all", date(2026, 11, 24), date(2026, 11, 24))] and state["daily"] == "2026-11-24"
    assert "kechikib" in bot.messages[0][1]
    assert await main.run_jobs(bot, datetime(2026, 11, 25, 8, 1), state) == []


def test_daily_days():
    at = datetime(2026, 11, 25, 8, 0)
    assert main.daily_days(at, "21:00", None) == []  # birinchi marta
    assert main.daily_days(at, "07:00", None) == [date(2026, 11, 25)]
    assert main.daily_days(at, "21:00", "2026-11-24") == []
    assert main.daily_days(at, "21:00", "2026-11-01") == [date(2026, 11, d) for d in (22, 23, 24)]
    assert main.daily_days(at, "07:00", "2026-11-24") == [date(2026, 11, 25)]
    assert main.daily_days(at, "21:00", "buzuq") == []
    assert main.daily_days(at, "21:00", "2030-01-01") == []


async def test_failures(env):
    fake, bot = env
    at = datetime(2026, 11, 24, 21, 0)
    # Internet yo'q — yuborilgan deb belgilanmaydi, keyingi daqiqada qayta uriniladi
    state = {"daily": "2026-11-23", "morning": "2026-11-24"}
    bot.error = TelegramNetworkError(method=None, message="net")
    assert await main.run_jobs(bot, at, state) == [] and state["daily"] == "2026-11-23"
    # Server javob bermadi
    bot.error = None
    fake.fail = {"report"}
    assert await main.run_jobs(bot, at, state) == [] and state["daily"] == "2026-11-23"
    # PDF chiqmadi — matn va Excel baribir ketadi
    fake.fail = {"pdf"}
    fake.low = [{"product": "A<b>", "have": 1, "baseUnit": "dona", "min": 5}]
    saved = []
    assert await main.run_jobs(bot, at, state, lambda s: saved.append(dict(s))) == ["daily"]
    assert all(n.endswith(".xlsx") for _, n in bot.docs) and saved[-1]["daily"] == "2026-11-24"
    assert "A&lt;b&gt;" in bot.messages[-1][1]
    # Bot bloklangan — cheksiz qayta urinish bo'lmaydi
    bot.error = TelegramForbiddenError(method=None, message="blocked")
    state["daily"] = "2026-11-23"
    assert await main.run_jobs(bot, at, state) == ["daily"]


def test_state_file(tmp_path, monkeypatch):
    f = tmp_path / "state.json"
    monkeypatch.setattr(main.get_settings(), "state_file", str(f))
    assert main._state() == {}
    main._save({"daily": "2026-11-24"})
    assert main._state() == {"daily": "2026-11-24"}
    f.write_text("[1", "utf-8")
    assert main._state() == {}


async def test_daily_survives_missing_stock_alert(env, monkeypatch):
    fake, bot = env

    async def broken():
        raise ApiError("offline")

    monkeypatch.setattr(fake, "alerts", broken)
    assert await main.run_jobs(bot, datetime(2026, 11, 24, 21, 0), {}) == ["daily"]
    assert bot.messages and bot.docs


def test_due_window():
    assert main.due(datetime(2026, 11, 22, 21, 5), "21:00", None)
    assert not main.due(datetime(2026, 11, 22, 21, 5), "21:00", "2026-11-22")
    assert not main.due(datetime(2026, 11, 23, 9, 0), "21:00", None)  # hali erta
    assert not main.due(datetime(2026, 11, 22, 23, 59), "09:00", None)  # kechikish oralig'i o'tgan
    assert main.due(datetime(2026, 11, 22, 11, 30), "09:00", "2026-11-21")
