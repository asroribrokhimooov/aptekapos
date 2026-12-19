import json
import logging
from collections.abc import AsyncIterator
from datetime import date, datetime
from enum import Enum
from zoneinfo import ZoneInfo

from fastapi import Request
from sqlalchemy import and_, event, func, true
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings

log = logging.getLogger("aptekapos.db")


class Base(DeclarativeBase):
    pass


_settings = get_settings()
SQLITE = _settings.database_url.startswith("sqlite")
engine = create_async_engine(
    _settings.database_url,
    pool_pre_ping=not SQLITE,  # SQLite — fayl, "uzilib qolgan ulanish" bo'lmaydi
    # JSON ustunlarda kirill/o'zbek harflari o'z holida saqlansin (\uXXXX emas) — qidiruv ishlashi uchun
    json_serializer=lambda v: json.dumps(v, ensure_ascii=False),
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

_APOSTROPHES = str.maketrans({c: "'" for c in "ʻʼ‘’`´ʹ"})


def fold(text: str) -> str:
    """Qidiruv uchun bir xil ko'rinish: kichik harf (kirill ham), o' / oʻ / o‘ / o` — bitta belgi."""
    return text.lower().translate(_APOSTROPHES)


def _sql_lower(v):
    return v.lower() if isinstance(v, str) else v


def _sql_fold(v):
    return fold(v) if isinstance(v, str) else v


def _like(column, text: str, prefix: bool):
    t = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.like(f"{t}%" if prefix else f"%{t}%", escape="\\")


def search(column, term: str):
    """Ustunda matn qidirish: katta-kichik harf va apostrof farqsiz; foydalanuvchi yozgan % va _ oddiy belgi."""
    col = func.apteka_fold(column) if SQLITE else func.lower(column)
    return _like(col, fold(term.strip()), prefix=False)


def search_words(folded, term: str):
    """Tayyor (`fold` qilingan) ustunda: so'zlarning hammasi bo'lishi shart, tartibi ahamiyatsiz («ivermek 50»)."""
    words = fold(term).split()[:8]
    return and_(true(), *(_like(folded, w, prefix=False) for w in words))


def starts_with(folded, term: str):
    return _like(folded, fold(term.strip()), prefix=True)


if SQLITE:

    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - ulanish sozlamasi
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=20000")
        cur.execute("PRAGMA cache_size=-32768")  # 32 MB — tez-tez o'qiladigan sahifalar xotirada
        cur.execute("PRAGMA temp_store=MEMORY")
        cur.close()
        # SQLite'ning o'z lower() i faqat lotin harflarini biladi: «Нитокс» ni «нитокс» deb topib bo'lmas edi
        dbapi_conn.create_function("lower", 1, _sql_lower, deterministic=True)
        dbapi_conn.create_function("apteka_fold", 1, _sql_fold, deterministic=True)
        # Drayverning o'z BEGIN'ini o'chiramiz: aks holda SELECT'lar tranzaksiyadan tashqarida bajariladi va
        # ikki parallel so'rov bir xil qoldiqni o'qib, oxirgi donani ikki marta sotishi mumkin.
        dbapi_conn.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def _sqlite_begin(conn):  # pragma: no cover - ulanish sozlamasi
        # BEGIN IMMEDIATE: yozish qulfi tranzaksiya boshida olinadi — so'rovlar navbat bilan bajariladi
        # (kutish busy_timeout gacha). Kassada bir vaqtda 1-2 foydalanuvchi — sezilmaydi, lekin poyga yo'q.
        options = conn.get_execution_options()
        if options.get("isolation_level") == "AUTOCOMMIT":
            return
        conn.exec_driver_sql("BEGIN" if options.get("read_only") else "BEGIN IMMEDIATE")


TZ = ZoneInfo(_settings.timezone)


def now() -> datetime:
    """Mahalliy (Toshkent) vaqt, tz'siz — hisobotlar kun bo'yicha to'g'ri bo'linadi."""
    return datetime.now(TZ).replace(tzinfo=None, microsecond=0)


def today() -> date:
    return now().date()


async def read_only(session: AsyncSession) -> None:
    """Yozish qulfisiz (WAL) o'qish — hisobot tuzilayotganda kassa kutib qolmaydi.

    Sessiyadagi birinchi so'rovdan OLDIN chaqiriladi; barcha raqamlar bitta lahzadagi holatdan olinadi.
    """
    await session.connection(execution_options={"read_only": True})


def _serialize_postgres_writes(_session, transaction, connection):
    # Umumiy kassa, smena, qarz va ombor uchun bitta tranzaksiya navbati.
    # Oraliq commit (masalan PIN) dan so‘ng ham keyingi tranzaksiyada qayta olinadi.
    if not transaction.nested:
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(1768710227, 1)")


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """GET so'rovlar yozish navbatida kutmaydi: hisobot, qidiruv va ro'yxatlar sotuvga xalaqit bermaydi."""
    async with SessionLocal() as session:
        if SQLITE and request.method in ("GET", "HEAD"):
            await read_only(session)
        elif engine.dialect.name == "postgresql" and request.method not in ("GET", "HEAD", "OPTIONS"):
            event.listen(session.sync_session, "after_begin", _serialize_postgres_writes)
        yield session


def _missing_columns(conn) -> list[tuple]:
    from sqlalchemy import inspect

    inspector = inspect(conn)
    out = []
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        existing = {c["name"] for c in inspector.get_columns(table.name)}
        out += [(table, column) for column in table.columns if column.name not in existing]
    return out


def _add_missing_columns(conn) -> None:
    """Yangi qo'shilgan ustun va indekslarni mavjud jadvallarga qo'shadi (faqat ADD COLUMN — xavfsiz)."""
    from sqlalchemy import inspect

    for table, column in _missing_columns(conn):
        ddl_type = column.type.compile(dialect=conn.dialect)
        default = ""
        if column.default is not None and getattr(column.default, "is_scalar", False):
            value = column.default.arg
            if isinstance(value, Enum):
                value = value.value
            default = f" DEFAULT {('TRUE' if value else 'FALSE') if isinstance(value, bool) else repr(value)}"
        conn.exec_driver_sql(f'ALTER TABLE {table.name} ADD COLUMN "{column.name}" {ddl_type}{default}')
    inspector = inspect(conn)
    for table in Base.metadata.sorted_tables:
        # Keyin qo'shilgan indekslar (unique ham) — mavjud jadvalga ham yaratiladi
        have = {i["name"] for i in inspector.get_indexes(table.name)}
        for index in table.indexes:
            if index.name and index.name not in have:
                index.create(conn)


def _migrate(conn) -> None:
    """Yangi ustunlarni eski yozuvlar uchun to'ldirish. Qayta-qayta bajarilsa ham natija o'zgarmaydi."""
    fn, nl = ("apteka_fold", "char(10)") if SQLITE else ("lower", "chr(10)")
    parts = f" || {nl} || ".join(f"coalesce({c}, '')" for c in ("name", "code", "active_substance", "manufacturer"))
    conn.exec_driver_sql(
        f"UPDATE products SET search_text = {fn}({parts}) WHERE search_text IS NULL OR search_text = ''"
    )
    # Qaytarishlar: oldin bitta usul saqlanardi, endi naqd/karta/o'tkazma/nasiya qismlari alohida
    for method in ("cash", "card", "transfer", "credit"):
        conn.exec_driver_sql(
            f"UPDATE sale_returns SET paid_{method} = total WHERE method = '{method}' AND total > 0 "
            "AND paid_cash = 0 AND paid_card = 0 AND paid_transfer = 0 AND paid_credit = 0"
        )


async def create_schema() -> None:
    from app import models  # noqa: F401

    async with engine.connect() as conn:
        outdated = await conn.run_sync(_missing_columns)
        await conn.rollback()
    if outdated and SQLITE:
        # Tuzilma o'zgarishidan oldin bazaning nusxasi — yangilash kutilmaganda buzilsa qaytish mumkin bo'lsin
        from app import backup

        try:
            log.info("Baza tuzilmasi yangilanmoqda, oldingi nusxa: %s", await backup.make("yangilash"))
        except Exception:
            log.exception("Yangilashdan oldingi nusxa olinmadi")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)
        await conn.run_sync(_migrate)
    if SQLITE:
        async with engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.exec_driver_sql("PRAGMA optimize")
