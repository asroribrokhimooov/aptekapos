"""Bot buyruqlari. Faqat ruxsat berilgan Telegram akkauntlar (ega / menejer / buxgalter) ishlata oladi."""

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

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


MENU = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=texts.BTN_TODAY), KeyboardButton(text=texts.BTN_MONTH)],
        [KeyboardButton(text=texts.BTN_SHIFT), KeyboardButton(text=texts.BTN_DEBTS)],
        [KeyboardButton(text=texts.BTN_EXPIRY), KeyboardButton(text=texts.BTN_LOW)],
    ],
    resize_keyboard=True,
    input_field_placeholder="Dori nomini yozing — qoldig'ini aytaman",
)


async def allowed(user_id: int) -> dict | None:
    if user_id in get_settings().admin_ids:
        return {"role": "owner", "name": "Ega"}
    try:
        return await get_api().whois(user_id)
    except ApiError:
        return None


async def guard(message: Message) -> bool:
    if not message.from_user:
        return False
    if await allowed(message.from_user.id):
        return True
    await message.answer(texts.NO_ACCESS.format(id=message.from_user.id))
    return False


async def safe(message: Message, coro) -> None:
    try:
        text = await coro
    except ApiError as e:
        text = f"⚠️ {e}"
    await message.answer(text, reply_markup=MENU)


@router.message(CommandStart())
async def start(message: Message):
    if not await guard(message):
        return
    who = await allowed(message.from_user.id) or {}
    await message.answer(texts.welcome(message.from_user.first_name or who.get("name", "")), reply_markup=MENU)


async def _today() -> str:
    return texts.day_report(await get_api().summary())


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


@router.message(Command("bugun"))
@router.message(F.text == texts.BTN_TODAY)
async def today(message: Message):
    if await guard(message):
        await safe(message, _today())


@router.message(Command("oy"))
@router.message(F.text == texts.BTN_MONTH)
async def month(message: Message):
    if await guard(message):
        await safe(message, _month())


@router.message(Command("smena"))
@router.message(F.text == texts.BTN_SHIFT)
async def shift(message: Message):
    if await guard(message):
        await safe(message, _shift())


@router.message(Command("muddat"))
@router.message(F.text == texts.BTN_EXPIRY)
async def expiry(message: Message):
    if await guard(message):
        await safe(message, _expiry())


@router.message(Command("kam"))
@router.message(F.text == texts.BTN_LOW)
async def low(message: Message):
    if await guard(message):
        await safe(message, _low())


@router.message(Command("qarzlar"))
@router.message(F.text == texts.BTN_DEBTS)
async def debts(message: Message):
    if await guard(message):
        await safe(message, _debts())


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
    if len(q) < 2:
        return
    await safe(message, _stock(q))
