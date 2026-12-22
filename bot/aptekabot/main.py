"""Bot va rejalashtiruvchi: hisobotlarni panelda belgilangan vaqtda o'zi yuboradi.

* har kuni kechqurun — kunlik hisobot: matn + PDF + Excel (o'tkazib yuborilgan kunlar kompyuter yonganda yetkaziladi);
* ertalab — kechagi natija, muddati yaqin / kam qolgan dorilar, eski qarzlar, hisob tekshiruvi;
* haftada bir marta — oxirgi 7 kun; oy boshida — o'tgan oy (matn + PDF + Excel).
Smena ochilishi / yopilishi haqidagi xabarlarni backend darhol yuboradi.
"""

import asyncio
import contextlib
import json
import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import BufferedInputFile

from aptekabot import keyboards as kb
from aptekabot import texts
from aptekabot.api import ApiError
from aptekabot.config import get_settings
from aptekabot.handlers import caption, filename, get_api, router

log = logging.getLogger("aptekabot")

WINDOW_HOURS = 3  # ertalabgi/haftalik/oylik: bot o'chiq bo'lib qolsa, kechikkani faqat shu oraliqda yuboriladi
MISSED_DAYS = 3  # kunlik hisobot: ko'pi bilan shuncha o'tkazib yuborilgan kun yetkaziladi


class Undelivered(Exception):
    """Hech kimga yetib bormadi (internet yo'q) — keyinroq qayta uriniladi."""


def _state() -> dict:
    p = Path(get_settings().state_file)
    try:
        data = json.loads(p.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    p = Path(get_settings().state_file)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(state), "utf-8")
    os.replace(tmp, p)


async def recipients() -> list[int]:
    ids = set(get_settings().admin_ids)
    try:
        ids.update(await get_api().recipients())
    except ApiError as e:
        if not ids:
            raise Undelivered from e
        log.warning("Qabul qiluvchilar ro'yxati olinmadi: %s", e)
    return sorted(ids)


async def broadcast(bot: Bot, text: str, files: list[tuple[bytes, str, str]] = (), markup=None) -> None:
    """Hammaga yuboradi. Internet yo'qligi sababli hech kimga yetmasa — Undelivered."""
    delivered, offline = 0, 0
    for chat_id in await recipients():
        try:
            await _retry(lambda c=chat_id: bot.send_message(c, text, reply_markup=markup))
            delivered += 1
        except (TelegramForbiddenError, TelegramBadRequest) as e:  # botni bloklagan yoki /start bosmagan
            log.warning("Xabar yuborilmadi %s: %s", chat_id, e)
            continue
        except TelegramAPIError as e:
            log.warning("Xabar yuborilmadi %s: %s", chat_id, e)
            offline += 1
            continue
        for data, name, note in files:
            try:
                await _retry(
                    lambda c=chat_id, d=data, n=name, t=note: bot.send_document(
                        c, BufferedInputFile(d, filename=n), caption=t
                    )
                )
            except TelegramAPIError as e:
                log.warning("Fayl yuborilmadi %s: %s", chat_id, e)
    if offline and not delivered:
        raise Undelivered


async def _retry(send, attempts: int = 3) -> None:
    for i in range(attempts):
        try:
            await send()
            return
        except TelegramRetryAfter as e:
            if i == attempts - 1:
                raise
            await asyncio.sleep(min(e.retry_after, 30))
        except (TelegramNetworkError, TelegramServerError):
            if i == attempts - 1:
                raise
            await asyncio.sleep(2 * (i + 1))


async def send_report(bot: Bot, d1: date, d2: date, head: str, *, files: bool = True, tail: str = "") -> None:
    """Umumiy hisobot: matn (bo'lim tugmalari bilan) + PDF + Excel."""
    api = get_api()
    data = await api.report("all", d1, d2)
    text = f"<b>{head}</b>\n\n{data['text']}"
    if len(text) > 4090:
        text = data["text"]
    attach = []
    if files:
        for fmt in ("pdf", "xlsx"):
            try:
                content = await api.report_file("all", d1, d2, fmt)
                attach.append((content, filename("all", d1, d2, fmt), caption("all", d1, d2)))
            except ApiError as e:  # fayl chiqmasa ham matn yetib borsin; tugma bilan qayta olish mumkin
                log.warning("%s tayyorlanmadi: %s", fmt, e)
    await broadcast(bot, text, attach, kb.scheduled(d1, d2))
    if tail:
        with contextlib.suppress(Undelivered):
            await broadcast(bot, tail)


async def send_bux_pack(bot: Bot, d1: date, d2: date) -> None:
    """Oy boshida: o'tgan oyning buxgalteriya to'plami (PDF + Excel) hammaga."""
    api = get_api()
    attach = []
    for fmt in ("pdf", "xlsx"):
        content = await api.report_file("bux", d1, d2, fmt)
        attach.append((content, filename("bux", d1, d2, fmt), caption("bux", d1, d2)))
    month = f"{texts.MONTHS[d1.month - 1].capitalize()} {d1.year}"
    text = (
        f"<b>📒 Buxgalteriya to'plami — {month}</b>\n\n"
        "Balans, 2-shakl, aylanma-saldo va hisob guruhlari ilova qilingan. Oy holatini Buxgalteriya bo‘limida tekshiring."
    )
    await broadcast(bot, text, attach)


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


def daily_days(now: datetime, hhmm: str, last: str | None) -> list[date]:
    """Kunlik hisobot qaysi kunlar uchun yuborilishi kerak (bugun — vaqti kelgan bo'lsa; o'tkazib yuborilganlar ham)."""
    h, m = _hm(hhmm, (21, 0))
    today = now.date()
    end = today if (now.hour, now.minute) >= (h, m) else today - timedelta(days=1)
    try:
        prev = date.fromisoformat(last) if last else None
    except ValueError:
        prev = None
    if prev is None or prev > today:  # birinchi ishga tushish — eskisi yuborilmaydi
        return [end] if end == today else []
    first = max(prev + timedelta(days=1), end - timedelta(days=MISSED_DAYS - 1))
    return [first + timedelta(days=i) for i in range((end - first).days + 1)]


def previous_month(d: date) -> tuple[date, date]:
    last = d.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last


def _weekday(v) -> int:
    """Sozlamadagi hafta kuni (0 — dushanba … 6 — yakshanba). Noto'g'ri qiymat — dushanba (bot to'xtab qolmasin)."""
    try:
        d = int(v or 0)
    except (TypeError, ValueError):
        return 0
    return d if 0 <= d <= 6 else 0


async def run_jobs(bot: Bot, now: datetime, state: dict, save=lambda s: None) -> list[str]:
    """Vaqti kelgan hisobotlarni yuboradi; yuborilganlar nomini qaytaradi (sinov uchun).

    Har bir ish alohida: biri xato bersa, qolganlari baribir ketadi va yuborilgani takrorlanmaydi.
    """
    api = get_api()
    cfg = (await api.summary()).get("settings") or {}
    sent: list[str] = []
    today = now.date()

    async def job(name: str, mark: date, coro) -> bool:
        try:
            await coro
        except (ApiError, Undelivered) as e:
            log.warning("%s hisoboti yuborilmadi, keyinroq qayta uriniladi: %s", name, e)
            return False
        except Exception:  # noqa: BLE001 - bitta hisobotdagi xato boshqalarini to'xtatmasin
            log.exception("%s hisobotida xato", name)
            return False
        state[name] = mark.isoformat()
        save(state)
        sent.append(name)
        return True

    async def daily(d: date) -> None:
        head = "📊 Kunlik hisobot" + ("" if d == today else f" ({d:%d.%m.%Y} — kechikib yetkazildi)")
        tail = ""
        if d == today and cfg.get("onLowStock", True):
            try:
                alerts = await api.alerts()
                if alerts.get("lowStock"):
                    tail = texts.low_text(alerts)
            except ApiError as e:
                log.warning("Qoldiq olinmadi, kunlik hisobot alohida tayyorlanadi. %s", e)
        await send_report(bot, d, d, head, files=cfg.get("attachExcel", True), tail=tail)

    async def morning() -> None:
        yesterday = await api.summary((today - timedelta(days=1)).isoformat())
        text = texts.morning_text(yesterday, await api.alerts(), await api.integrity())
        await broadcast(bot, text, markup=kb.menu())

    if cfg.get("dailyReport", True):
        for d in daily_days(now, cfg.get("dailyReportTime", "21:00"), state.get("daily")):
            if not await job("daily", d, daily(d)):
                break  # tartib buzilmasin — keyingi daqiqada shu kundan davom etadi

    if cfg.get("morningReport", True) and due(now, cfg.get("morningReportTime", "09:00"), state.get("morning")):
        await job("morning", today, morning())

    if (
        cfg.get("weeklyReport", True)
        and now.weekday() == _weekday(cfg.get("weeklyReportDay"))
        and due(now, cfg.get("weeklyReportTime", "09:00"), state.get("weekly"))
    ):
        d2 = today - timedelta(days=1)
        await job("weekly", today, send_report(bot, d2 - timedelta(days=6), d2, "📆 Haftalik hisobot"))

    if (
        cfg.get("monthlyReport", True)
        and today.day == 1
        and due(now, cfg.get("monthlyReportTime", "09:00"), state.get("monthly"))
    ):
        d1, d2 = previous_month(today)
        head = f"📅 {texts.MONTHS[d1.month - 1].capitalize()} oyi yakuni"
        await job("monthly", today, send_report(bot, d1, d2, head))

    if (
        cfg.get("monthlyReport", True)
        and today.day == 1
        and due(now, cfg.get("monthlyReportTime", "09:00"), state.get("monthly_bux"))
    ):
        # Oy yopilgach (server o'zi yopadi) buxgalteriya to'plami — buxgalterga tayyor fayllar
        d1, d2 = previous_month(today)
        await job("monthly_bux", today, send_bux_pack(bot, d1, d2))

    return sent


async def scheduler(bot: Bot) -> None:
    tz = ZoneInfo(get_settings().timezone)
    while True:
        try:
            await run_jobs(bot, datetime.now(tz).replace(tzinfo=None), _state(), _save)
        except ApiError as e:
            log.warning("Rejalashtiruvchi: %s", e)
        except Exception:  # noqa: BLE001
            log.exception("Rejalashtiruvchida xato")
        await asyncio.sleep(60)


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    s = get_settings()
    if not s.bot_token:
        raise SystemExit("BOT_TOKEN berilmagan: bot/.env fayliga @BotFather bergan tokenni yozing")
    bot = Bot(s.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))
    dp = Dispatcher()
    dp.include_router(router)
    with contextlib.suppress(TelegramAPIError):
        await bot.delete_my_commands()  # buyruqlar yo'q — hammasi tugmalar orqali
    task = asyncio.create_task(scheduler(bot))
    try:
        await dp.start_polling(bot)
    finally:
        task.cancel()
        await get_api().close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
