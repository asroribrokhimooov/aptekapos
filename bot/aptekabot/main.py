"""Bot va rejalashtiruvchi: hisobotlarni panelda belgilangan vaqtda o'zi yuboradi.

* ertalab — kechagi natija, muddati yaqin / kam qolgan dorilar, eski qarzlar, hisob tekshiruvi;
* kechqurun — kunlik hisobot (+ Excel fayl);
* haftada bir marta — oxirgi 7 kun; oy boshida — o'tgan oy.
Smena ochilishi / yopilishi haqidagi xabarlarni backend darhol yuboradi.
"""

import asyncio
import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, BufferedInputFile

from aptekabot import texts
from aptekabot.api import ApiError
from aptekabot.config import get_settings
from aptekabot.handlers import get_api, router

log = logging.getLogger("aptekabot")

WINDOW_HOURS = 3  # bot o'chiq bo'lib qolsa, kechikkan hisobot faqat shu oraliqda yuboriladi


def _state() -> dict:
    p = Path(get_settings().state_file)
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    Path(get_settings().state_file).write_text(json.dumps(state), "utf-8")


async def broadcast(bot: Bot, text: str, document: BufferedInputFile | None = None, caption: str = "") -> None:
    for chat_id in get_settings().admin_ids:
        try:
            await bot.send_message(chat_id, text)
            if document is not None:
                await bot.send_document(chat_id, document, caption=caption)
        except Exception as e:  # noqa: BLE001
            log.warning("Xabar yuborilmadi %s: %s", chat_id, e)


def _hm(hhmm: str, default: tuple[int, int]) -> tuple[int, int]:
    try:
        h, m = (int(x) for x in str(hhmm).split(":"))
        if 0 <= h < 24 and 0 <= m < 60:
            return h, m
    except ValueError:
        pass
    return default


def due(now: datetime, hhmm: str, last: str | None, window_hours: int = WINDOW_HOURS) -> bool:
    """Bugun belgilangan vaqt kelganmi, hali yuborilmaganmi va kechikish ruxsat etilgan oraliqdami."""
    h, m = _hm(hhmm, (21, 0))
    start = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return start <= now < start + timedelta(hours=window_hours) and last != now.date().isoformat()


def previous_month(d: date) -> tuple[date, date]:
    last = d.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last


async def run_jobs(bot: Bot, now: datetime, state: dict) -> list[str]:
    """Vaqti kelgan hisobotlarni yuboradi; yuborilganlar nomini qaytaradi (sinov uchun)."""
    api = get_api()
    summary = await api.summary()
    cfg = summary.get("settings") or {}
    sent: list[str] = []
    today = now.date()

    if cfg.get("morningReport", True) and due(now, cfg.get("morningReportTime", "09:00"), state.get("morning")):
        yesterday = await api.summary((today - timedelta(days=1)).isoformat())
        check = await api.integrity()
        await broadcast(bot, texts.morning_text(yesterday, await api.alerts(), check))
        state["morning"] = today.isoformat()
        sent.append("morning")

    if cfg.get("dailyReport", True) and due(now, cfg.get("dailyReportTime", "21:00"), state.get("daily")):
        text = texts.day_report(summary)
        alerts = await api.alerts()
        if cfg.get("onLowStock", True) and alerts.get("lowStock"):
            text += "\n\n" + texts.low_text(alerts)
        doc = None
        if cfg.get("attachExcel", True) and summary["day"]["count"]:
            try:
                d = today.isoformat()
                doc = BufferedInputFile(await api.xlsx("products", d, d), filename=f"savdo-{d}.xlsx")
            except ApiError as e:
                log.warning("Excel tayyorlanmadi: %s", e)
        await broadcast(bot, texts.cut(text), doc, "📎 Bugun sotilgan tovarlar")
        state["daily"] = today.isoformat()
        sent.append("daily")

    if (
        cfg.get("weeklyReport", True)
        and now.weekday() == int(cfg.get("weeklyReportDay", 0) or 0)
        and due(now, cfg.get("weeklyReportTime", "09:00"), state.get("weekly"))
    ):
        d2 = today - timedelta(days=1)
        d1 = d2 - timedelta(days=6)
        data = await api.period(d1.isoformat(), d2.isoformat())
        await broadcast(bot, texts.period_report(data, "📆 Haftalik hisobot"))
        a = await api.analytics(7)
        if a.get("growing") or a.get("falling"):
            await broadcast(bot, texts.demand_text(a))
        if a.get("reorder"):
            await broadcast(bot, texts.reorder_text(a))
        state["weekly"] = today.isoformat()
        sent.append("weekly")

    if (
        cfg.get("monthlyReport", True)
        and today.day == 1
        and due(now, cfg.get("monthlyReportTime", "09:00"), state.get("monthly"))
    ):
        d1, d2 = previous_month(today)
        data = await api.period(d1.isoformat(), d2.isoformat())
        title = f"📅 {texts.MONTHS[d1.month - 1].capitalize()} oyi yakuni"
        doc = None
        try:
            doc = BufferedInputFile(
                await api.xlsx("days", d1.isoformat(), d2.isoformat()), filename=f"oy-{d1:%Y-%m}.xlsx"
            )
        except ApiError as e:
            log.warning("Excel tayyorlanmadi: %s", e)
        await broadcast(bot, texts.period_report(data, title), doc, "📎 Oy kunlar bo'yicha")
        state["monthly"] = today.isoformat()
        sent.append("monthly")

    return sent


async def scheduler(bot: Bot) -> None:
    tz = ZoneInfo(get_settings().timezone)
    while True:
        try:
            state = _state()
            if await run_jobs(bot, datetime.now(tz), state):
                _save(state)
        except ApiError as e:
            log.warning("Rejalashtiruvchi: %s", e)
        except Exception:  # noqa: BLE001
            log.exception("Rejalashtiruvchida xato")
        await asyncio.sleep(60)


COMMANDS = [
    ("bugun", "Bugungi savdo"),
    ("kecha", "Kechagi savdo"),
    ("hafta", "Oxirgi 7 kun"),
    ("oy", "Shu oy"),
    ("smena", "Ochiq smena va sotilgan tovarlar"),
    ("smenalar", "Oxirgi smenalar hisoboti"),
    ("kassa", "Kassa, bank va hisob tekshiruvi"),
    ("top", "Eng ko'p sotilganlar"),
    ("talab", "Talabi o'sayotgan / tushayotgan"),
    ("buyurtma", "Tez orada tugaydiganlar"),
    ("muddat", "Muddati yaqinlashganlar"),
    ("kam", "Kam qolgan dorilar"),
    ("qarzlar", "Nasiya qarzlar"),
    ("excel", "Hisobot Excel faylda"),
    ("qoldiq", "Dori qoldig'i: /qoldiq nomi"),
    ("yordam", "Barcha buyruqlar"),
]


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    if not s.bot_token:
        raise SystemExit("BOT_TOKEN berilmagan: bot/.env fayliga @BotFather bergan tokenni yozing")
    bot = Bot(s.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in COMMANDS])
    task = asyncio.create_task(scheduler(bot))
    try:
        await dp.start_polling(bot)
    finally:
        task.cancel()
        await get_api().close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
