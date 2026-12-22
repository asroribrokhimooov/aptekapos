"""Hisobot yordamchisi: hamma narsa inline tugmalar orqali.

Bo'lim → davr → matnli hisobot; ostida PDF va Excel tugmalari xuddi shu hisobotni fayl qilib beradi.
Tezkor tugmalar: hozirgi holat, ogohlantirishlar, hisob tekshiruvi; yozilgan matn — tovar qidirish.
Faqat ruxsat berilgan Telegram akkauntlar (ega / menejer / buxgalter) ishlata oladi.
"""

import contextlib
import logging
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram import BaseMiddleware, F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from aptekabot import keyboards as kb
from aptekabot import periods, texts
from aptekabot.api import Api, ApiError
from aptekabot.config import get_settings

log = logging.getLogger("aptekabot")
router = Router()
api: Api | None = None
_busy: set[tuple[int, str]] = set()  # (foydalanuvchi, tugma) — ketma-ket bosilganda bir marta tayyorlanadi


class Custom(StatesGroup):
    dates = State()


def get_api() -> Api:
    global api
    if api is None:
        api = Api()
    return api


def now() -> datetime:
    return datetime.now(ZoneInfo(get_settings().timezone)).replace(tzinfo=None)


def today() -> date:
    return now().date()


# Ruxsatsiz foydalanuvchi: uning har bir xabari serverga so'rov bo'lmasin va javob bilan "spam" qilinmasin
DENY_TTL = 60
_denied: dict[int, float] = {}


async def allowed(user_id: int) -> dict | None:
    """Ruxsati bo'lsa — kimligi; bo'lmasa None. Server javob bermasa ApiError."""
    if user_id in get_settings().admin_ids:
        return {"role": "owner", "name": "Ega"}
    t = time.monotonic()
    if _denied.get(user_id, 0) > t:
        return None
    who = await get_api().whois(user_id)
    if not who:
        if len(_denied) > 10_000:
            _denied.clear()
        _denied[user_id] = t + DENY_TTL
    return who


class Access(BaseMiddleware):
    """Ruxsatsiz foydalanuvchi hech qanday hisobotni ko'ra olmaydi — har bir xabar va tugma shu yerdan o'tadi."""

    async def __call__(self, handler, event, data):
        user = event.from_user
        if not user:
            return None
        call = isinstance(event, CallbackQuery)
        chat = event.message.chat if call and event.message else getattr(event, "chat", None)
        if chat is None or chat.type != "private" or chat.id != user.id:
            if call:
                await event.answer("Faqat shaxsiy chatda ishlaydi", show_alert=True)
            return None
        if not call and (event.text or "").split("@")[0].strip() == "/id":
            return await handler(event, data)
        repeat = _denied.get(user.id, 0) > time.monotonic()
        try:
            who = await allowed(user.id)
        except ApiError:
            await event.answer(texts.NO_SERVER, **({"show_alert": True} if call else {}))
            return None
        if not who or who.get("role") not in ("owner", "manager", "accountant"):
            if call:
                await event.answer("Ruxsat yo'q", show_alert=True)
            elif not repeat or (event.text or "").startswith("/start"):  # boshqa xabarlarga daqiqada bir marta
                await event.answer(texts.NO_ACCESS.format(id=user.id))
            return None
        data["who"] = who
        return await handler(event, data)


router.message.outer_middleware(Access())
router.callback_query.outer_middleware(Access())


async def show(call: CallbackQuery, text: str, markup: InlineKeyboardMarkup) -> None:
    """Xabarni o'rnida yangilaydi; eski xabarni tahrirlab bo'lmasa — yangisini yuboradi."""
    try:
        if isinstance(call.message, Message):
            await call.message.edit_text(text, reply_markup=markup)
            return
    except TelegramBadRequest as e:
        if "not modified" in str(e):
            return
        log.info("Xabar tahrirlanmadi: %s", e)
    await call.bot.send_message(call.from_user.id, text, reply_markup=markup)


async def send_menu(message: Message) -> None:
    await message.answer(texts.MENU, reply_markup=kb.menu())


def filename(section: str, d1: date, d2: date, fmt: str) -> str:
    span = f"{d1:%d.%m.%Y}" + ("" if d1 == d2 else f"-{d2:%d.%m.%Y}")
    title = kb.SECTIONS[section].split(" ", 1)[1].split(" (")[0].replace(" ", "-").replace("'", "")
    return f"{title}-{span}.{fmt}"


# ---------------------------------------------------------------- xabarlar


@router.message(Command("id"))
async def my_id(message: Message):
    await message.answer(f"Telegram ID: <code>{message.from_user.id}</code>")


@router.message(CommandStart())
async def start(message: Message, state: FSMContext, who: dict):
    await state.clear()
    # Eski versiyadagi pastki tugmalar bo'lsa — olib tashlanadi
    name = message.from_user.first_name or who.get("name", "")
    await message.answer(texts.welcome(name), reply_markup=ReplyKeyboardRemove())
    await send_menu(message)


@router.message(Command("help", "menu"))
async def help_menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(texts.HELP, reply_markup=kb.menu())


@router.message(Custom.dates, F.text, ~F.text.startswith("/"))
async def typed_dates(message: Message, state: FSMContext):
    section = (await state.get_data()).get("section")
    if section not in kb.SECTIONS:
        await state.clear()
        await send_menu(message)
        return
    try:
        d1, d2 = periods.parse_range(message.text[:200], today())
    except ValueError as e:
        await message.answer(texts.bad_dates(str(e)))
        return
    await state.clear()
    await new_report(message, section, d1, d2)


@router.message(F.text, ~F.text.startswith("/"))
async def search_text(message: Message, state: FSMContext):
    """Yozilgan matn — tovar qidirish (nom, modda, kod yoki shtrix-kod). Juda qisqa bo'lsa — menyu."""
    await state.clear()
    q = " ".join(message.text.split())[:100]
    if len(q) < 2:
        await send_menu(message)
        return
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    try:
        items = await get_api().stock(q)
    except ApiError as e:
        await message.answer(f"⚠️ {texts.escape(e)}", reply_markup=kb.menu())
        return
    await message.answer(texts.stock_text(q, items), reply_markup=kb.search_kb() if items else kb.menu())


@router.message()
async def anything(message: Message, state: FSMContext):
    await state.clear()
    await send_menu(message)


async def new_report(message: Message, section: str, d1: date, d2: date) -> None:
    """Hisobotni yangi xabar qilib yuboradi."""
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    try:
        data = await get_api().report(section, d1, d2)
    except ApiError as e:
        await message.answer(f"⚠️ {texts.escape(e)}", reply_markup=kb.period_menu(section))
        return
    await message.answer(texts.stamped(data["text"], now()), reply_markup=kb.report(section, d1, d2))


# ---------------------------------------------------------------- tugmalar


@router.callback_query(F.data == "x")
async def noop(call: CallbackQuery):
    await call.answer()


@router.callback_query(F.data == "menu")
async def menu_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.answer()
    await show(call, texts.MENU, kb.menu())


def _section(call: CallbackQuery, index: int = 1) -> str | None:
    parts = call.data.split(":")
    s = parts[index] if len(parts) > index else ""
    return s if s in kb.SECTIONS else None


async def _stale(call: CallbackQuery) -> None:
    await call.answer("Bu tugma eskirgan")
    await show(call, texts.MENU, kb.menu())


@router.callback_query(F.data.startswith("s:"))
async def section_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    section = _section(call)
    if not section:
        return await _stale(call)
    await call.answer()
    await show(call, texts.choose_period(kb.SECTIONS[section]), kb.period_menu(section))


@router.callback_query(F.data.startswith("g:"))
async def group_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    section, group = _section(call), call.data.split(":")[-1]
    if not section or group not in kb.GROUPS:
        return await _stale(call)
    await call.answer()
    text = texts.choose_group(kb.SECTIONS[section], kb.GROUPS[group][0])
    await show(call, text, kb.group_menu(section, group, today()))


@router.callback_query(F.data.startswith("c:"))
async def calendar_cb(call: CallbackQuery, state: FSMContext):
    section = _section(call)
    try:
        _, _, ym, s = call.data.split(":")
        month = today().replace(day=1) if ym == "0" else date(int(ym[:4]), int(ym[4:]), 1)
        begin = None if s == "0" else periods.parse_compact(s)
        if not periods.MIN_DATE <= month <= today() or (begin and not periods.MIN_DATE <= begin <= today()):
            section = None
    except ValueError:
        section = None
    if not section:
        return await _stale(call)
    # Kalendar o'rniga davrni yozib yuborish ham mumkin
    await state.set_state(Custom.dates)
    await state.update_data(section=section)
    await call.answer()
    text = texts.choose_dates(kb.SECTIONS[section], begin)
    await show(call, text, kb.calendar_kb(section, month, begin, today()))


@router.callback_query(F.data.startswith("d:"))
async def day_cb(call: CallbackQuery, state: FSMContext):
    section = _section(call)
    try:
        _, _, s, d = call.data.split(":")
        day = periods.parse_compact(d)
        begin = None if s == "0" else periods.parse_compact(s)
        if not periods.MIN_DATE <= day <= today() or (begin and not periods.MIN_DATE <= begin <= today()):
            section = None
    except ValueError:
        section = None
    if not section:
        return await _stale(call)
    if begin is None:
        await state.set_state(Custom.dates)
        await state.update_data(section=section)
        await call.answer("Endi tugash sanasini tanlang")
        text = texts.choose_dates(kb.SECTIONS[section], day)
        await show(call, text, kb.calendar_kb(section, day.replace(day=1), day, today()))
        return
    try:
        d1, d2 = periods.check(begin, day, today())
    except ValueError as e:
        await call.answer(str(e), show_alert=True)
        return
    await state.clear()
    await report_in_place(call, section, d1, d2)


@router.callback_query(F.data.startswith("r:"))
async def report_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    section, span = _section(call), periods.resolve(call.data.split(":")[-1], today())
    if not section or not span:
        return await _stale(call)
    await report_in_place(call, section, *span)


async def report_in_place(call: CallbackQuery, section: str, d1: date, d2: date) -> None:
    async with once(call) as first:
        if not first:
            return
        await call.answer("Tayyorlanmoqda…")
        try:
            data = await get_api().report(section, d1, d2)
        except ApiError as e:
            await show(call, f"⚠️ {texts.escape(e)}", kb.period_menu(section))
            return
        await show(call, texts.stamped(data["text"], now()), kb.report(section, d1, d2))


@router.callback_query(F.data.startswith("n:"))
async def report_new_cb(call: CallbackQuery):
    """O'zi kelgan hisobot ostidagi bo'lim tugmasi: javob yangi xabar bo'lib keladi, hisobotning o'zi joyida qoladi."""
    section, span = _section(call), periods.resolve(call.data.split(":")[-1], today())
    if not section or not span:
        return await _stale(call)
    async with once(call) as first:
        if not first:
            return
        await call.answer("Tayyorlanmoqda…")
        try:
            data = await get_api().report(section, *span)
        except ApiError as e:
            await call.bot.send_message(call.from_user.id, f"⚠️ {texts.escape(e)}")
            return
        text = texts.stamped(data["text"], now())
        await call.bot.send_message(call.from_user.id, text, reply_markup=kb.report(section, *span))


@router.callback_query(F.data.startswith("b:"))
async def same_period_cb(call: CallbackQuery):
    span = periods.resolve(call.data.split(":")[-1], today())
    if not span:
        return await _stale(call)
    await call.answer()
    await show(call, texts.same_period(*span), kb.same_period(*span))


@router.callback_query(F.data.startswith("f:"))
async def file_cb(call: CallbackQuery):
    parts = call.data.split(":")
    section, span = _section(call, 2), periods.resolve(parts[-1], today())
    fmt = parts[1]
    if fmt not in ("pdf", "xlsx") or not section or not span:
        return await _stale(call)
    async with once(call) as first:
        if not first:
            return
        await call.answer("Fayl tayyorlanmoqda…")
        chat = call.from_user.id
        with contextlib.suppress(TelegramAPIError):
            await call.bot.send_chat_action(chat, ChatAction.UPLOAD_DOCUMENT)
        try:
            data = await get_api().report_file(section, *span, fmt)
        except ApiError as e:
            await call.bot.send_message(chat, f"⚠️ {texts.escape(e)}")
            return
        await call.bot.send_document(
            chat, BufferedInputFile(data, filename(section, *span, fmt)), caption=caption(section, *span)
        )


@router.callback_query(F.data == "now")
async def now_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    async with once(call) as first:
        if not first:
            return
        await call.answer()
        try:
            data = await get_api().summary()
        except ApiError as e:
            await show(call, f"⚠️ {texts.escape(e)}", kb.menu())
            return
        await show(call, texts.stamped(texts.now_text(data), now()), kb.now_kb())


ALERT_VIEWS = {"exp": texts.expiring_text, "low": texts.low_text}


@router.callback_query(F.data == "al")
@router.callback_query(F.data.startswith("al:"))
async def alerts_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    view = call.data.split(":", 1)[1] if ":" in call.data else ""
    if view not in ("", "exp", "low", "debt"):
        return await _stale(call)
    async with once(call) as first:
        if not first:
            return
        await call.answer()
        try:
            if view == "debt":
                text = texts.debts_text(await get_api().debts())
            else:
                data = await get_api().alerts()
                text = ALERT_VIEWS[view](data) if view else texts.alerts_text(data)
        except ApiError as e:
            await show(call, f"⚠️ {texts.escape(e)}", kb.menu())
            return
        await show(call, texts.stamped(text, now()), kb.alerts_kb(view))


@router.callback_query(F.data == "q")
async def search_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()  # keyingi yozilgan matn tovar qidiruvi bo'ladi
    await call.answer()
    await show(call, texts.SEARCH, kb.search_kb())


@router.callback_query(F.data == "tk")
async def check_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    async with once(call) as first:
        if not first:
            return
        await call.answer("Tekshirilmoqda…")
        try:
            data = await get_api().integrity()
        except ApiError as e:
            await show(call, f"⚠️ {texts.escape(e)}", kb.menu())
            return
        await show(call, texts.stamped(texts.integrity_text(data), now()), kb.back_kb())


@router.callback_query(F.data.startswith("u:"))
async def brief_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        _, view, period, number = call.data.split(":")
        days, page = int(period), int(number)
    except ValueError:
        return await _stale(call)
    if view not in kb.BRIEFS or days not in kb.PERIODS or not 1 <= page <= 1_000_000:
        return await _stale(call)
    async with once(call) as first:
        if not first:
            return
        await call.answer()
        try:
            data = await get_api().brief(view, days, page)
        except ApiError as e:
            await show(call, f"⚠️ {texts.escape(e)}", kb.menu())
            return
        text = texts.brief(view, days, data)
        await show(call, texts.stamped(text, now()), kb.brief(view, days, data["page"], data["pages"]))


@router.callback_query(F.data == "pk")
async def pack_menu_cb(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.answer()
    await show(call, texts.PACK, kb.pack_menu(today()))


@router.callback_query(F.data.startswith("p:"))
async def pack_cb(call: CallbackQuery):
    span = periods.resolve(call.data.split(":", 1)[1], today())
    if not span:
        return await _stale(call)
    async with once(call) as first:
        if not first:
            return
        await call.answer("Buxgalteriya to'plami tayyorlanmoqda…")
        await send_pack(call.bot, call.from_user.id, *span)


async def send_pack(bot, chat: int, d1: date, d2: date) -> None:
    """Buxgalteriya to'plami: PDF va Excel (balans, 2-shakl, aylanma-saldo, guruhlar, kamomad, asosiy vositalar)."""
    with contextlib.suppress(TelegramAPIError):
        await bot.send_chat_action(chat, ChatAction.UPLOAD_DOCUMENT)
    for fmt in ("pdf", "xlsx"):
        try:
            data = await get_api().report_file("bux", d1, d2, fmt)
        except ApiError as e:
            await bot.send_message(chat, f"⚠️ {texts.escape(e)}")
            return
        await bot.send_document(
            chat, BufferedInputFile(data, filename("bux", d1, d2, fmt)), caption=caption("bux", d1, d2)
        )


def caption(section: str, d1: date, d2: date) -> str:
    span = f"{d1:%d.%m.%Y}" if d1 == d2 else f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}"
    return f"<b>{texts.escape(kb.SECTIONS[section])}</b>\n📅 {span}"


@contextlib.asynccontextmanager
async def once(call: CallbackQuery):
    key = (call.from_user.id, call.data)
    if key in _busy:
        await call.answer("Tayyorlanmoqda, biroz kuting…")
        yield False
        return
    _busy.add(key)
    try:
        yield True
    finally:
        _busy.discard(key)


@router.callback_query()
async def unknown_cb(call: CallbackQuery):
    await _stale(call)


@router.error()
async def on_error(event: ErrorEvent):
    log.error("Botda xato", exc_info=event.exception)
    call, message = event.update.callback_query, event.update.message
    with contextlib.suppress(TelegramAPIError):
        text = "⚠️ Kutilmagan xato. Birozdan keyin qayta urinib ko'ring."
        if call:
            await call.bot.send_message(call.from_user.id, text, reply_markup=kb.menu())
        elif message:
            await message.answer(text, reply_markup=kb.menu())
    return True
