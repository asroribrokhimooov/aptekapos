"""Bo'sh bazani tayyorlash: ega hisobi, xarajat turlari, kategoriyalar."""

import logging
import secrets

from sqlalchemy import func, select

from app.audit import record
from app.config import WEAK_PASSWORDS, get_settings
from app.db import SessionLocal, create_schema
from app.models import Category, ExpenseCategory, Setting, User
from app.security import hash_password, is_hash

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


def _given_hash() -> str:
    """ADMIN_PASSWORD_HASH — to'g'ri ko'rinishda bo'lsa; aks holda bo'sh."""
    value = get_settings().admin_password_hash
    if value and not is_hash(value):
        log.error("ADMIN_PASSWORD_HASH noto'g'ri ko'rinishda — e'tiborga olinmadi")
        return ""
    return value


def _used(row: Setting | None) -> list[str]:
    """Ishlatilgan ADMIN_RESET qiymatlari (avvalgi ko'rinishda bitta qator edi)."""
    if not row or not row.value:
        return []
    return list(row.value) if isinstance(row.value, list) else [str(row.value)]


async def _reset_owner(session) -> None:
    """ADMIN_RESET: ega logini va parolini sozlamadagiga moslaydi. Bir xil qiymat qayta ishlamaydi (panelda
    almashtirilgan parol keyingi ishga tushishda qaytib ketmasin)."""
    s = get_settings()
    if not s.admin_reset:
        return
    done = await session.get(Setting, RESET_KEY)
    used = _used(done)
    if s.admin_reset in used:
        return
    hashed = _given_hash()
    if not hashed and (len(s.admin_password) < MIN_PASSWORD or s.admin_password.lower() in WEAK_PASSWORDS):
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
    user.password_hash = hashed or hash_password(s.admin_password)
    user.is_active = True
    user.token_version += 1
    if done:
        done.value = [*used, s.admin_reset]
    else:
        session.add(Setting(key=RESET_KEY, value=[s.admin_reset]))
    record(session, None, "profile.reset", name, {"oldUsername": old} if old != name else None, user=user)
    log.warning("ADMIN_RESET bajarildi: ega logini «%s» (avval «%s»), parol — ADMIN_PASSWORD dagi", name, old)


async def bootstrap() -> None:
    await create_schema()
    s = get_settings()
    async with SessionLocal() as session:
        if not await session.scalar(select(func.count()).select_from(User)):
            hashed, password = _given_hash(), s.admin_password
            if not hashed and not password:
                password = secrets.token_urlsafe(9)
                log.warning(
                    "Birinchi kirish: login «%s», parol «%s» — kirgach Sozlamalar → Profil'da almashtiring",
                    s.admin_username,
                    password,
                )
            session.add(
                User(
                    username=s.admin_username,
                    password_hash=hashed or hash_password(password),
                    full_name="Apteka egasi",
                    role="owner",
                    telegram_id=s.owner_telegram_id,
                )
            )
            if s.admin_reset:  # yangi baza shu qiymatlar bilan yaratildi — keyin qayta tiklanmasin
                session.add(Setting(key=RESET_KEY, value=[s.admin_reset]))
        else:
            await _reset_owner(session)
        if not await session.scalar(select(func.count()).select_from(ExpenseCategory)):
            session.add_all(ExpenseCategory(name=n, account=a) for n, a in EXPENSES)
        if not await session.scalar(select(func.count()).select_from(Category)):
            session.add_all(Category(name=n, position=i) for i, n in enumerate(CATEGORIES))
        from app import bookkeeping

        await bookkeeping.migrate(session)
        await _normalize_animals(session)
        await _move_tax_accounts(session)
        await _move_owner_deposits(session)
        await _split_tax_accounts(session)
        # Migratsiyalar provodkalarning hisob kodini o'zgartirishi mumkin — snapshotlar keyingi oy yopilishida qayta olinadi
        from app import ledger

        await ledger.invalidate_snapshots(session)
        await session.commit()
        from app import docstore

        await docstore.migrate(session)


async def _move_tax_accounts(session) -> None:
    """Oldin barcha soliqlar 9810 ga yozilardi: aylanma solig'i — 9820, mol-mulk/yer/boshqa soliqlar — 9430.
    Faqat hisob kodi almashadi (summa va sana o'zgarmaydi), qayta bajarilsa ham natija bir xil."""
    from sqlalchemy import update

    from app.models import JournalLine, TaxAccrual
    from app.routers.taxes import TAX_ACCOUNT

    rows = (
        await session.execute(select(TaxAccrual.tax_type, TaxAccrual.entry_id).where(TaxAccrual.entry_id.is_not(None)))
    ).all()
    for tax_type, entry_id in rows:
        target = TAX_ACCOUNT.get(tax_type)
        if target and target != "9810":
            await session.execute(
                update(JournalLine)
                .where(JournalLine.entry_id == entry_id, JournalLine.account == "9810")
                .values(account=target)
            )


async def _split_tax_accounts(session) -> None:
    """Oldin barcha soliq qarzlari bitta 6410 da edi — endi har soliq o'z subhisobida (6411–6416).
    Eski qatorlar hujjatiga qarab ko'chadi: sotuv/qaytarish QQSi — 6412, ish haqi JShDSi — 6414, soliq hisoblash
    va to'lovlari — soliq turi bo'yicha. Faqat hisob kodi almashadi; qayta bajarilsa natija o'zgarmaydi."""
    import re

    from sqlalchemy import update

    from app.ledger import TAX_SUB
    from app.models import JournalEntry, JournalLine, TaxAccrual

    rows = (
        await session.execute(
            select(JournalLine.id, JournalEntry.ref_type, JournalEntry.id, JournalEntry.description)
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
            .where(JournalLine.account == "6410")
        )
    ).all()
    if not rows:
        return
    accrued = dict(
        (
            await session.execute(
                select(TaxAccrual.entry_id, TaxAccrual.tax_type).where(TaxAccrual.entry_id.is_not(None))
            )
        ).all()
    )
    paid = re.compile(r"Soliq to'lovi \((\w+)\)")
    moves: dict[str, list[int]] = {}
    for line_id, ref, entry_id, desc in rows:
        code = None
        if ref in ("sale", "return"):
            code = "6412"
        elif ref == "payroll":
            code = "6414"
        elif ref == "tax" and entry_id in accrued:
            code = TAX_SUB.get(accrued[entry_id])
        elif ref == "cash" and (m := paid.match(desc or "")):
            code = TAX_SUB.get(m.group(1))
        if code and code.startswith("641"):
            moves.setdefault(code, []).append(line_id)
    for code, ids in moves.items():
        for i in range(0, len(ids), 500):
            await session.execute(update(JournalLine).where(JournalLine.id.in_(ids[i : i + 500])).values(account=code))
    if moves:
        log.info("Soliq qarzlari subhisoblarga ajratildi: %s", {k: len(v) for k, v in moves.items()})


async def _move_owner_deposits(session) -> None:
    """Oldin egasi qo'shgan pul 8710 (foyda) ga yozilardi — endi 8330 (ta'sischilar ulushi).
    Faqat «Mablag' qo'shildi» kassa yozuvlarining kredit qatori ko'chadi; qayta bajarilsa natija o'zgarmaydi."""
    from sqlalchemy import update

    from app.models import JournalEntry, JournalLine

    ids = select(JournalEntry.id).where(
        JournalEntry.ref_type == "cash", JournalEntry.description.like("Mablag' qo'shildi%")
    )
    await session.execute(
        update(JournalLine)
        .where(JournalLine.entry_id.in_(ids), JournalLine.account == "8710", JournalLine.credit > 0)
        .values(account="8330")
    )


async def _normalize_animals(session) -> None:
    """Eski yozuvlardagi hayvon nomlari («qo'y», «Qoʻy») bitta ko'rinishga keltiriladi — filtr to'g'ri ishlasin."""
    from app.models import Product
    from app.routers.catalog import normalize_animals

    for p in await session.scalars(select(Product).where(Product.animals.is_not(None))):
        if p.animals and (fixed := normalize_animals(p.animals)) != p.animals:
            p.animals = fixed
