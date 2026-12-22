"""Bot to'liq: haqiqiy Dispatcher + soxta Telegram sessiyasi. Tugma bosiladi — nima yuborilgani tekshiriladi."""

from datetime import date, datetime

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendDocument, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from aptekabot import handlers, keyboards
from aptekabot.api import ApiError

T = date(2026, 11, 24)


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls, self.edit_error = [], None

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if isinstance(method, EditMessageText) and self.edit_error:
            raise TelegramBadRequest(method=method, message=self.edit_error)
        if isinstance(method, SendMessage | SendDocument):
            return Message(message_id=9, date=datetime.now(), chat=Chat(id=1, type="private"))
        return True

    async def close(self):
        pass

    async def stream_content(self, *a, **k):  # pragma: no cover
        yield b""


class FakeApi:
    def __init__(self):
        self.calls, self.error = [], None

    async def whois(self, uid):
        if self.error == "down":
            raise ApiError("yo'q")
        return {"role": "manager", "name": "M"} if uid == 1 else None

    async def report(self, section, d1, d2):
        if self.error:
            raise ApiError(self.error)
        self.calls.append((section, d1, d2))
        return {"text": f"HISOBOT {section}"}

    async def report_file(self, section, d1, d2, fmt):
        if self.error:
            raise ApiError(self.error)
        self.calls.append((section, d1, d2, fmt))
        return b"data"

    async def stock(self, q):
        if self.error:
            raise ApiError(self.error)
        self.calls.append(("stock", q))
        if "ivermek" not in q.lower():
            return []
        return [
            {"name": "Ivermek 1% <50 ml>", "code": "A1", "baseUnit": "dona", "sellable": 3, "expired": 1,
             "nearestExpiry": "2027-01-31", "minStock": 5, "prescription": True,
             "units": [{"name": "dona", "factor": 1, "price": 45000, "isDefault": True}]},
        ]  # fmt: skip

    async def summary(self, day=None):
        self.calls.append(("summary",))
        day = {"net": 1_250_000, "count": 14, "grossProfit": 300_000, "cash": 800_000, "card": 450_000,
               "transfer": 0, "credit": 0, "returns": 0, "returnsCount": 0, "expenses": 20_000}  # fmt: skip
        return {
            "date": "2026-11-24", "day": day, "month": day, "balances": {"cash": 5_000_000, "bank": 1, "transit": 0},
            "top": [{"name": "Ivermek", "qty": 3, "unit": "dona", "revenue": 135_000}],
            "shift": {"number": 7, "cashier": "Kassir", "openedAt": "2026-11-24T08:30:00",
                      "report": {"salesCount": 14, "expectedCash": 900_000}},
        }  # fmt: skip

    async def alerts(self):
        self.calls.append(("alerts",))
        return {
            "expiring": [{"product": "Vaksina", "baseUnit": "dona", "expiry": "2026-11-20", "daysLeft": -4, "qty": 2}],
            "lowStock": [{"product": "Ivermek", "baseUnit": "dona", "have": 3, "min": 5}],
            "overdueDebts": [],
        }

    async def debts(self):
        self.calls.append(("debts",))
        return {"total": 500_000, "items": [{"name": "Karim", "phone": "+998", "debt": 500_000, "days": 40}]}

    async def integrity(self):
        self.calls.append(("integrity",))
        return {"ok": True}

    async def brief(self, view, days, page):
        if self.error:
            raise ApiError(self.error)
        self.calls.append(("brief", view, days, page))
        row = dict(
            name="Test <x>",
            batch="ABC",
            unit="kg",
            qty=3,
            need=5,
            have=1,
            incoming=1,
            available=5,
            count=3,
            amount=-20000,
            value=10,
            expiry="2026-11-26",
            day="2026-11-27",
            id=1,
            late=False,
            draft="K-01",
        )
        day = dict(count=3, net=3000, grossProfit=1500, expenses=500, returns=0)
        return dict(
            items=[row],
            page=page,
            pages=2,
            count=7,
            current=day,
            previous=day,
            missed=2,
            potential=600,
            overdue=0,
            opening=0,
            closing=-20000,
            transit=0,
            budget=3000,
            spent=1200,
            firstShort="2026-11-28",
            late=0,
            requests=3,
            total=4000,
            unassessed=2,
        )


class Chatting:
    def __init__(self, dp, bot, session, api):
        self.dp, self.bot, self.session, self.api, self.n = dp, bot, session, api, 0

    async def _feed(self, **kw):
        self.session.calls.clear()
        self.n += 1
        await self.dp.feed_update(self.bot, Update(update_id=self.n, **kw))
        return self.session.calls

    async def say(self, text, uid=1, chat="private"):
        user = User(id=uid, is_bot=False, first_name="Ali <b>")
        msg = Message(message_id=1, date=datetime.now(), chat=Chat(id=uid, type=chat), from_user=user, text=text)
        return await self._feed(message=msg)

    async def tap(self, data, uid=1, chat="private"):
        user = User(id=uid, is_bot=False, first_name="Ali")
        msg = Message(message_id=5, date=datetime.now(), chat=Chat(id=uid, type=chat), text="menyu")
        return await self._feed(
            callback_query=CallbackQuery(id="1", from_user=user, chat_instance="1", message=msg, data=data)
        )


@pytest.fixture
async def chat(monkeypatch):
    handlers._denied.clear()
    api, session = FakeApi(), FakeSession()
    monkeypatch.setattr(handlers, "api", api)
    monkeypatch.setattr(handlers.get_settings(), "admin_ids", [])
    monkeypatch.setattr(handlers, "today", lambda: T)
    bot = Bot("1:a", session=session, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher(storage=MemoryStorage())
    handlers.router._parent_router = None
    dp.include_router(handlers.router)
    return Chatting(dp, bot, session, api)


def last(calls, kind):
    found = [c for c in calls if isinstance(c, kind)]
    assert found, calls
    return found[-1]


def datas(method):
    return [b.callback_data for row in method.reply_markup.inline_keyboard for b in row]


async def test_start_and_any_text_open_menu(chat):
    calls = await chat.say("/start")
    assert "Ali &lt;b&gt;" in calls[0].text and calls[0].reply_markup.remove_keyboard
    quick = [d for row in keyboards.QUICK for _, d in row]
    assert datas(calls[1]) == [*quick, *(f"s:{k}" for k in keyboards.SECTIONS), "pk"]
    for text in ("salom", "/kassa", "📊 Bugun", "x"):
        assert "s:kassa" in datas(last(await chat.say(text), SendMessage))


async def test_text_searches_products(chat):
    msg = last(await chat.say("ivermek"), SendMessage)
    assert "Ivermek 1% &lt;50 ml&gt;" in msg.text and "45 000 so'm / dona" in msg.text and "Rx" in msg.text
    assert "muddati o'tgan" in msg.text and "menu" in datas(msg)
    assert ("stock", "ivermek") in chat.api.calls


async def test_quick_buttons(chat):
    now_msg = last(await chat.tap("now"), EditMessageText)
    assert "1 250 000 so'm" in now_msg.text and "Smena №7 ochiq" in now_msg.text and "r:all:bugun" in datas(now_msg)
    al = last(await chat.tap("al"), EditMessageText)
    assert "Muddati o'tgan partiyalar: <b>1</b>" in al.text and "al:exp" in datas(al)
    assert "4 kun oldin o'tgan" in last(await chat.tap("al:exp"), EditMessageText).text
    assert "Ivermek" in last(await chat.tap("al:low"), EditMessageText).text
    assert "Karim" in last(await chat.tap("al:debt"), EditMessageText).text
    assert "to'g'ri" in last(await chat.tap("tk"), EditMessageText).text
    assert "Tovar qidirish" in last(await chat.tap("q"), EditMessageText).text
    assert "eskirgan" in last(await chat.tap("al:zzz"), AnswerCallbackQuery).text


async def test_every_button_path(chat):
    """Bosh menyudan boshlab har bir tugma ishlaydi (eskirgan yoki javobsiz tugma yo'q)."""
    seen, queue = set(), ["menu"]
    while queue:
        data = queue.pop()
        if data in seen or (data[0] in "cd" and len([s for s in seen if s[0] == data[0]]) > 60):
            continue
        seen.add(data)
        calls = await chat.tap(data)
        answer = last(calls, AnswerCallbackQuery)
        assert answer.text != "Bu tugma eskirgan", data
        for c in calls:
            if getattr(c, "reply_markup", None):
                queue += datas(c)
    assert {s.split(":")[0] for s in seen} >= {"menu", "s", "g", "r", "f", "b", "c", "d", "x", "now", "al", "q", "tk"}
    assert {c[0] for c in chat.api.calls if c[0] in keyboards.SECTIONS} == set(keyboards.SECTIONS)
    assert {c[0] for c in chat.api.calls} >= {"summary", "alerts", "debts", "integrity"}
    assert {c[1] for c in chat.api.calls if c[0] == "brief"} == set(keyboards.BRIEFS)


async def test_brief_menu(chat):
    await chat.tap("c:soliq:0:0")
    assert "/id" in last(await chat.say("/help"), SendMessage).text
    assert "Ivermek" in last(await chat.say("ivermek"), SendMessage).text
    msg = last(await chat.tap("u:cash:7:1"), EditMessageText)
    assert "&lt;x&gt;" in msg.text and "yetishmasligi" in msg.text
    assert "u:cash:7:2" in datas(msg) and "u:cash:90:1" in datas(msg)
    assert all(len(d.encode()) <= 64 for d in datas(msg))
    await chat.tap("u:cash:7:2")
    assert chat.api.calls[-1] == ("brief", "cash", 7, 2)
    for bad in ("u:cash:-1:1", "u:need:7:0", "u:invalid:7:1", "u:x", "c:all:999912:0", "d:all:0:19000101"):
        assert "eskirgan" in last(await chat.tap(bad), AnswerCallbackQuery).text
    for kwargs in ({"uid": 2}, {"chat": "group"}):
        assert last(await chat.tap("u:cash:7:1", **kwargs), AnswerCallbackQuery).show_alert
    chat.api.error = "xato <500>"
    assert "&lt;500&gt;" in last(await chat.tap("u:cash:7:1"), EditMessageText).text


async def test_report_then_files(chat):
    calls = await chat.tap("r:bux:7")
    edit = last(calls, EditMessageText)
    assert edit.text.startswith("HISOBOT bux") and chat.api.calls[-1] == ("bux", date(2026, 11, 18), T)
    assert datas(edit)[:2] == ["f:pdf:bux:20261118-20261124", "f:xlsx:bux:20261118-20261124"]
    for fmt, data in zip(("pdf", "xlsx"), datas(edit)[:2], strict=True):
        doc = last(await chat.tap(data), SendDocument)
        assert chat.api.calls[-1] == ("bux", date(2026, 11, 18), T, fmt)  # fayl — aynan o'sha davr
        assert doc.document.filename == f"Buxgalteriya-18.11.2026-24.11.2026.{fmt}" and "Buxgalteriya" in doc.caption


async def test_custom_by_calendar(chat):
    edit = last(await chat.tap("c:soliq:0:0"), EditMessageText)
    assert "Boshlanish" in edit.text and "d:soliq:0:20261105" in datas(edit)
    edit = last(await chat.tap("d:soliq:0:20261105"), EditMessageText)
    assert "05.11.2026" in edit.text and "d:soliq:20261105:20261101" in datas(edit)
    await chat.tap("d:soliq:20261105:20261101")  # teskari tartib ham to'g'ri
    assert chat.api.calls[-1] == ("soliq", date(2026, 11, 1), date(2026, 11, 5))


async def test_custom_by_text(chat):
    await chat.tap("c:ombor:0:0")
    assert "⚠️" in last(await chat.say("salom"), SendMessage).text
    out = last(await chat.say("01.10.2026 - 15.10.2026"), SendMessage)
    assert out.text.startswith("HISOBOT ombor")
    assert chat.api.calls[-1] == ("ombor", date(2026, 10, 1), date(2026, 10, 15))
    assert "s:all" in datas(last(await chat.say("01.10.2026"), SendMessage))  # holat tugagan — menyu
    await chat.tap("c:ombor:0:0")
    await chat.tap("menu")
    assert "s:all" in datas(last(await chat.say("01.10.2026"), SendMessage))


async def test_access(chat):
    for data in ("menu", "r:bux:bugun", "f:pdf:all:20261124-20261124", "n:bux:20261124-20261124"):
        calls = await chat.tap(data, uid=2)
        assert [type(c) for c in calls] == [AnswerCallbackQuery] and calls[0].show_alert
    assert "<code>2</code>" in last(await chat.say("/start", uid=2), SendMessage).text
    assert await chat.say("/start", chat="group") == []  # guruhda ishlamaydi
    assert "guruh" not in str(await chat.tap("r:bux:bugun", chat="group")) and chat.api.calls == []
    chat.api.error = "down"
    assert "aloqa" in last(await chat.say("/start"), SendMessage).text
    assert "<code>2</code>" in last(await chat.say("/id", uid=2), SendMessage).text  # ID server bo'lmasa ham


async def test_errors(chat):
    chat.api.error = "Server xatosi <500>"
    edit = last(await chat.tap("r:kassa:bugun"), EditMessageText)
    assert "&lt;500&gt;" in edit.text and "s:" not in edit.text
    assert "&lt;500&gt;" in last(await chat.tap("f:pdf:kassa:20261124-20261124"), SendMessage).text
    chat.api.error = None
    for bad in ("r:zzz:bugun", "r:kassa:zzz", "f:doc:kassa:bugun", "c:kassa:x:y", "d:kassa", "shift:3", "xlsx:days"):
        assert "eskirgan" in last(await chat.tap(bad), AnswerCallbackQuery).text, bad
    # O'zgarmagan xabar — xato emas; tahrirlab bo'lmasa — yangi xabar
    chat.session.edit_error = "message is not modified"
    assert not [c for c in await chat.tap("menu") if isinstance(c, SendMessage)]
    chat.session.edit_error = "message can't be edited"
    assert "s:all" in datas(last(await chat.tap("menu"), SendMessage))


async def test_scheduled_buttons_keep_message(chat):
    calls = await chat.tap("n:kassa:20261123-20261123")
    assert not [c for c in calls if isinstance(c, EditMessageText)]
    assert last(calls, SendMessage).text.startswith("HISOBOT kassa")


async def test_unexpected_error_is_reported(chat, monkeypatch):
    async def boom(*a):
        raise RuntimeError("x")

    monkeypatch.setattr(chat.api, "report", boom)
    assert "Kutilmagan xato" in last(await chat.tap("r:kassa:bugun"), SendMessage).text
    assert not handlers._busy
