"""Bot va rejalashtiruvchi: har kuni belgilangan vaqtda kunlik hisobot, dushanba kunlari muddat ro'yxati."""

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from aptekabot import texts
from aptekabot.api import ApiError
from aptekabot.config import get_settings
from aptekabot.handlers import get_api, router

log = logging.getLogger("aptekabot")


def _state() -> dict:
    p = Path(get_settings().state_file)
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    Path(get_settings().state_file).write_text(json.dumps(state), "utf-8")


async def broadcast(bot: Bot, text: str) -> None:
    for chat_id in get_settings().admin_ids:
        try:
            await bot.send_message(chat_id, text)
        except Exception as e:  # noqa: BLE001
            log.warning("Xabar yuborilmadi %s: %s", chat_id, e)


def due(now: datetime, hhmm: str, last: str | None) -> bool:
    """Bugun belgilangan vaqt o'tdimi va hali yuborilmadimi."""
    try:
        h, m = (int(x) for x in hhmm.split(":"))
    except ValueError:
        h, m = 21, 0
    return (now.hour, now.minute) >= (h, m) and last != now.date().isoformat()


async def scheduler(bot: Bot) -> None:
    tz = ZoneInfo(get_settings().timezone)
    while True:
        try:
            now = datetime.now(tz)
            state = _state()
            data = await get_api().summary()
            cfg = data.get("settings") or {}
            if cfg.get("dailyReport", True) and due(now, cfg.get("dailyReportTime", "21:00"), state.get("daily")):
                text = texts.day_report(data)
                alerts = await get_api().alerts()
                if cfg.get("onLowStock", True) and alerts.get("lowStock"):
                    text += "\n\n" + texts.low_text(alerts)
                await broadcast(bot, text)
                state["daily"] = now.date().isoformat()
                _save(state)
            if now.weekday() == 0 and due(now, "09:00", state.get("weekly")):
                alerts = await get_api().alerts()
                if alerts.get("expiring"):
                    await broadcast(bot, texts.expiry_text(alerts))
                state["weekly"] = now.date().isoformat()
                _save(state)
        except ApiError as e:
            log.warning("Rejalashtiruvchi: %s", e)
        except Exception:  # noqa: BLE001
            log.exception("Rejalashtiruvchida xato")
        await asyncio.sleep(60)


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    if not s.bot_token:
        raise SystemExit("BOT_TOKEN berilmagan (.env)")
    bot = Bot(s.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    await bot.set_my_commands(
        [
            BotCommand(command="bugun", description="Bugungi savdo"),
            BotCommand(command="oy", description="Shu oy"),
            BotCommand(command="smena", description="Joriy smena"),
            BotCommand(command="qoldiq", description="Dori qoldig'i: /qoldiq nomi"),
            BotCommand(command="muddat", description="Muddati yaqinlashganlar"),
            BotCommand(command="kam", description="Tugayotgan dorilar"),
            BotCommand(command="qarzlar", description="Nasiya qarzlar"),
        ]
    )
    task = asyncio.create_task(scheduler(bot))
    try:
        await dp.start_polling(bot)
    finally:
        task.cancel()
        await get_api().close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
