"""Kirish: login+parol, kassada tezkor PIN, profil."""

import re
import secrets
import time
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import Field
from sqlalchemy import func, select, update

from app import throttle
from app.audit import client_ip, record
from app.config import WEAK_PASSWORDS, get_settings
from app.db import SQLITE, now, read_only
from app.deps import MANAGE, ROLE_LABELS, Me, Session, revalidate
from app.models import AuthSession, User
from app.schemas import In, iso
from app.security import create_token, dummy_hash, hash_async, needs_rehash, verify_async

router = APIRouter(prefix="/api/auth", tags=["auth"])
TTL = timedelta(hours=14)  # kassadagi PIN almashuvi: bir smena
REMEMBER_TTL = timedelta(days=30)  # login/parol va Telegram: qurilma eslab qoladi, faol foydalanishda o'zi uzayadi
REFRESH_AFTER = timedelta(hours=12)
MAX_SESSION = timedelta(
    days=90
)  # sirpanuvchi sessiya ham cheksiz emas: 90 kundan keyin parol/Telegram bilan qayta kirish
SETUP_TTL = timedelta(minutes=30)  # Telegram orqali birinchi kirish: faqat login va parol yaratish uchun
MIN_PASSWORD = 8


class LoginIn(In):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)
    remember: bool = True


class PinIn(In):
    username: str = Field(min_length=1, max_length=60)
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
        "mustChangePassword": is_default_password(u),
        "isActive": u.is_active,
        "createdAt": iso(u.created_at),
        "lastLoginAt": iso(u.last_login_at),
    }


def _device(request: Request) -> str:
    """User-Agent'dan qisqa nom: «Chrome · Windows», «Ubox POS ilovasi · Windows», «Telegram · Android»."""
    ua = request.headers.get("user-agent", "")
    app = next(
        (
            name
            for key, name in (
                ("Electron", "Ubox POS ilovasi"),
                ("Telegram", "Telegram"),
                ("Edg/", "Edge"),
                ("OPR/", "Opera"),
                ("YaBrowser", "Yandex"),
                ("Firefox", "Firefox"),
                ("Chrome", "Chrome"),
                ("Safari", "Safari"),
            )
            if key in ua
        ),
        "Brauzer",
    )
    system = next(
        (
            name
            for key, name in (
                ("Android", "Android"),
                ("iPhone", "iPhone"),
                ("iPad", "iPad"),
                ("Windows", "Windows"),
                ("Mac OS", "macOS"),
                ("Linux", "Linux"),
            )
            if key in ua
        ),
        "",
    )
    return re.sub(r"\s+", " ", f"{app} · {system}" if system else app)[:160]


def open_session(session, request: Request, user: User, *, remember: bool, kind: str) -> str:
    """Yangi kirish sessiyasi (qurilma) — chaqiruvchi commit qiladi."""
    sid = secrets.token_hex(16)
    session.add(
        AuthSession(
            id=sid,
            user_id=user.id,
            ip=(client_ip(request) or "")[:64],
            device=_device(request),
            kind=kind,
            remember=bool(remember),
            ver=user.token_version,
        )
    )
    return sid


async def prune_sessions(session) -> int:
    """Eskirgan sessiya yozuvlari o'chiriladi: yopilganiga 30 kun yoki oxirgi faollikdan 100 kun o'tgan."""
    from sqlalchemy import delete, or_

    cut = now()
    res = await session.execute(
        delete(AuthSession).where(
            or_(
                AuthSession.revoked_at < cut - timedelta(days=30),
                AuthSession.last_seen_at < cut - MAX_SESSION - timedelta(days=10),
            )
        )
    )
    return res.rowcount or 0


def current_sid(request: Request) -> str | None:
    payload = getattr(request.state, "token", None) or {}
    return str(payload["sid"]) if payload.get("sid") else None


def token_out(
    u: User, remember: bool = False, *, setup: bool = False, since: int | None = None, sid: str | None = None
) -> dict:
    """Kirish tokeni. «Eslab qolish» (rem) — 30 kun, aks holda bir smena (14 soat).

    ``setup`` — Telegram orqali birinchi kirish: token 30 daqiqalik va faqat login/parol yaratishga ruxsat beradi
    (deps.require_user boshqa so'rovlarni rad etadi), panel shundan keyin ochiladi.
    """
    if setup:
        extra = {"sid": sid} if sid else {}
        token = create_token(
            str(u.id), SETUP_TTL, typ="user", ver=u.token_version, setup=True, rem=remember, iat=int(now_ts()), **extra
        )
        return {
            "accessToken": token,
            "user": user_out(u),
            "expiresIn": int(SETUP_TTL.total_seconds()),
            "setupRequired": True,
        }
    ttl = REMEMBER_TTL if remember else TTL
    issued = int(now_ts())
    if since:
        ttl = min(ttl, timedelta(seconds=max(0, since + int(MAX_SESSION.total_seconds()) - issued)))
    extra = {"sid": sid} if sid else {}
    token = create_token(
        str(u.id), ttl, typ="user", ver=u.token_version, rem=bool(remember), iat=issued, auth=since or issued, **extra
    )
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
    user = await revalidate(session, user)
    if stored:
        user.password_hash = stored
    user.last_login_at = now()
    record(session, request, "auth.login", user.username, user=user)
    sid = open_session(session, request, user, remember=data.remember, kind="password")
    await session.commit()
    weak = data.password.lower() in WEAK_PASSWORDS or len(data.password) < MIN_PASSWORD or is_default_password(user)
    return {**token_out(user, data.remember, sid=sid), "weakPassword": weak}


def is_default_password(user: User) -> bool:
    """Ega hali o'rnatuvchidagi standart parol bilan (ADMIN_PASSWORD_HASH — hamma nusxada bir xil)."""
    default = get_settings().admin_password_hash
    return bool(default) and user.role == "owner" and user.password_hash == default


@router.post("/pin")
async def pin_login(data: PinIn, session: Session, request: Request):
    """Kassada tezkor almashish: login + PIN. PIN faqat o'z egasi uchun tekshiriladi — boshqa xodimning PIN
    kodini topib bo'lmaydi va bitta odamning xatosi butun aptekani bloklamaydi."""
    name, ip = data.username.lower(), client_ip(request)
    keys = (f"pin-ui:{name}|{ip}", f"pin-ip:{ip}", f"pin-u:{name}")
    throttle.check(*keys)
    await _start(session)
    user = await session.scalar(select(User).where(func.lower(User.username) == name))
    await _release(session)
    stored = user.pin_hash if user and user.pin_hash and user.is_active else None
    ok = await verify_async(data.pin, stored or dummy_hash())
    if not stored or not ok:
        left = throttle.fail(*keys)
        msg = (
            throttle.message(throttle.locked_for(*keys))
            if left == 0
            else "Login yoki PIN noto'g'ri" + (f". Yana {left} ta urinish" if left <= 2 else "")
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, msg)
    throttle.success(*keys)
    user = await revalidate(session, user)
    user.last_login_at = now()
    record(session, request, "auth.pin", user.username, user=user)
    sid = open_session(session, request, user, remember=False, kind="pin")
    await session.commit()
    return token_out(user, sid=sid)


@router.get("/me")
async def me(user: Me, request: Request, session: Session):
    payload = getattr(request.state, "token", None) or {}
    current = getattr(request.state, "auth_session", None)
    out = {**user_out(user), "setupRequired": bool(payload.get("setup"))}
    if current is not None and now() - current.last_seen_at > timedelta(minutes=10):
        # GET o'qish tranzaksiyasida (yozish qulfisiz) boshlangan: avval uni yopamiz, keyin alohida yozamiz —
        # aks holda WAL'da parallel sotuv bo'lsa SQLITE_BUSY bo'lishi mumkin. Yozilmasa ham muhim emas.
        sid = current.id
        await session.commit()
        try:
            await session.execute(update(AuthSession).where(AuthSession.id == sid).values(last_seen_at=now()))
            await session.commit()
        except Exception:  # noqa: BLE001 - «oxirgi faollik» shart emas
            await session.rollback()
    return out


@router.get("/sessions")
async def sessions(user: Me, session: Session, request: Request):
    """Mening faol kirishlarim (qurilmalar): eng oxirgi faoli birinchi."""
    since = now() - MAX_SESSION
    rows = await session.scalars(
        select(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
            AuthSession.ver == user.token_version,
            AuthSession.created_at > since,
        )
        .order_by(AuthSession.last_seen_at.desc())
    )
    me_sid = current_sid(request)
    kinds = {"password": "Login va parol", "pin": "PIN (kassa)", "telegram": "Telegram", "reset": "Parol tiklash"}
    return [
        {
            "id": s.id,
            "device": s.device or "Noma'lum qurilma",
            "ip": s.ip,
            "kind": kinds.get(s.kind, s.kind),
            "createdAt": s.created_at.isoformat(),
            "lastSeenAt": s.last_seen_at.isoformat(),
            "remember": s.remember,
            "current": s.id == me_sid,
        }
        for s in rows
        # Eslab qolinmagan (14 soatlik) sessiya o'z muddatida tugaydi
        if s.remember or now() - s.created_at < TTL
    ]


@router.delete("/sessions/{sid}", status_code=204)
async def revoke_session(sid: str, user: Me, session: Session, request: Request):
    s = await session.get(AuthSession, sid[:32])
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Sessiya topilmadi")
    if s.revoked_at is None:
        s.revoked_at = now()
        record(session, request, "profile.session-revoke", user.username, {"device": s.device, "ip": s.ip})
        await session.commit()


@router.post("/logout", status_code=204)
async def logout(user: Me, session: Session, request: Request):
    """Shu qurilmadan chiqish: token serverda ham bekor bo'ladi (nusxa olingan bo'lsa ham ishlamaydi)."""
    current = getattr(request.state, "auth_session", None)
    if current is not None and current.revoked_at is None:
        current.revoked_at = now()
        await session.commit()


@router.post("/setup")
async def setup_credentials(data: SetupIn, user: Me, session: Session, request: Request):
    """Telegram orqali birinchi kirgan foydalanuvchi o'z login va parolini yaratadi — keyin ikkala usulda kiradi."""
    payload = getattr(request.state, "token", None) or {}
    if user.credentials_set or not payload.get("setup"):
        raise HTTPException(409, "Login va parol allaqachon yaratilgan — Sozlamalar → Profil'da almashtiring")
    if data.password.lower() in WEAK_PASSWORDS:
        raise HTTPException(422, "Bu parol juda oddiy — boshqasini tanlang")
    if data.password.lower() == data.username.lower():
        raise HTTPException(422, "Parol login bilan bir xil bo'lmasin")
    taken = select(User.id).where(func.lower(User.username) == data.username.lower(), User.id != user.id)
    if await session.scalar(taken):
        raise HTTPException(409, "Bu login band — boshqasini tanlang")
    await _release(session)
    default = get_settings().admin_password_hash
    if default and await verify_async(data.password, default):
        raise HTTPException(422, "Standart parolni tanlamang")
    stored = await hash_async(data.password)
    user = await revalidate(session, user)
    if await session.scalar(taken):
        raise HTTPException(409, "Bu login band")
    old = user.username
    user.username = data.username
    user.password_hash = stored
    user.credentials_set = True
    user.token_version += 1  # 30 daqiqalik «birinchi kirish» tokeni endi ishlamaydi
    record(session, request, "profile.setup", user.username, {"oldUsername": old}, user=user)
    remember = bool(payload.get("rem"))
    sid = open_session(session, request, user, remember=remember, kind="telegram")
    await session.commit()
    return token_out(user, remember=remember, sid=sid)


@router.post("/refresh")
async def refresh(user: Me, request: Request, session: Session):
    """Faol foydalanuvchining tokenini uzaytiradi (sirpanuvchi sessiya): «eslab qolingan» qurilma chiqib ketmaydi.

    Parol almashsa yoki xodim o'chirilsa (token_version), eski token bu yerga ham o'tolmaydi.
    """
    payload = getattr(request.state, "token", None) or {}
    remember = bool(payload.get("rem"))
    issued = float(payload.get("iat") or 0)
    since = int(payload.get("auth") or issued)
    if not remember or now_ts() - issued < REFRESH_AFTER.total_seconds():
        return {"refreshed": False}
    if now_ts() - since >= MAX_SESSION.total_seconds():
        return {"refreshed": False}  # token o'z muddatida tugaydi — keyin qayta kirish
    current = getattr(request.state, "auth_session", None)
    if current is not None:
        current.last_seen_at = now()
        await session.commit()
    return {**token_out(user, True, since=since, sid=current_sid(request)), "refreshed": True}


@router.post("/logout-others")
async def logout_others(user: Me, session: Session, request: Request):
    """Boshqa barcha qurilmalardagi sessiyalarni yopadi (yo'qolgan telefon, eski kompyuter). Shu qurilma qoladi."""
    payload = getattr(request.state, "token", None) or {}
    user = await revalidate(session, user)
    user.token_version += 1
    await _close_other_sessions(session, user, current_sid(request))
    record(session, request, "profile.logout-others", user.username, user=user)
    await session.commit()
    return token_out(user, remember=bool(payload.get("rem")), sid=current_sid(request))


async def _close_other_sessions(session, user: User, keep: str | None) -> None:
    """Boshqa qurilmalar yopiladi, shu qurilma yangi token_version bilan davom etadi."""
    for s in await session.scalars(
        select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
    ):
        if s.id == keep:
            s.ver = user.token_version
        else:
            s.revoked_at = now()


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
    if data.new_password.lower() == user.username.lower() or data.new_password == data.current_password:
        raise HTTPException(422, "Yangi parol login yoki joriy parol bilan bir xil bo‘lmasin")
    if data.new_password.lower() in WEAK_PASSWORDS:
        raise HTTPException(422, "Bu parol juda oddiy — boshqasini tanlang")
    default = get_settings().admin_password_hash
    if default and await verify_async(data.new_password, default):
        raise HTTPException(422, "Bu standart parol — hamma o'rnatuvchida bir xil. Boshqasini tanlang")
    stored = await hash_async(data.new_password)
    user = await revalidate(session, user)
    user.password_hash = stored
    user.credentials_set = True
    user.token_version += 1
    await _close_other_sessions(session, user, current_sid(request))
    record(session, request, "profile.password", user.username)
    await session.commit()
    # Shu qurilmadagi sessiya turi saqlanadi: «eslab qolingan» bo'lsa — yana 30 kunlik token
    return token_out(
        user, remember=bool((getattr(request.state, "token", None) or {}).get("rem")), sid=current_sid(request)
    )


@router.post("/me/username")
async def change_username(data: UsernameIn, user: Me, session: Session, request: Request):
    await _check_own_password(session, user, data.password, "Parol noto'g'ri")
    taken = select(User.id).where(func.lower(User.username) == data.username.lower(), User.id != user.id)
    if await session.scalar(taken):
        raise HTTPException(409, "Bu login band — boshqasini tanlang")
    user = await revalidate(session, user)
    old, user.username = user.username, data.username
    record(session, request, "profile.username", data.username, {"oldUsername": old}, user=user)
    await session.commit()
    return user_out(user)


@router.post("/me/pin")
async def set_pin(data: PinSetIn, user: Me, session: Session, request: Request):
    await _check_own_password(session, user, data.password, "Parol noto'g'ri")
    check_pin(data.pin, user.role)
    stored = await hash_async(data.pin)
    user = await revalidate(session, user)
    user.pin_hash = stored
    await session.execute(
        update(AuthSession).where(
            AuthSession.user_id == user.id, AuthSession.kind == "pin", AuthSession.id != current_sid(request),
            AuthSession.revoked_at.is_(None),
        ).values(revoked_at=now())
    )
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
