import hmac
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import User
from app.security import decode_token, verify_password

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
OWNER = {"owner"}
MANAGE = {"owner", "manager"}
FINANCE = {"owner", "manager", "accountant"}
STOCK = {"owner", "manager", "storekeeper"}
SELL = {"owner", "manager", "cashier"}

# (yo'l prefiksi, usullar (None = hammasi), ruxsat etilgan rollar). Birinchi mos qoida ishlaydi.
ROLE_RULES: list[tuple[str, set[str] | None, set[str]]] = [
    ("/api/staff", None, OWNER),
    ("/api/settings/backup", None, OWNER),
    ("/api/settings", WRITE, OWNER),
    ("/api/cash/categories", WRITE, FINANCE),
    ("/api/audit", None, MANAGE),
    ("/api/accounting/integrity", None, FINANCE),
    ("/api/accounting", None, {"owner", "accountant"}),
    ("/api/taxes", None, {"owner", "accountant"}),
    ("/api/payroll", None, {"owner", "accountant"}),
    ("/api/reports", None, FINANCE),
    ("/api/dashboard", None, FINANCE | {"storekeeper", "cashier"}),
    ("/api/pos/scan", {"GET"}, SELL | STOCK | {"accountant"}),  # kirim oynasida shtrix-kod skanerlash
    ("/api/pos", None, SELL),
    ("/api/shifts", WRITE, SELL),
    ("/api/cash", WRITE, FINANCE | {"cashier"}),  # kassir faqat ruxsat etilgan turlar (endpoint ichida)
    ("/api/cash", None, FINANCE | {"cashier"}),
    ("/api/purchases", WRITE, STOCK | {"accountant"}),
    ("/api/writeoffs", WRITE, STOCK),
    ("/api/counts", WRITE, STOCK),
    ("/api/products", WRITE, STOCK),
    ("/api/categories", WRITE, STOCK),
    ("/api/suppliers", WRITE, STOCK | {"accountant"}),
    ("/api/suppliers", None, STOCK | {"accountant"}),
    ("/api/purchases", None, STOCK | {"accountant"}),
]


def allowed(role: str, method: str, path: str) -> bool:
    for prefix, methods, roles in ROLE_RULES:
        if (path == prefix or path.startswith(prefix + "/")) and (methods is None or method in methods):
            return role in roles
    return True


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
    token = _bearer(authorization) or request.query_params.get("token")
    payload = decode_token(token) if token else None
    if not payload or payload.get("typ") != "user":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tizimga kiring")
    user = await session.get(User, int(payload["sub"]))
    if not user or not user.is_active or int(payload.get("ver", 0)) != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessiya tugagan, qayta kiring")
    if not allowed(user.role, request.method, request.url.path):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"Bu amal uchun ruxsat yo'q (rolingiz: {ROLE_LABELS.get(user.role, user.role)})"
        )
    request.state.user = user
    return user


Me = Annotated[User, Depends(require_user)]
UserDep = Depends(require_user)


def is_service(token: str | None) -> bool:
    expected = get_settings().service_token
    return bool(token and expected and hmac.compare_digest(token, expected))


async def require_service(x_service_token: Annotated[str | None, Header()] = None) -> None:
    if not is_service(x_service_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Xizmat tokeni noto'g'ri")


ServiceDep = Depends(require_service)


async def approver(session: AsyncSession, me: User, pin: str | None, why: str) -> User:
    """Kassir uchun cheklangan amal: o'zi menejer/ega bo'lsa — o'zi; aks holda ega/menejer PIN kodi kerak."""
    if me.role in MANAGE:
        return me
    if not pin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{why}: ega yoki menejer PIN kodi kerak")
    users = await session.scalars(
        select(User).where(User.is_active.is_(True), User.role.in_(MANAGE), User.pin_hash.is_not(None))
    )
    for u in users:
        if verify_password(pin, u.pin_hash):
            return u
    raise HTTPException(status.HTTP_403_FORBIDDEN, "PIN kod noto'g'ri")
