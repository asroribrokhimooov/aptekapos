"""Zaxira nusxa: SQLite bazaning izchil nusxasi (VACUUM INTO). Server ishlab turganda kuniga bir marta avtomatik.

Nusxalar `BACKUP_DIR` papkasida saqlanadi, eng oxirgi `KEEP` tasi qoldiriladi. Kompyuter buzilsa yo'qolmasligi uchun
BACKUP_DIR ni boshqa diskka (masalan D:\\AptekaZaxira) yoki Google Drive / OneDrive papkasiga yo'naltiring.
"""

import asyncio
import logging
import time
from pathlib import Path

from app.config import get_settings
from app.db import engine, now

log = logging.getLogger("aptekapos.backup")

KEEP = 30
EVERY = 24 * 3600


def folder() -> Path:
    path = Path(get_settings().backup_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def supported() -> bool:
    return get_settings().database_url.startswith("sqlite")


async def make(prefix: str = "aptekapos") -> Path:
    dest = folder() / f"{prefix}-{now():%Y%m%d-%H%M%S}.db"
    if dest.exists():
        dest.unlink()
    # VACUUM tranzaksiya ichida ishlamaydi — AUTOCOMMIT ulanish
    async with engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.exec_driver_sql(f"VACUUM INTO '{dest.as_posix()}'")
    return dest


def prune(keep: int = KEEP) -> None:
    files = sorted(folder().glob("auto-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        try:
            old.unlink()
        except OSError:  # pragma: no cover - fayl band bo'lsa keyingi safar
            pass


def _last_auto_age() -> float:
    files = list(folder().glob("auto-*.db"))
    if not files:
        return float("inf")
    return time.time() - max(p.stat().st_mtime for p in files)


async def loop() -> None:  # pragma: no cover - fon vazifasi
    """Har soatda tekshiradi; oxirgi avtomatik nusxa 24 soatdan eski bo'lsa — yangisini oladi."""
    if not supported():
        return
    while True:
        try:
            if _last_auto_age() >= EVERY:
                path = await make("auto")
                prune()
                log.info("Avtomatik zaxira nusxa: %s", path)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Avtomatik zaxira nusxa olinmadi")
        await asyncio.sleep(3600)
