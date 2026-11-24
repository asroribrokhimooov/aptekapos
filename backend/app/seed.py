"""Bo'sh bazani tayyorlash: ega hisobi, xarajat turlari, kategoriyalar (+ ixtiyoriy namunaviy tovarlar)."""

import logging
import secrets
from datetime import timedelta

from sqlalchemy import func, select

from app import ops
from app.config import get_settings
from app.db import SessionLocal, create_schema, today
from app.models import Barcode, Category, ExpenseCategory, Product, ProductUnit, User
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

DEMO = [
    # nomi, kategoriya, modda, hayvonlar, asosiy birlik, asosiy narx, qadoq, soni, qadoq narxi, shtrix, qoldiq, kirim narxi (asosiy), muddat (kun)
    (
        "Ivermek 1% 50 ml",
        "Parazitga qarshi",
        "Ivermektin",
        ["qoramol", "qo'y"],
        "ml",
        900,
        "flakon",
        50,
        42000,
        "4780000000017",
        1000,
        640,
        400,
    ),
    (
        "Nitoks 200, 100 ml",
        "Antibiotiklar",
        "Oksitetratsiklin",
        ["qoramol", "qo'y", "echki"],
        "ml",
        750,
        "flakon",
        100,
        69000,
        "4780000000024",
        1500,
        520,
        30,
    ),
    (
        "Tetravit 100 ml",
        "Vitaminlar va mineral",
        "A, D3, E, F vitaminlari",
        ["qoramol", "parranda"],
        "ml",
        450,
        "flakon",
        100,
        42000,
        "4780000000031",
        800,
        300,
        500,
    ),
    (
        "Albendazol 250 mg",
        "Parazitga qarshi",
        "Albendazol",
        ["qo'y", "echki", "qoramol"],
        "tabletka",
        1200,
        "quti",
        50,
        55000,
        "4780000000048",
        600,
        800,
        700,
    ),
    (
        "Enrofloks 10% 1 l",
        "Antibiotiklar",
        "Enrofloksatsin",
        ["parranda"],
        "ml",
        180,
        "flakon",
        1000,
        165000,
        "4780000000055",
        5000,
        120,
        365,
    ),
    (
        "Brovadez-plyus 1 l",
        "Dezinfeksiya",
        "Didetsildimetilammoniy",
        [],
        "dona",
        98000,
        "",
        0,
        0,
        "4780000000062",
        12,
        70000,
        900,
    ),
    (
        "Gamavit 10 ml",
        "Uy hayvonlari uchun",
        "Natriy nukleinat",
        ["it", "mushuk"],
        "dona",
        38000,
        "",
        0,
        0,
        "4780000000079",
        25,
        27000,
        45,
    ),
    ("Shpritslar 5 ml", "Asbob-uskunalar", "", [], "dona", 800, "quti", 100, 70000, "4780000000086", 400, 450, None),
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

        if s.demo_data and not await session.scalar(select(func.count()).select_from(Product)):
            owner = await session.scalar(select(User).where(User.role == "owner").limit(1))
            cats = {c.name: c.id for c in await session.scalars(select(Category))}
            opening = []
            for name, cat, sub, animals, base, price, pack, n, pack_price, code, qty, cost, days in DEMO:
                units = [ProductUnit(name=base, factor=1, price=price, is_default=not pack)]
                if pack:
                    units.append(ProductUnit(name=pack, factor=n, price=pack_price, is_default=True))
                p = Product(
                    name=name,
                    category_id=cats.get(cat),
                    active_substance=sub,
                    animals=animals,
                    base_unit=base,
                    min_stock=n * 2 if n else 5,
                    units=units,
                    barcodes=[],
                )
                session.add(p)
                await session.flush()
                default_unit = next(u for u in p.units if u.is_default)
                session.add(Barcode(code=code, product_id=p.id, unit_id=default_unit.id))
                opening.append(
                    {
                        "product_id": p.id,
                        "unit_name": base,
                        "factor": 1,
                        "qty": qty,
                        "cost": cost,
                        "expiry": today() + timedelta(days=days) if days else None,
                        "batch_no": "DEMO",
                    }
                )
            await ops.create_opening_purchase(session, opening, owner, note="Namunaviy boshlang'ich qoldiq")
            await ops.cash_operation(session, owner, "deposit", 1_000_000, "cash", note="Namunaviy boshlang'ich qoldiq")
            await session.commit()
