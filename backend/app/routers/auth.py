"""Kirish: login+parol, kassada tezkor PIN, profil."""

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import Field
from sqlalchemy import func, select

from app import throttle
from app.audit import client_ip, record
from app.db import now
from app.deps import ROLE_LABELS, Me, Session
from app.models import User
from app.schemas import In, iso
from app.security import create_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
TTL = timedelta(hours=14)
_DUMMY = hash_password("apteka-timing-guard")


class LoginIn(In):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class PinIn(In):
    pin: str = Field(min_length=4, max_length=8)


class PasswordIn(In):
    current_password: str
    new_password: str = Field(min_length=6, max_length=200)


class PinSetIn(In):
    password: str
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
        "isActive": u.is_active,
        "createdAt": iso(u.created_at),
        "lastLoginAt": iso(u.last_login_at),
    }


def token_out(u: User) -> dict:
    return {"accessToken": create_token(str(u.id), TTL, typ="user", ver=u.token_version), "user": user_out(u)}


def _wait(seconds: int) -> str:
    return f"Juda ko'p xato urinish. {max(1, (seconds + 59) // 60)} daqiqadan keyin urinib ko'ring"


@router.post("/login")
async def login(data: LoginIn, session: Session, request: Request):
    keys = (f"u:{data.username.lower()}", f"ip:{client_ip(request)}")
    if wait := throttle.locked_for(*keys):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, _wait(wait))
    user = await session.scalar(select(User).where(func.lower(User.username) == data.username.lower()))
    ok = verify_password(data.password, user.password_hash if user else _DUMMY)
    if not user or not ok or not user.is_active:
        left = throttle.fail(*keys)
        msg = (
            _wait(throttle.LOCK)
            if left == 0
            else "Login yoki parol noto'g'ri" + (f". Yana {left} ta urinish" if left <= 2 else "")
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, msg)
    throttle.success(*keys)
    user.last_login_at = now()
    record(session, request, "auth.login", user.username, user=user)
    await session.commit()
    return token_out(user)


@router.post("/pin")
async def pin_login(data: PinIn, session: Session, request: Request):
    """Kassada tezkor almashish: faqat PIN (har bir xodimning PIN kodi turlicha bo'lishi shart)."""
    keys = (f"pin-ip:{client_ip(request)}",)
    if wait := throttle.locked_for(*keys):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, _wait(wait))
    users = await session.scalars(select(User).where(User.is_active.is_(True), User.pin_hash.is_not(None)))
    for user in users:
        if verify_password(data.pin, user.pin_hash):
            throttle.success(*keys)
            user.last_login_at = now()
            record(session, request, "auth.pin", user.username, user=user)
            await session.commit()
            return token_out(user)
    throttle.fail(*keys)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "PIN kod noto'g'ri")


@router.get("/me")
async def me(user: Me):
    return user_out(user)


@router.patch("/me")
async def update_me(data: ProfileIn, user: Me, session: Session):
    if data.full_name is not None:
        user.full_name = data.full_name
    if data.phone is not None:
        user.phone = data.phone
    await session.commit()
    return user_out(user)


@router.post("/me/password")
async def change_password(data: PasswordIn, user: Me, session: Session):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Joriy parol noto'g'ri")
    user.password_hash = hash_password(data.new_password)
    user.token_version += 1
    await session.commit()
    return token_out(user)


@router.post("/me/pin")
async def set_pin(data: PinSetIn, user: Me, session: Session):
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(400, "Parol noto'g'ri")
    await ensure_pin_unique(session, data.pin, user.id)
    user.pin_hash = hash_password(data.pin)
    await session.commit()
    return user_out(user)


async def ensure_pin_unique(session, pin: str, exclude: int | None) -> None:
    others = await session.scalars(select(User).where(User.pin_hash.is_not(None), User.id != (exclude or 0)))
    if any(verify_password(pin, u.pin_hash) for u in others):
        raise HTTPException(409, "Bu PIN band — boshqa PIN tanlang")
