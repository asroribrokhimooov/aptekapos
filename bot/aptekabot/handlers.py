"""Bot buyruqlari. Faqat ruxsat berilgan Telegram akkauntlar (ega / menejer / buxgalter) ishlata oladi."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from aptekabot import texts
from aptekabot.api import Api, ApiError
from aptekabot.config import get_settings

router = Router()
api: Api | None = None


def get_api() -> Api:
    global api
    if api is None:
        api = Api()
    return api


def today() -> date:
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def kb(*rows: list[str]) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=t) for t in row] for row in rows],
        resize_keyboard=True,
        input_field_placeholder="Dori nomini yozing — qoldig'ini aytaman",
    )


MENU = kb(
    [texts.BTN_TODAY, texts.BTN_WEEK, texts.BTN_MONTH],
    [texts.BTN_SHIFT, texts.BTN_SHIFTS, texts.BTN_CASH],
    [texts.BTN_TOP, texts.BTN_DEMAND, texts.BTN_REORDER],
    [texts.BTN_EXPIRY, texts.BTN_LOW, texts.BTN_DEBTS],
    [texts.BTN_EXCEL, texts.BTN_HELP],
)


async def allowed(user_id: int) -> dict | None:
    if user_id in get_settings().admin_ids:
        return {"role": "owner", "name": "Ega"}
    try:
        return await get_api().whois(user_id)
    except ApiError:
        return None


async def guard(event: Message | CallbackQuery) -> bool:
    user = event.from_user
    if not user:
        return False
    if await allowed(user.id):
        return True
    text = texts.NO_ACCESS.format(id=user.id)
    if isinstance(event, CallbackQuery):
        await event.answer("Ruxsat yo'q", show_alert=True)
    else:
        await event.answer(text)
    return False


async def safe(message: Message, coro, markup=None) -> None:
    try:
        text = await coro
    except ApiError as e:
        text = f"⚠️ {e}"
    await message.answer(text, reply_markup=markup or MENU)


# ---------------------------------------------------------------- matn tayyorlovchilar


async def week_text() -> str:
    t = today()
    return texts.period_report(
        await get_api().period((t - timedelta(days=6)).isoformat(), t.isoformat()), "📆 Oxirgi 7 kun"
    )


async def cash_text() -> str:
    a = get_api()
    return texts.balances_text(await a.summary(), await a.integrity())


async def analytics() -> dict:
    return await get_api().analytics(30)


def shifts_keyboard(items: list[dict]) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=texts.shift_button(s), callback_data=f"shift:{s['id']}")] for s in items]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def excel_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"📎 {label}", callback_data=f"xlsx:{key}")]
        for key, (label, _, _) in texts.EXCEL_KINDS.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def excel_range(span: str | None) -> tuple[str | None, str | None]:
    t = today()
    if span == "today":
        return t.isoformat(), t.isoformat()
    if span == "month":
        return t.replace(day=1).isoformat(), t.isoformat()
    if span == "30d":
        return (t - timedelta(days=29)).isoformat(), t.isoformat()
    return None, None


async def excel_file(key: str) -> tuple[BufferedInputFile, str]:
    label, kind, span = texts.EXCEL_KINDS[key]
    d1, d2 = excel_range(span)
    data = await get_api().xlsx(kind, d1, d2)
    suffix = f"-{d1}" if d1 == d2 and d1 else (f"-{d1}-{d2}" if d1 else f"-{today().isoformat()}")
    return BufferedInputFile(data, filename=f"{kind}{suffix}.xlsx"), label


# ---------------------------------------------------------------- buyruqlar


@router.message(CommandStart())
async def start(message: Message):
    if not await guard(message):
        return
    who = await allowed(message.from_user.id) or {}
    await message.answer(texts.welcome(message.from_user.first_name or who.get("name", "")), reply_markup=MENU)


@router.message(Command("yordam", "help"))
@router.message(F.text == texts.BTN_HELP)
async def help_cmd(message: Message):
    if await guard(message):
        await message.answer(texts.HELP, reply_markup=MENU)


async def _today() -> str:
    return texts.day_report(await get_api().summary())


async def _yesterday() -> str:
    d = (today() - timedelta(days=1)).isoformat()
    return texts.day_report(await get_api().summary(d), "📊 Kecha — " + texts.human_date(d))


async def _month() -> str:
    return texts.month_report(await get_api().summary())


async def _shift() -> str:
    return texts.shift_text(await get_api().summary())


async def _expiry() -> str:
    return texts.expiry_text(await get_api().alerts())


async def _low() -> str:
    return texts.low_text(await get_api().alerts())


async def _debts() -> str:
    return texts.debts_text(await get_api().debts())


async def _top() -> str:
    return texts.top_text(await analytics())


async def _demand() -> str:
    return texts.demand_text(await analytics())


async def _reorder() -> str:
    return texts.reorder_text(await analytics())


SIMPLE = [
    (("bugun",), texts.BTN_TODAY, _today),
    (("kecha",), None, _yesterday),
    (("hafta",), texts.BTN_WEEK, week_text),
    (("oy",), texts.BTN_MONTH, _month),
    (("smena",), texts.BTN_SHIFT, _shift),
    (("kassa", "tekshir"), texts.BTN_CASH, cash_text),
    (("top",), texts.BTN_TOP, _top),
    (("talab",), texts.BTN_DEMAND, _demand),
    (("buyurtma",), texts.BTN_REORDER, _reorder),
    (("muddat",), texts.BTN_EXPIRY, _expiry),
    (("kam",), texts.BTN_LOW, _low),
    (("qarzlar",), texts.BTN_DEBTS, _debts),
]


def _register(commands: tuple[str, ...], button: str | None, fn) -> None:
    async def handler(message: Message):
        if await guard(message):
            await safe(message, fn())

    handler.__name__ = f"cmd_{commands[0]}"
    router.message(Command(*commands))(handler)
    if button:
        router.message(F.text == button)(handler)


for _cmds, _btn, _fn in SIMPLE:
    _register(_cmds, _btn, _fn)


@router.message(Command("smenalar"))
@router.message(F.text == texts.BTN_SHIFTS)
async def shifts(message: Message):
    if not await guard(message):
        return
    try:
        items = await get_api().shifts(10)
    except ApiError as e:
        await message.answer(f"⚠️ {e}", reply_markup=MENU)
        return
    await message.answer(texts.shifts_text(items), reply_markup=shifts_keyboard(items) if items else MENU)


@router.callback_query(F.data.startswith("shift:"))
async def shift_cb(call: CallbackQuery):
    if not await guard(call):
        return
    try:
        s = await get_api().shift(int(call.data.split(":", 1)[1]))
        text = texts.shift_detail(s) if s else "Smena topilmadi"
    except (ApiError, ValueError) as e:
        text = f"⚠️ {e}"
    await call.message.answer(text)
    await call.answer()


@router.message(Command("excel"))
@router.message(F.text == texts.BTN_EXCEL)
async def excel(message: Message):
    if await guard(message):
        await message.answer("<b>📎 Qaysi hisobot kerak?</b>", reply_markup=excel_keyboard())


@router.callback_query(F.data.startswith("xlsx:"))
async def excel_cb(call: CallbackQuery):
    if not await guard(call):
        return
    key = call.data.split(":", 1)[1]
    if key not in texts.EXCEL_KINDS:
        await call.answer("Noma'lum hisobot")
        return
    await call.answer("Tayyorlanmoqda…")
    try:
        file, label = await excel_file(key)
        await call.message.answer_document(file, caption=f"📎 {label}")
    except ApiError as e:
        await call.message.answer(f"⚠️ {e}")


async def _stock(q: str) -> str:
    return texts.stock_text(q, await get_api().stock(q))


@router.message(Command("qoldiq"))
async def stock_cmd(message: Message, command: CommandObject):
    if not await guard(message):
        return
    q = (command.args or "").strip()
    if len(q) < 2:
        await message.answer("Masalan: <code>/qoldiq ivermek</code>", reply_markup=MENU)
        return
    await safe(message, _stock(q))


@router.message(Command("id"))
async def my_id(message: Message):
    await message.answer(f"Telegram ID: <code>{message.from_user.id}</code>")


@router.message(F.text)
async def free_text(message: Message):
    if not await guard(message):
        return
    q = message.text.strip()
    if len(q) < 2 or q.startswith("/"):
        return
    await safe(message, _stock(q))
