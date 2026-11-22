"""Xodimlar (foydalanuvchilar), sozlamalar, jurnal, zaxira nusxa."""

from datetime import date
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import func, or_, select

from app import store
from app.audit import ACTION_LABELS, record
from app.config import get_settings
from app.db import engine, now
from app.deps import ROLE_LABELS, ROLES, Me, Session, UserDep
from app.ledger import ACCOUNTS
from app.models import AuditLog, User
from app.routers.auth import ensure_pin_unique, user_out
from app.schemas import In, iso, period
from app.security import hash_password

router = APIRouter(prefix="/api", tags=["admin"], dependencies=[UserDep])


class StaffIn(In):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=6, max_length=200)
    full_name: str = Field(default="", max_length=120)
    role: str = "cashier"
    phone: str = ""
    pin: str | None = Field(default=None, pattern=r"^\d{4,8}$")
    telegram_id: int | None = None


class StaffPatch(In):
    full_name: str | None = None
    role: str | None = None
    phone: str | None = None
    password: str | None = Field(default=None, min_length=6)
    pin: str | None = Field(default=None, pattern=r"^(\d{4,8})?$")
    telegram_id: int | None = None
    clear_telegram: bool = False
    notify: bool | None = None
    is_active: bool | None = None


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise HTTPException(422, "Noma'lum rol")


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
    _check_role(data.role)
    if await session.scalar(select(User).where(func.lower(User.username) == data.username.lower())):
        raise HTTPException(409, "Bu login band")
    if data.pin:
        await ensure_pin_unique(session, data.pin, None)
    user = User(
        username=data.username,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        role=data.role,
        phone=data.phone,
        pin_hash=hash_password(data.pin) if data.pin else None,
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
    changes: dict = {}
    losing_owner = (data.role is not None and data.role != "owner") or data.is_active is False
    if user.role == "owner" and losing_owner and await _owners_left(session, user.id) == 0:
        raise HTTPException(409, "Kamida bitta faol ega qolishi shart")
    if data.role is not None:
        _check_role(data.role)
        changes["role"] = data.role
        user.role = data.role
    if data.full_name is not None:
        user.full_name = data.full_name
    if data.phone is not None:
        user.phone = data.phone
    if data.notify is not None:
        user.notify = data.notify
    if data.password:
        user.password_hash = hash_password(data.password)
        user.token_version += 1
        changes["password"] = "yangilandi"
    if data.pin is not None:
        if data.pin == "":
            user.pin_hash = None
        else:
            await ensure_pin_unique(session, data.pin, user.id)
            user.pin_hash = hash_password(data.pin)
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
    record(session, request, "staff.update", user.username, changes)
    await session.commit()
    return user_out(user)


@router.get("/settings")
async def settings_get(session: Session):
    data = await store.get_all(session)
    data["fiscal"] = {**data["fiscal"], "apiKey": "••••" if data["fiscal"].get("apiKey") else ""}
    return data


@router.patch("/settings/{group}")
async def settings_patch(group: str, data: dict, session: Session, request: Request):
    if group not in store.DEFAULTS:
        raise HTTPException(404, "Bunday bo'lim yo'q")
    if group == "fiscal" and data.get("apiKey") == "••••":
        data.pop("apiKey")
    if group == "tax" and data.get("regime") not in (None, "turnover", "vat"):
        raise HTTPException(422, "Soliq rejimi: turnover yoki vat")
    value = await store.patch(session, group, data)
    record(session, request, "settings.update", group, {k: v for k, v in data.items() if k != "apiKey"})
    await session.commit()
    return value


@router.get("/settings/backup")
async def backup(request: Request, session: Session):
    """SQLite bazaning to'liq nusxasini yuklab beradi (faqat ega)."""
    url = get_settings().database_url
    if not url.startswith("sqlite"):
        raise HTTPException(400, "Zaxira nusxa faqat SQLite uchun; Postgres'da pg_dump ishlating")
    dest = _backup_target()
    async with engine.connect() as conn:
        await conn.exec_driver_sql(f"VACUUM INTO '{dest.as_posix()}'")
    record(session, request, "settings.update", "backup", {"file": dest.name})
    await session.commit()
    return FileResponse(dest, filename=dest.name, media_type="application/octet-stream")


def _backup_target() -> Path:
    folder = Path(get_settings().backup_dir)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"aptekapos-{now():%Y%m%d-%H%M%S}.db"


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
        like = f"%{q}%"
        stmt = stmt.where(AuditLog.target.ilike(like) | AuditLog.actor.ilike(like))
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
