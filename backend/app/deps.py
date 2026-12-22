import hmac
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import throttle
from app.config import get_settings
from app.db import get_session
from app.models import AuthSession, User
from app.security import decode_token, matching

Session = Annotated[AsyncSession, Depends(get_session)]

ROLES = ("owner", "manager", "accountant", "storekeeper", "cashier")
ROLE_LABELS = {
    "owner": "Egasi",
    "manager": "Menejer",
    "accountant": "Buxgalter",
    "storekeeper": "Omborchi",
    "cashier": "Kassir",
}

WRITE = {"POST", "PUT", "PATCH", "DELETE"}
ALL = set(ROLES)
OWNER = {"owner"}
MANAGE = {"owner", "manager"}
FINANCE = {"owner", "manager", "accountant"}
STOCK = {"owner", "manager", "storekeeper"}
SELL = {"owner", "manager", "cashier"}
COSTS = FINANCE | STOCK  # tannarxni ko'radiganlar (foydani — faqat FINANCE)

# (yo'l prefiksi, usullar (None = hammasi), ruxsat etilgan rollar). Birinchi mos qoida ishlaydi.
# Hech bir qoidaga tushmagan manzil YOPIQ: yangi endpoint unutilib, hammaga ochiq qolib ketmaydi.
ROLE_RULES: list[tuple[str, set[str] | None, set[str]]] = [
    ("/api/auth", None, ALL),
    ("/api/print", None, ALL),  # sahifadagi ro'yxatni PDF ga aylantirish (ma'lumot so'rov tanasida keladi)
    ("/api/meta", None, ALL),
    ("/api/staff", None, OWNER),
    ("/api/settings/backup", None, OWNER),
    ("/api/backup", None, OWNER),
    ("/api/documents-pack.zip", None, FINANCE),
    ("/api/documents", WRITE, FINANCE),
    ("/api/documents", None, FINANCE),
    ("/api/settings", WRITE, OWNER),
    ("/api/settings", None, ALL),
    ("/api/audit", None, MANAGE),
    ("/api/accounting/integrity", None, FINANCE),
    ("/api/accounting", None, {"owner", "accountant"}),
    ("/api/taxes", None, {"owner", "accountant"}),
    ("/api/payroll", None, {"owner", "accountant"}),
    ("/api/reports", None, FINANCE),
    ("/api/dashboard", None, ALL),
    ("/api/business/notices", None, ALL),
    ("/api/business/demand", WRITE, SELL | STOCK),
    ("/api/business/inventory", None, COSTS),
    ("/api/business/procurement", WRITE, STOCK),
    ("/api/business/procurement", None, COSTS),
    ("/api/business", None, FINANCE),
    ("/api/pos/scan", {"GET"}, ALL),  # kirim oynasida shtrix-kod skanerlash
    ("/api/pos", None, SELL),
    ("/api/sales", None, SELL | {"accountant"}),
    ("/api/shifts", WRITE, SELL | {"accountant"}),  # buxgalter faqat smena farqini hisobga o'tkazadi (endpoint ichida)
    ("/api/shifts", None, SELL | {"accountant"}),
    ("/api/cash/categories", WRITE, FINANCE),
    ("/api/cash", None, FINANCE | {"cashier"}),  # kassir faqat ruxsat etilgan turlar (endpoint ichida)
    ("/api/purchases", None, STOCK | {"accountant"}),
    ("/api/suppliers", None, STOCK | {"accountant"}),
    ("/api/customers", None, SELL | {"accountant"}),  # chegirma/limit/eski qarz — endpoint ichida cheklangan
    ("/api/writeoffs", WRITE, STOCK),
    ("/api/writeoffs", None, COSTS),
    ("/api/counts", WRITE, STOCK),
    ("/api/counts", None, COSTS),
    ("/api/batches", None, ALL),  # tannarx ustunlari kassirga berilmaydi
    ("/api/stock", None, ALL),
    ("/api/products-export.xlsx", None, COSTS),
    ("/api/products-template.xlsx", None, STOCK),
    ("/api/products", WRITE, STOCK),
    ("/api/products", None, ALL),
    ("/api/categories", WRITE, STOCK),
    ("/api/categories", None, ALL),
]


def allowed(role: str, method: str, path: str) -> bool:
    for prefix, methods, roles in ROLE_RULES:
        if (path == prefix or path.startswith(prefix + "/")) and (methods is None or method in methods):
            return role in roles
    return False


SETUP_PATHS = {"/api/auth/me", "/api/auth/setup"}


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


async def require_user(
    request: Request,
    session: Session,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    request.state.user = None
    # Token faqat sarlavhada: manzil qatoridagi (?token=) token brauzer tarixi va loglarga tushib qolar edi
    token = _bearer(authorization)
    payload = decode_token(token) if token else None
    if not payload or payload.get("typ") != "user" or not str(payload.get("sub", "")).isdigit():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tizimga kiring")
    user = await session.get(User, int(payload["sub"]))
    if not user or not user.is_active or payload.get("ver") != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessiya tugagan, qayta kiring")
    sid = payload.get("sid")
    if sid:
        # Qurilma profildan «chiqarilgan» bo'lsa — token muddati tugamagan bo'lsa ham ishlamaydi
        auth_session = await session.get(AuthSession, str(sid))
        if (
            not auth_session or auth_session.user_id != user.id or auth_session.revoked_at is not None
            or auth_session.ver != user.token_version
        ):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bu qurilmadagi sessiya yopilgan, qayta kiring")
        request.state.auth_session = auth_session
    if payload.get("setup") and request.url.path not in SETUP_PATHS:
        # Telegram orqali birinchi kirish: login va parol yaratilmaguncha panelning boshqa qismlari yopiq
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Avval o'zingizga login va parol yarating")
    if not allowed(user.role, request.method, request.url.path):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"Bu amal sizga ochiq emas (rolingiz: {ROLE_LABELS.get(user.role, user.role)})"
        )
    request.state.user = user
    request.state.token = payload
    return user


Me = Annotated[User, Depends(require_user)]
UserDep = Depends(require_user)


def is_service(token: str | None) -> bool:
    expected = get_settings().service_token
    return bool(token and expected and hmac.compare_digest(token.encode(), expected.encode()))


async def require_service(x_service_token: Annotated[str | None, Header()] = None) -> None:
    if not is_service(x_service_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Xizmat tokeni noto'g'ri")


ServiceDep = Depends(require_service)


async def revalidate(session: AsyncSession, user: User) -> User:
    """Xesh tekshiruvi vaqtida yopilgan yoki o‘zgargan hisobni qabul qilmaymiz."""
    previous = (user.token_version, user.password_hash, user.pin_hash, user.username, user.role, user.telegram_id)
    fresh = await session.get(User, user.id, populate_existing=True)
    if not fresh or not fresh.is_active or previous != (
        fresh.token_version, fresh.password_hash, fresh.pin_hash, fresh.username, fresh.role, fresh.telegram_id
    ):
        raise HTTPException(401, "Hisob ma’lumotlari o‘zgardi. Qayta kiring")
    return fresh


async def approver(session: AsyncSession, me: User, pin: str | None, why: str) -> User:
    """Kassir uchun cheklangan amal: o'zi menejer/ega bo'lsa — o'zi; aks holda ega/menejer PIN kodi kerak.

    Hujjat (chek) yuklanishidan OLDIN chaqiriladi: PIN tekshirilayotganda baza qulfi bo'shatiladi.
    """
    if me.role in MANAGE:
        return me
    if not pin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{why}: ega yoki menejer PIN kodi kerak")
    mine, everyone = f"ok:{me.id}", "ok-all:"
    throttle.check(mine, everyone)
    users = list(
        await session.scalars(
            select(User).where(User.is_active.is_(True), User.role.in_(MANAGE), User.pin_hash.is_not(None))
        )
    )
    await session.commit()
    for user, ok in zip(users, await matching(pin, [u.pin_hash for u in users]), strict=True):
        if ok:
            await revalidate(session, me)
            await revalidate(session, user)
            throttle.success(mine)
            return user
    throttle.fail(mine, everyone)
    raise HTTPException(status.HTTP_403_FORBIDDEN, "PIN kod noto'g'ri")
