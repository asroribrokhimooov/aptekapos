"""Bo'sh bazani tayyorlash: ega hisobi, xarajat turlari, kategoriyalar."""

import logging
import secrets

from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal, create_schema
from app.models import Category, ExpenseCategory, User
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
        if not await session.scalar(select(func.count()).select_from(ExpenseCategory)):
            session.add_all(ExpenseCategory(name=n, account=a) for n, a in EXPENSES)
        if not await session.scalar(select(func.count()).select_from(Category)):
            session.add_all(Category(name=n, position=i) for i, n in enumerate(CATEGORIES))
        await session.commit()
