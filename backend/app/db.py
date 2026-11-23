from collections.abc import AsyncIterator
from datetime import date, datetime
from enum import Enum
from zoneinfo import ZoneInfo

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


_settings = get_settings()
engine = create_async_engine(_settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

if engine.dialect.name == "sqlite":

    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - ulanish sozlamasi
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=20000")
        cur.close()
        # Drayverning o'z BEGIN'ini o'chiramiz: aks holda SELECT'lar tranzaksiyadan tashqarida bajariladi va
        # ikki parallel so'rov bir xil qoldiqni o'qib, oxirgi donani ikki marta sotishi mumkin.
        dbapi_conn.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def _sqlite_begin(conn):  # pragma: no cover - ulanish sozlamasi
        # BEGIN IMMEDIATE: yozish qulfi tranzaksiya boshida olinadi — so'rovlar navbat bilan bajariladi
        # (kutish busy_timeout gacha). Kassada bir vaqtda 1-2 foydalanuvchi — sezilmaydi, lekin poyga yo'q.
        if conn.get_execution_options().get("isolation_level") == "AUTOCOMMIT":
            return
        if conn.get_execution_options().get("read_only"):
            conn.exec_driver_sql("BEGIN")
            return
        conn.exec_driver_sql("BEGIN IMMEDIATE")


TZ = ZoneInfo(_settings.timezone)


def now() -> datetime:
    """Mahalliy (Toshkent) vaqt, tz'siz — hisobotlar kun bo'yicha to'g'ri bo'linadi."""
    return datetime.now(TZ).replace(tzinfo=None, microsecond=0)


def today() -> date:
    return now().date()


async def read_only(session: AsyncSession) -> None:
    """Uzoq hisobotlar uchun: yozish qulfisiz (WAL) o'qish — hisobot tuzilayotganda kassa kutib qolmaydi.

    Sessiyadagi birinchi so'rovdan OLDIN chaqiriladi; barcha raqamlar bitta lahzadagi holatdan olinadi.
    """
    await session.connection(execution_options={"read_only": True})


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


def _add_missing_columns(conn) -> None:
    """Yangi qo'shilgan ustunlarni mavjud jadvallarga qo'shadi (faqat ADD COLUMN — xavfsiz)."""
    from sqlalchemy import inspect

    inspector = inspect(conn)
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        existing = {c["name"] for c in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name in existing:
                continue
            ddl_type = column.type.compile(dialect=conn.dialect)
            default = ""
            if column.default is not None and getattr(column.default, "is_scalar", False):
                value = column.default.arg
                if isinstance(value, Enum):
                    value = value.value
                default = f" DEFAULT {('TRUE' if value else 'FALSE') if isinstance(value, bool) else repr(value)}"
            conn.exec_driver_sql(f'ALTER TABLE {table.name} ADD COLUMN "{column.name}" {ddl_type}{default}')
        # Keyin qo'shilgan indekslar (unique ham) — mavjud jadvalga ham yaratiladi
        have = {i["name"] for i in inspector.get_indexes(table.name)}
        for index in table.indexes:
            if index.name and index.name not in have:
                index.create(conn)


async def create_schema() -> None:
    from app import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns)
