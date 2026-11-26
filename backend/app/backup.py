"""Zaxira nusxa: SQLite bazaning izchil nusxasi (VACUUM INTO). Server ishlab turganda kuniga bir marta avtomatik.

Nusxalar `BACKUP_DIR` papkasida saqlanadi, eng oxirgi `KEEP` tasi qoldiriladi. Kompyuter buzilsa yo'qolmasligi uchun
BACKUP_DIR ni boshqa diskka (masalan D:\\AptekaZaxira) yoki Google Drive / OneDrive papkasiga yo'naltiring.
"""

import asyncio
import logging
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from app.config import get_settings
from app.db import engine, now

log = logging.getLogger("aptekapos.backup")

KEEP = 30
KEEP_MANUAL = 10
EVERY = 24 * 3600
MANUAL = "uboxpos"


def folder() -> Path:
    path = Path(get_settings().backup_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def supported() -> bool:
    return get_settings().database_url.startswith("sqlite")


def verify(path: Path) -> str:
    """Nusxa butunmi: "ok" yoki topilgan xato."""
    with closing(sqlite3.connect(path)) as db:
        row = db.execute("PRAGMA quick_check(1)").fetchone()
    return str(row[0]) if row else "bo'sh javob"


async def make(prefix: str = MANUAL) -> Path:
    dest = folder() / f"{prefix}-{now():%Y%m%d-%H%M%S}.db"
    # Avval vaqtinchalik nomga: yarim yozilgan fayl (disk to'lsa, kompyuter o'chsa) nusxa bo'lib ko'rinmasin
    tmp = dest.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    try:
        # VACUUM tranzaksiya ichida ishlamaydi — AUTOCOMMIT ulanish
        async with engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.exec_driver_sql("VACUUM INTO ?", (tmp.as_posix(),))
        result = await asyncio.to_thread(verify, tmp)
        if result != "ok":
            log.error("Zaxira nusxa tekshiruvi: %s — bazaning o'zi shikastlangan bo'lishi mumkin", result)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dest


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except OSError:  # pragma: no cover - fayl band bo'lsa keyingi safar
        pass


def prune(keep: int = KEEP) -> None:
    groups = (
        (("auto-*.db",), keep),
        ((f"{MANUAL}-*.db", "aptekapos-*.db"), KEEP_MANUAL),
        (("yangilash-*.db",), 5),
        (("oldin-tiklash-*.db",), 5),
    )
    for patterns, count in groups:
        files = [f for p in patterns for f in folder().glob(p)]
        for old in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[count:]:
            _remove(old)
    for tmp in folder().glob("*.tmp"):  # uzilib qolgan nusxadan qolgan chala fayl
        if time.time() - tmp.stat().st_mtime > 3600:
            _remove(tmp)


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
