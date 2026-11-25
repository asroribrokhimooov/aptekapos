"""Bo'sh bazani tayyorlash: ega hisobi, xarajat turlari, kategoriyalar."""

import logging
import secrets

from sqlalchemy import func, select

from app.audit import record
from app.config import WEAK_PASSWORDS, get_settings
from app.db import SessionLocal, create_schema
from app.models import Category, ExpenseCategory, Setting, User
from app.security import hash_password

EXPENSES = [
    ("Ijara", "9420"),
    ("Kommunal (svet, gaz, suv)", "9420"),
    ("Internet va aloqa", "9420"),
    ("Bank xizmati / terminal komissiyasi", "9420"),
    ("Transport va yetkazish", "9410"),
    ("Reklama", "9410"),
    ("Xo'jalik mollari", "9430"),
    ("Ta'mirlash", "9430"),
    ("Ovqatlanish", "9430"),
    ("Boshqa", "9430"),
]
CATEGORIES = [
    "Antibiotiklar",
    "Parazitga qarshi",
    "Vaksinalar",
    "Vitaminlar va mineral",
    "Yallig'lanishga qarshi",
    "Dezinfeksiya",
    "Ozuqa qo'shimchalari",
    "Asbob-uskunalar",
    "Uy hayvonlari uchun",
]

log = logging.getLogger("aptekapos")


RESET_KEY = "admin-reset"
MIN_PASSWORD = 8


async def _reset_owner(session) -> None:
    """ADMIN_RESET: ega logini va parolini sozlamadagiga moslaydi. Bir xil qiymat qayta ishlamaydi (panelda
    almashtirilgan parol keyingi ishga tushishda qaytib ketmasin)."""
    s = get_settings()
    if not s.admin_reset:
        return
    done = await session.get(Setting, RESET_KEY)
    if done and done.value == s.admin_reset:
        return
    if len(s.admin_password) < MIN_PASSWORD or s.admin_password.lower() in WEAK_PASSWORDS:
        log.error("ADMIN_RESET bajarilmadi: ADMIN_PASSWORD kamida %s belgili va oddiy bo'lmasin", MIN_PASSWORD)
        return
    name = s.admin_username
    if not name:
        log.error("ADMIN_RESET bajarilmadi: ADMIN_USERNAME berilmagan")
        return
    user = await session.scalar(select(User).where(func.lower(User.username) == name.lower()))
    if user and user.role != "owner":
        log.error("ADMIN_RESET bajarilmadi: «%s» ega emas, boshqa xodimning logini", name)
        return
    user = user or await session.scalar(
        select(User).where(User.role == "owner").order_by(User.is_active.desc(), User.id).limit(1)
    )
    if not user:
        log.error("ADMIN_RESET bajarilmadi: bazada ega hisobi yo'q")
        return
    old, user.username = user.username, name
    user.password_hash = hash_password(s.admin_password)
    user.is_active = True
    user.token_version += 1
    if done:
        done.value = s.admin_reset
    else:
        session.add(Setting(key=RESET_KEY, value=s.admin_reset))
    record(session, None, "profile.reset", name, {"oldUsername": old} if old != name else None, user=user)
    log.warning("ADMIN_RESET bajarildi: ega logini «%s» (avval «%s»), parol — ADMIN_PASSWORD dagi", name, old)


async def bootstrap() -> None:
    await create_schema()
    s = get_settings()
    async with SessionLocal() as session:
        if not await session.scalar(select(func.count()).select_from(User)):
            password = s.admin_password
            if not password:
                password = secrets.token_urlsafe(9)
                log.warning(
                    "Birinchi kirish: login «%s», parol «%s» — kirgach Sozlamalar → Profil'da almashtiring",
                    s.admin_username,
                    password,
                )
            session.add(
                User(
                    username=s.admin_username,
                    password_hash=hash_password(password),
                    full_name="Apteka egasi",
                    role="owner",
                    telegram_id=s.owner_telegram_id,
                )
            )
        else:
            await _reset_owner(session)
        if not await session.scalar(select(func.count()).select_from(ExpenseCategory)):
            session.add_all(ExpenseCategory(name=n, account=a) for n, a in EXPENSES)
        if not await session.scalar(select(func.count()).select_from(Category)):
            session.add_all(Category(name=n, position=i) for i, n in enumerate(CATEGORIES))
        await session.commit()
