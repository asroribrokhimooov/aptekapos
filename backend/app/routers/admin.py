"""Xodimlar (foydalanuvchilar), sozlamalar, jurnal, zaxira nusxa."""

import secrets
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import func, or_, select

from app import backup as backup_mod
from app import store
from app.audit import ACTION_LABELS, record
from app.config import WEAK_PASSWORDS
from app.db import search
from app.deps import ROLE_LABELS, ROLES, Me, Session, UserDep, revalidate
from app.ledger import ACCOUNTS
from app.models import AuditLog, User
from app.routers.auth import MIN_PASSWORD, check_pin, user_out
from app.schemas import In, iso, period
from app.security import hash_async

router = APIRouter(prefix="/api", tags=["admin"], dependencies=[UserDep])


Role = Literal["owner", "manager", "accountant", "storekeeper", "cashier"]
TelegramId = Annotated[int, Field(gt=0, le=2**52)]


class StaffIn(In):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str | None = Field(default=None, min_length=MIN_PASSWORD, max_length=200)
    full_name: str = Field(default="", max_length=120)
    role: Role = "cashier"
    phone: str = Field(default="", max_length=30)
    pin: str | None = Field(default=None, pattern=r"^\d{4,8}$")
    telegram_id: TelegramId | None = None


class StaffPatch(In):
    full_name: str | None = Field(default=None, max_length=120)
    role: Role | None = None
    phone: str | None = Field(default=None, max_length=30)
    password: str | None = Field(default=None, min_length=MIN_PASSWORD, max_length=200)
    pin: str | None = Field(default=None, pattern=r"^(\d{4,8})?$")
    telegram_id: TelegramId | None = None
    clear_telegram: bool = False
    notify: bool | None = None
    is_active: bool | None = None


def _check_password(password: str | None) -> None:
    if password and password.lower() in WEAK_PASSWORDS:
        raise HTTPException(422, "Bu parol juda oddiy — boshqasini tanlang")


async def _check_telegram(session, telegram_id: int | None, exclude: int = 0) -> None:
    """Bitta Telegram akkaunt — bitta xodim: aks holda bot kimning huquqi bilan javob berishini bilmaydi."""
    if telegram_id and await session.scalar(
        select(User.id).where(User.telegram_id == telegram_id, User.id != exclude, User.is_active.is_(True))
    ):
        raise HTTPException(409, "Bu Telegram ID boshqa xodimga biriktirilgan")


async def _owners_left(session, exclude: int) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role == "owner", User.is_active.is_(True), User.id != exclude)
        )
        or 0
    )


@router.get("/meta")
async def meta():
    return {
        "roles": [{"value": r, "label": ROLE_LABELS[r]} for r in ROLES],
        "accounts": [{"code": c, "name": n, "type": t} for c, (n, t) in ACCOUNTS.items()],
        "actions": ACTION_LABELS,
    }


@router.get("/staff")
async def staff_list(session: Session):
    return [user_out(u) for u in await session.scalars(select(User).order_by(User.is_active.desc(), User.id))]


@router.post("/staff", status_code=201)
async def staff_create(data: StaffIn, session: Session, request: Request):
    if not data.password:
        if not data.telegram_id or data.pin:
            raise HTTPException(422, "Avval Telegram ID kiriting. PIN kodni ro‘yxatdan o‘tgach belgilang")
        from app.routers.telegram_auth import credentials

        if not all(await credentials(session)):
            raise HTTPException(409, "Avval Sozlamalarda Telegram orqali kirishni ulang")
    _check_password(data.password)
    if data.password and data.password.lower() == data.username.lower():
        raise HTTPException(422, "Parol login bilan bir xil bo‘lmasin")
    if data.pin:
        check_pin(data.pin, data.role)
    await session.commit()  # xeshlash paytida baza qulfi bo'sh
    password_hash = await hash_async(data.password or secrets.token_urlsafe(48))
    pin_hash = await hash_async(data.pin) if data.pin else None
    await revalidate(session, request.state.user)
    if await session.scalar(select(User.id).where(func.lower(User.username) == data.username.lower())):
        raise HTTPException(409, "Bu login band")
    await _check_telegram(session, data.telegram_id)
    user = User(
        username=data.username,
        password_hash=password_hash,
        full_name=data.full_name,
        role=data.role,
        phone=data.phone,
        pin_hash=pin_hash,
        telegram_id=data.telegram_id,
    )
    session.add(user)
    await session.flush()
    record(session, request, "staff.create", user.username, {"role": user.role})
    await session.commit()
    return user_out(user)


@router.patch("/staff/{user_id}")
async def staff_update(user_id: int, data: StaffPatch, session: Session, request: Request, me: Me):
    user = await session.get(User, user_id)
    if not user:
        raise HTTPException(404, "Xodim topilmadi")
    _check_password(data.password)
    if data.pin:
        check_pin(data.pin, data.role or user.role)
    await session.commit()  # xeshlash paytida baza qulfi bo'sh
    password_hash = await hash_async(data.password) if data.password else None
    pin_hash = await hash_async(data.pin) if data.pin else None
    await revalidate(session, request.state.user)
    user = await session.get(User, user_id, populate_existing=True)
    if data.password and data.password.lower() == user.username.lower():
        raise HTTPException(422, "Parol login bilan bir xil bo‘lmasin")
    old_access = (user.role, user.pin_hash, user.telegram_id)
    changes: dict = {}
    losing_owner = (data.role is not None and data.role != "owner") or data.is_active is False
    if user.role == "owner" and losing_owner and await _owners_left(session, user.id) == 0:
        raise HTTPException(409, "Kamida bitta faol ega qolishi shart")
    if not data.clear_telegram:
        await _check_telegram(session, data.telegram_id or (user.telegram_id if data.is_active else None), user.id)
    if data.role is not None and data.role != user.role:
        changes["role"] = f"{ROLE_LABELS[user.role]} → {ROLE_LABELS[data.role]}"
        user.role = data.role
    if data.full_name is not None:
        user.full_name = data.full_name
    if data.phone is not None:
        user.phone = data.phone
    if data.notify is not None:
        user.notify = data.notify
    if password_hash:
        user.password_hash = password_hash
        user.token_version += 1
        changes["passwordChanged"] = True
    if data.pin is not None:
        user.pin_hash = pin_hash
        changes["pinChanged"] = True
    if data.clear_telegram:
        user.telegram_id = None
    elif data.telegram_id is not None:
        user.telegram_id = data.telegram_id
    if data.is_active is not None:
        if user.id == me.id and not data.is_active:
            raise HTTPException(409, "O'zingizni o'chira olmaysiz")
        user.is_active = data.is_active
        if not data.is_active:
            user.token_version += 1
        changes["isActive"] = data.is_active
    if old_access != (user.role, user.pin_hash, user.telegram_id):
        user.token_version += 1
    record(session, request, "staff.update", user.username, changes)
    await session.commit()
    return user_out(user)


def _settings_out(group: str, value: dict, me: User) -> dict:
    """Maxfiy kalit hech kimga ochiq berilmaydi; egadan boshqalarga faqat ishiga kerakli sozlamalar."""
    if group == "fiscal" and me.role != "owner":
        return {"mode": value["mode"], "requireScan": value.get("requireScan", False)}
    if group == "telegram" and me.role != "owner":
        return {}
    return {k: (store.MASK if v else "") if k in store.SECRETS else v for k, v in value.items()}


@router.get("/settings")
async def settings_get(session: Session, me: Me):
    data = await store.get_all(session)
    if me.role != "owner":
        data.pop("notify")
    return {group: _settings_out(group, value, me) for group, value in data.items()}


@router.patch("/settings/{group}")
async def settings_patch(group: str, data: dict, session: Session, request: Request, me: Me):
    if group not in store.DEFAULTS:
        raise HTTPException(404, "Bunday bo'lim yo'q")
    if group in ("fiscal", "telegram", "notify", "accounting", "acquiring") and me.role != "owner":
        raise HTTPException(403, "Bu sozlamani faqat ega o'zgartiradi")
    for key in store.SECRETS:
        if data.get(key) == store.MASK:
            data.pop(key)
    before = await store.get(session, group)
    try:
        value = await store.patch(session, group, data)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    changes = [
        {"field": k, "from": before.get(k), "to": v}
        if k not in store.SECRETS
        else {"field": k, "from": "•", "to": "yangi kalit"}
        for k, v in value.items()
        if before.get(k) != v
    ]
    if group == "accounting" and before.get("stockAccount") != value.get("stockAccount"):
        from app import bookkeeping

        await bookkeeping.move_goods(session, before["stockAccount"], value["stockAccount"], me)
    if changes:
        record(session, request, "settings.update", group, {"changes": changes})
    await session.commit()
    return _settings_out(group, value, me)


@router.get("/settings/backup")
async def backup(request: Request, session: Session):
    """SQLite bazaning to'liq nusxasini yuklab beradi (faqat ega)."""
    if not backup_mod.supported():
        raise HTTPException(400, "Zaxira nusxa faqat SQLite uchun; Postgres'da pg_dump ishlating")
    await session.commit()  # GET sessiyasi faqat o'qish uchun: jurnalga yozish yangi tranzaksiyada
    dest = await backup_mod.make()
    backup_mod.prune()
    record(session, request, "settings.backup", dest.name)
    await session.commit()
    return FileResponse(dest, filename=dest.name, media_type="application/octet-stream")


@router.get("/audit")
async def audit_list(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    action: str | None = None,
    user_id: int | None = Query(None, alias="userId"),
    q: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
):
    start, end, _, _ = period(date_from, date_to, 30)
    stmt = select(AuditLog).where(AuditLog.created_at >= start, AuditLog.created_at < end)
    if action:
        prefixes = [a.strip() for a in action.split(",") if a.strip()]
        stmt = stmt.where(or_(*[AuditLog.action.startswith(a) for a in prefixes]))
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if q:
        stmt = stmt.where(or_(search(AuditLog.target, q), search(AuditLog.actor, q)))
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await session.scalars(stmt.order_by(AuditLog.id.desc()).offset((page - 1) * size).limit(size))
    return {
        "total": total,
        "items": [
            {
                "id": r.id,
                "createdAt": iso(r.created_at),
                "actor": r.actor,
                "action": r.action,
                "label": ACTION_LABELS.get(r.action, r.action),
                "target": r.target,
                "details": r.details,
                "ip": r.ip,
            }
            for r in rows
        ],
    }
