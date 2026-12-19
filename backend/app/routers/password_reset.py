"""Parolni (va loginni) Telegram bot orqali tiklash.

1. Kirish sahifasida «Parolni unutdingizmi?» → ``POST /start`` — bir martalik havola: ``t.me/<bot>?start=<token>``.
2. Foydalanuvchi botda «Start» bosadi. Sahifa ``POST /status`` ni har 2 soniyada so'raydi; shu so'rov Telegram'dan
   yangi xabarlarni oladi (``getUpdates``) — bot alohida dastur sifatida doimiy ishlashi shart emas.
3. Start bosgan Telegram akkaunt qaysi xodimga bog'langan bo'lsa, bot unga 4 xonali kod va loginini yuboradi.
4. ``POST /finish`` — kod + yangi parol: parol almashadi, boshqa qurilmalardagi sessiyalar yopiladi, foydalanuvchi kiradi.

Xavfsizlik: kod faqat xodimga oldindan bog'langan Telegram akkauntga boradi; havola 10 daqiqa, kod uchun 5 urinish;
kod bazada xesh ko'rinishida. Begona odam havolani olsa ham, kod uning Telegramiga kelmaydi.
"""

import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from datetime import timedelta
from html import escape

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import delete, func, select, update

from app import throttle
from app.audit import client_ip, record
from app.config import WEAK_PASSWORDS, get_settings
from app.db import now
from app.deps import Session, revalidate
from app.models import PasswordReset, User
from app.routers.auth import MIN_PASSWORD, _close_other_sessions, _release, open_session, token_out
from app.schemas import In
from app.security import hash_async

log = logging.getLogger("aptekapos.reset")
router = APIRouter(prefix="/api/auth/reset", tags=["auth"])

TTL = timedelta(minutes=10)
MAX_PENDING = 300  # bir vaqtda ochiq tiklash havolalari (spamga qarshi)
MAX_ATTEMPTS = 5
STALE = 15 * 60  # bundan eski Telegram xabarlari e'tiborsiz qoldiriladi (server o'chiq paytda kelganlari)
POLL_EVERY = 1.5  # Telegram'ga eng ko'pi bilan shuncha soniyada bir marta murojaat

_lock = asyncio.Lock()
_offset = 0
_last_poll = 0.0


class TokenIn(In):
    token: str = Field(min_length=20, max_length=64)


class FinishIn(TokenIn):
    code: str = Field(pattern=r"^\d{4}$")
    password: str = Field(min_length=MIN_PASSWORD, max_length=200)


def bot() -> tuple[str, str]:
    s = get_settings()
    name = s.reset_bot_username.removeprefix("https://").removeprefix("t.me/").lstrip("@").strip("/")
    return s.reset_bot_token, name


def _hash(token: str, code: str) -> str:
    return hashlib.sha256(f"{token}:{code}".encode()).hexdigest()


async def _api(client: httpx.AsyncClient, method: str, **payload) -> dict:
    token, _ = bot()
    res = await client.post(f"https://api.telegram.org/bot{token}/{method}", json=payload)
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code == 401:
        raise HTTPException(503, "Parolni tiklash boti tokeni noto'g'ri (RESET_BOT_TOKEN)")
    return body


async def _reply(client: httpx.AsyncClient, chat_id: int, text: str) -> None:
    try:
        await _api(client, "sendMessage", chat_id=chat_id, text=text, parse_mode="HTML")
    except httpx.HTTPError:
        log.warning("Tiklash boti: xabar yuborilmadi")


async def _handle(session, client: httpx.AsyncClient, message: dict) -> None:
    text = str(message.get("text") or "")
    chat_id = (message.get("chat") or {}).get("id")
    tid = (message.get("from") or {}).get("id")
    if not chat_id or not isinstance(tid, int) or not text.startswith("/start"):
        if chat_id:
            await _reply(
                client, chat_id, "Parolni tiklash uchun Ubox POS kirish sahifasida «Parolni unutdingizmi?» ni bosing."
            )
        return
    parts = text.split(maxsplit=1)
    token = parts[1].strip() if len(parts) > 1 else ""
    row = await session.get(PasswordReset, token) if token else None
    if not row:
        await _reply(
            client, chat_id, "Parolni tiklash uchun Ubox POS kirish sahifasida «Parolni unutdingizmi?» ni bosing."
        )
        return
    if row.used or row.expires_at < now():
        await _reply(client, chat_id, "⌛ Havola eskirgan. Saytda «Parolni unutdingizmi?» ni qaytadan bosing.")
        return
    if row.code_hash:
        if row.telegram_id == tid:
            await _reply(client, chat_id, "Kod shu chatga yuborilgan — yuqoridagi xabarga qarang.")
        return  # boshqa akkaunt shu havola bilan Start bossa — e'tibor berilmaydi
    user = await session.scalar(select(User).where(User.telegram_id == tid, User.is_active.is_(True)))
    row.telegram_id = tid
    if not user:
        await session.commit()
        await _reply(
            client,
            chat_id,
            "Bu Telegram akkaunt Ubox POS'dagi hech bir xodimga bog'lanmagan.\n"
            f"Ega Xodimlar bo'limida sizning Telegram ID ingizni kiritsin: <code>{tid}</code>",
        )
        return
    code = f"{secrets.randbelow(10_000):04d}"
    row.user_id = user.id
    row.code_hash = _hash(row.token, code)
    await session.commit()
    await _reply(
        client,
        chat_id,
        f"🔐 Parolni tiklash kodi: <b>{code}</b>\n\n"
        f"Loginingiz: <code>{escape(user.username)}</code>\n"
        "Kodni saytga kiriting va yangi parol yarating. Kod 10 daqiqa amal qiladi.\n"
        "Bu kodni hech kimga bermang — Ubox POS xodimlari uni hech qachon so'ramaydi.",
    )


async def poll(session) -> None:
    """Telegram'dan yangi xabarlarni bir marta oladi (kutmasdan) va /start buyruqlariga javob beradi."""
    global _offset, _last_poll
    if _lock.locked() or time.monotonic() - _last_poll < POLL_EVERY:
        return
    async with _lock:
        _last_poll = time.monotonic()
        async with httpx.AsyncClient(timeout=10) as client:
            try:
                body = await _api(client, "getUpdates", offset=_offset, timeout=0, allowed_updates=["message"])
            except httpx.HTTPError:
                return  # internet yo'q — keyingi so'rovda yana urinadi
            if not body.get("ok"):
                log.warning("Tiklash boti: getUpdates — %s", str(body.get("description", ""))[:120])
                return
            for update in body.get("result") or []:
                _offset = max(_offset, int(update.get("update_id", 0)) + 1)
                message = update.get("message") or {}
                if time.time() - int(message.get("date") or 0) > STALE:
                    continue
                try:
                    await _handle(session, client, message)
                except HTTPException:
                    raise
                except Exception:  # bitta buzuq xabar qolganlarini to'xtatmasin
                    await session.rollback()
                    log.exception("Tiklash boti: xabarni qayta ishlashda xato")


def _enabled() -> bool:
    token, name = bot()
    return bool(token and name)


@router.get("/config")
async def config():
    _, name = bot()
    return {"enabled": _enabled(), "bot": name if _enabled() else ""}


@router.post("/start")
async def start(session: Session, request: Request):
    if not _enabled():
        raise HTTPException(503, "Parolni tiklash boti sozlanmagan (RESET_BOT_TOKEN, RESET_BOT_USERNAME)")
    ip = client_ip(request)
    throttle.check(f"reset-ip:{ip}")  # noto'g'ri kod ko'p kiritilgan kompyuter yangi havola ham ololmaydi
    throttle.hit(f"reset-start:{ip}")  # har bir yangi havola sanaladi: bazani yozuv bilan to'ldirib bo'lmaydi
    await session.execute(delete(PasswordReset).where(PasswordReset.expires_at < now() - timedelta(days=1)))
    pending = await session.scalar(
        select(func.count()).select_from(PasswordReset).where(PasswordReset.expires_at > now())
    )
    if (pending or 0) >= MAX_PENDING:
        raise HTTPException(429, "Hozir juda ko'p tiklash so'rovi bor — bir necha daqiqadan keyin urinib ko'ring")
    token = secrets.token_urlsafe(24)  # 32 belgi: Telegram start parametri (≤64, A-Z a-z 0-9 _ -)
    session.add(PasswordReset(token=token, expires_at=now() + TTL))
    await session.commit()
    _, name = bot()
    return {"token": token, "link": f"https://t.me/{name}?start={token}", "expiresIn": int(TTL.total_seconds())}


@router.post("/status")
async def status(data: TokenIn, session: Session):
    """Sahifa har 2 soniyada so'raydi: waiting → sent (kod yuborildi) | unlinked | expired."""
    row = await session.get(PasswordReset, data.token)
    if not row or row.used or row.expires_at < now():
        return {"state": "expired"}
    if not row.code_hash:
        await poll(session)
        row = await session.get(PasswordReset, data.token, populate_existing=True)
    if row.code_hash:
        return {"state": "sent"}
    if row.telegram_id is not None:
        return {"state": "unlinked", "telegramId": row.telegram_id}
    return {"state": "waiting"}


@router.post("/finish")
async def finish(data: FinishIn, session: Session, request: Request):
    ip = f"reset-ip:{client_ip(request)}"
    throttle.check(ip)
    row = await session.get(PasswordReset, data.token)
    if not row or row.used or row.expires_at < now() or not row.code_hash:
        raise HTTPException(410, "Tiklash so'rovi eskirgan — «Parolni unutdingizmi?» ni qaytadan bosing")
    if row.attempts >= MAX_ATTEMPTS:
        raise HTTPException(429, "Kod ko'p marta noto'g'ri kiritildi — qaytadan boshlang")
    if not hmac.compare_digest(row.code_hash, _hash(row.token, data.code)):
        row.attempts += 1
        left = MAX_ATTEMPTS - row.attempts
        if not left:
            row.used = True
        await session.commit()
        throttle.fail(ip)
        raise HTTPException(
            400, f"Kod noto'g'ri. Yana {left} ta urinish qoldi" if left else "Kod noto'g'ri — qaytadan boshlang"
        )
    if data.password.lower() in WEAK_PASSWORDS:
        raise HTTPException(422, "Bu parol juda oddiy — boshqasini tanlang")
    user = await session.get(User, row.user_id or 0)
    if not user or not user.is_active or user.telegram_id != row.telegram_id:
        raise HTTPException(410, "Hisob topilmadi yoki o'chirilgan")
    if data.password.lower() == user.username.lower():
        raise HTTPException(422, "Parol login bilan bir xil bo'lmasin")
    await _release(session)
    stored = await hash_async(data.password)
    user = await revalidate(session, user)
    row = await session.get(PasswordReset, data.token, populate_existing=True)
    if not row or row.used or row.expires_at < now() or row.user_id != user.id or row.telegram_id != user.telegram_id:
        raise HTTPException(410, "Tiklash so‘rovi eskirgan")
    await session.execute(update(PasswordReset).where(PasswordReset.user_id == user.id).values(used=True))
    user.pin_hash = None
    user.password_hash = stored
    user.credentials_set = True
    user.token_version += 1  # boshqa qurilmalardagi eski sessiyalar yopiladi
    user.last_login_at = now()
    record(session, request, "auth.reset", user.username, {"telegramId": row.telegram_id}, user=user)
    await _close_other_sessions(session, user, None)
    sid = open_session(session, request, user, remember=True, kind="reset")
    await session.commit()
    throttle.success(ip)
    return {**token_out(user, remember=True, sid=sid), "weakPassword": False}
