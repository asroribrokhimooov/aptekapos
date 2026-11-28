"""Kirish: login+parol, kassada tezkor PIN, profil."""

import time
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import Field
from sqlalchemy import func, select

from app import throttle
from app.audit import client_ip, record
from app.config import WEAK_PASSWORDS
from app.db import SQLITE, now, read_only
from app.deps import MANAGE, ROLE_LABELS, Me, Session
from app.models import User
from app.schemas import In, iso
from app.security import create_token, dummy_hash, hash_async, matching, needs_rehash, verify_async

router = APIRouter(prefix="/api/auth", tags=["auth"])
TTL = timedelta(hours=14)  # kassadagi PIN almashuvi: bir smena
REMEMBER_TTL = timedelta(days=30)  # login/parol va Telegram: qurilma eslab qoladi, faol foydalanishda o'zi uzayadi
REFRESH_AFTER = timedelta(hours=12)
SETUP_TTL = timedelta(minutes=30)  # Telegram orqali birinchi kirish: faqat login va parol yaratish uchun
MIN_PASSWORD = 8


class LoginIn(In):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)
    remember: bool = True


class PinIn(In):
    pin: str = Field(min_length=4, max_length=8)


class PasswordIn(In):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=MIN_PASSWORD, max_length=200)


USERNAME = r"^[A-Za-z0-9_.-]+$"


class SetupIn(In):
    username: str = Field(min_length=3, max_length=60, pattern=USERNAME)
    password: str = Field(min_length=MIN_PASSWORD, max_length=200)


class UsernameIn(In):
    password: str = Field(max_length=200)
    username: str = Field(min_length=3, max_length=60, pattern=USERNAME)


class PinSetIn(In):
    password: str = Field(max_length=200)
    pin: str = Field(pattern=r"^\d{4,8}$")


class ProfileIn(In):
    full_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=30)


def user_out(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "fullName": u.full_name,
        "role": u.role,
        "roleLabel": ROLE_LABELS.get(u.role, u.role),
        "phone": u.phone,
        "telegramId": u.telegram_id,
        "notify": u.notify,
        "hasPin": bool(u.pin_hash),
        "credentialsSet": bool(u.credentials_set),
        "isActive": u.is_active,
        "createdAt": iso(u.created_at),
        "lastLoginAt": iso(u.last_login_at),
    }


def token_out(u: User, remember: bool = False, *, setup: bool = False) -> dict:
    """Kirish tokeni. «Eslab qolish» (rem) — 30 kun, aks holda bir smena (14 soat).

    ``setup`` — Telegram orqali birinchi kirish: token 30 daqiqalik va faqat login/parol yaratishga ruxsat beradi
    (deps.require_user boshqa so'rovlarni rad etadi), panel shundan keyin ochiladi.
    """
    if setup:
        token = create_token(str(u.id), SETUP_TTL, typ="user", ver=u.token_version, setup=True, iat=int(now_ts()))
        return {
            "accessToken": token,
            "user": user_out(u),
            "expiresIn": int(SETUP_TTL.total_seconds()),
            "setupRequired": True,
        }
    ttl = REMEMBER_TTL if remember else TTL
    token = create_token(str(u.id), ttl, typ="user", ver=u.token_version, rem=bool(remember), iat=int(now_ts()))
    return {"accessToken": token, "user": user_out(u), "expiresIn": int(ttl.total_seconds()), "setupRequired": False}


def now_ts() -> float:
    return time.time()


async def _release(session) -> None:
    """Parol/PIN tekshiruvi (~0.3 s) davomida baza qulfi ushlab turilmaydi."""
    await session.commit()


async def _start(session) -> None:
    """Kirish so'rovi avval faqat o'qiydi: xato parol bilan urinishlar kassaning yozish navbatiga tushmaydi."""
    if SQLITE:
        await read_only(session)


@router.post("/login")
async def login(data: LoginIn, session: Session, request: Request):
    name, ip = data.username.lower(), client_ip(request)
    keys = (f"ui:{name}|{ip}", f"ip:{ip}", f"u:{name}")
    throttle.check(*keys)
    await _start(session)
    user = await session.scalar(select(User).where(func.lower(User.username) == name))
    await _release(session)
    ok = await verify_async(data.password, user.password_hash if user else dummy_hash())
    if not user or not ok or not user.is_active:
        left = throttle.fail(*keys)
        msg = (
            throttle.message(throttle.locked_for(*keys))
            if left == 0
            else "Login yoki parol noto'g'ri" + (f". Yana {left} ta urinish" if left <= 2 else "")
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, msg)
    throttle.success(*keys)
    stored = await hash_async(data.password) if needs_rehash(user.password_hash) else None
    user = await session.get(User, user.id, populate_existing=True)
    if stored:
        user.password_hash = stored
    user.last_login_at = now()
    record(session, request, "auth.login", user.username, user=user)
    await session.commit()
    weak = data.password.lower() in WEAK_PASSWORDS or len(data.password) < MIN_PASSWORD
    return {**token_out(user, data.remember), "weakPassword": weak}


async def _pin_holders(session, exclude: int | None = None) -> list[User]:
    return list(
        await session.scalars(
            select(User).where(User.is_active.is_(True), User.pin_hash.is_not(None), User.id != (exclude or 0))
        )
    )


@router.post("/pin")
async def pin_login(data: PinIn, session: Session, request: Request):
    """Kassada tezkor almashish: faqat PIN (har bir xodimning PIN kodi turlicha bo'lishi shart)."""
    keys = (f"pin-ip:{client_ip(request)}", "pin:")
    throttle.check(*keys)
    await _start(session)
    users = await _pin_holders(session)
    await _release(session)
    hits = await matching(data.pin, [u.pin_hash for u in users])
    found = next((u for u, ok in zip(users, hits, strict=True) if ok), None)
    if not found:
        throttle.fail(*keys)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "PIN kod noto'g'ri")
    throttle.success(*keys)
    user = await session.get(User, found.id, populate_existing=True)
    user.last_login_at = now()
    record(session, request, "auth.pin", user.username, user=user)
    await session.commit()
    return token_out(user)


@router.get("/me")
async def me(user: Me, request: Request):
    payload = getattr(request.state, "token", None) or {}
    return {**user_out(user), "setupRequired": bool(payload.get("setup"))}


@router.post("/setup")
async def setup_credentials(data: SetupIn, user: Me, session: Session, request: Request):
    """Telegram orqali birinchi kirgan foydalanuvchi o'z login va parolini yaratadi — keyin ikkala usulda kiradi."""
    payload = getattr(request.state, "token", None) or {}
    if user.credentials_set and not payload.get("setup"):
        raise HTTPException(409, "Login va parol allaqachon yaratilgan — Sozlamalar → Profil'da almashtiring")
    if data.password.lower() in WEAK_PASSWORDS:
        raise HTTPException(422, "Bu parol juda oddiy — boshqasini tanlang")
    if data.password.lower() == data.username.lower():
        raise HTTPException(422, "Parol login bilan bir xil bo'lmasin")
    taken = select(User.id).where(func.lower(User.username) == data.username.lower(), User.id != user.id)
    if await session.scalar(taken):
        raise HTTPException(409, "Bu login band — boshqasini tanlang")
    await _release(session)
    stored = await hash_async(data.password)
    user = await session.get(User, user.id, populate_existing=True)
    old = user.username
    user.username = data.username
    user.password_hash = stored
    user.credentials_set = True
    user.token_version += 1  # 30 daqiqalik «birinchi kirish» tokeni endi ishlamaydi
    record(session, request, "profile.setup", user.username, {"oldUsername": old}, user=user)
    await session.commit()
    return token_out(user, remember=True)


@router.post("/refresh")
async def refresh(user: Me, request: Request):
    """Faol foydalanuvchining tokenini uzaytiradi (sirpanuvchi sessiya): «eslab qolingan» qurilma chiqib ketmaydi.

    Parol almashsa yoki xodim o'chirilsa (token_version), eski token bu yerga ham o'tolmaydi.
    """
    payload = getattr(request.state, "token", None) or {}
    remember = bool(payload.get("rem"))
    issued = float(payload.get("iat") or 0)
    if not remember or now_ts() - issued < REFRESH_AFTER.total_seconds():
        return {"refreshed": False}
    return {**token_out(user, True), "refreshed": True}


@router.patch("/me")
async def update_me(data: ProfileIn, user: Me, session: Session):
    if data.full_name is not None:
        user.full_name = data.full_name
    if data.phone is not None:
        user.phone = data.phone
    await session.commit()
    return user_out(user)


async def _check_own_password(session, user: User, password: str, error: str) -> None:
    key = f"pw:{user.id}"
    throttle.check(key)
    await _release(session)
    if not await verify_async(password, user.password_hash):
        throttle.fail(key)
        raise HTTPException(400, error)
    throttle.success(key)


@router.post("/me/password")
async def change_password(data: PasswordIn, user: Me, session: Session, request: Request):
    await _check_own_password(session, user, data.current_password, "Joriy parol noto'g'ri")
    if data.new_password.lower() in WEAK_PASSWORDS:
        raise HTTPException(422, "Bu parol juda oddiy — boshqasini tanlang")
    stored = await hash_async(data.new_password)
    user = await session.get(User, user.id, populate_existing=True)
    user.password_hash = stored
    user.credentials_set = True
    user.token_version += 1
    record(session, request, "profile.password", user.username)
    await session.commit()
    # Shu qurilmadagi sessiya turi saqlanadi: «eslab qolingan» bo'lsa — yana 30 kunlik token
    return token_out(user, remember=bool((getattr(request.state, "token", None) or {}).get("rem")))


@router.post("/me/username")
async def change_username(data: UsernameIn, user: Me, session: Session, request: Request):
    await _check_own_password(session, user, data.password, "Parol noto'g'ri")
    taken = select(User.id).where(func.lower(User.username) == data.username.lower(), User.id != user.id)
    if await session.scalar(taken):
        raise HTTPException(409, "Bu login band — boshqasini tanlang")
    user = await session.get(User, user.id, populate_existing=True)
    old, user.username = user.username, data.username
    record(session, request, "profile.username", data.username, {"oldUsername": old}, user=user)
    await session.commit()
    return user_out(user)


@router.post("/me/pin")
async def set_pin(data: PinSetIn, user: Me, session: Session, request: Request):
    await _check_own_password(session, user, data.password, "Parol noto'g'ri")
    check_pin(data.pin, user.role)
    await ensure_pin_unique(session, data.pin, user.id)
    stored = await hash_async(data.pin)
    user = await session.get(User, user.id, populate_existing=True)
    user.pin_hash = stored
    record(session, request, "profile.pin", user.username)
    await session.commit()
    return user_out(user)


def check_pin(pin: str, role: str) -> None:
    """Ega/menejer PIN kodi chegirma va qaytarishni tasdiqlaydi — 0000, 1234 kabi oson topiladigani bo'lmasin."""
    if role not in MANAGE:
        return
    steps = {int(b) - int(a) for a, b in zip(pin, pin[1:], strict=False)}
    if steps <= {0} or steps <= {1} or steps <= {-1}:
        raise HTTPException(422, "Bu PIN juda oddiy (1111, 1234 kabi) — boshqa PIN tanlang")


async def ensure_pin_unique(session, pin: str, exclude: int | None) -> None:
    """PIN boshqa xodimda yo'qligini tekshiradi. Nofaol xodimlar ham hisobga olinadi (qayta yoqilishi mumkin)."""
    others = list(await session.scalars(select(User).where(User.pin_hash.is_not(None), User.id != (exclude or 0))))
    await _release(session)
    if any(await matching(pin, [u.pin_hash for u in others])):
        raise HTTPException(409, "Bu PIN band — boshqa PIN tanlang")
