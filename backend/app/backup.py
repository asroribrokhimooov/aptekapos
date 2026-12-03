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
    try:
        from app import docstore

        await asyncio.to_thread(docstore.mirror)  # hujjat fayllari ham zaxira papkasiga
    except Exception:
        log.exception("Hujjat fayllarini zaxira papkasiga ko'chirib bo'lmadi")
    return dest


def referenced_docs(db: Path) -> list[str]:
    """Zaxira bazasidagi hujjatlar ishlatadigan fayl xeshlari."""
    try:
        with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as c:
            return [r[0] for r in c.execute("SELECT DISTINCT sha256 FROM documents WHERE sha256 <> ''")]
    except sqlite3.DatabaseError:
        return []


def add_docs(z, db: Path, skip: set[str] | None = None) -> int:
    """Bazadagi hujjatlarning fayllarini ZIP ga ``baza/hujjatlar/<xesh>`` bo'lib qo'shadi (tiklash uchun)."""
    from app import docstore

    n = 0
    for sha in referenced_docs(db):
        if skip and sha in skip:
            continue
        p = docstore.path_of(sha)
        if p is not None:
            z.write(p, f"baza/hujjatlar/{sha}")
            n += 1
    return n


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


TELEGRAM_LIMIT = 49 * 1024 * 1024


def _zip(path: Path) -> Path:
    import zipfile

    out = path.with_suffix(".zip")
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(path, arcname=f"baza/{path.name}")
        add_docs(z, path)
    return out


async def offsite(path: Path) -> bool:
    """Zaxirani ega Telegram chatiga yuboradi (BACKUP_TELEGRAM=true). Muvaffaqiyatsiz bo'lsa — faqat log."""
    s = get_settings()
    if not (s.backup_telegram and s.bot_token and s.owner_telegram_id):
        return False
    import httpx

    packed = await asyncio.to_thread(_zip, path)
    try:
        size = packed.stat().st_size
        if size > TELEGRAM_LIMIT:
            log.warning("Zaxira %s MB — Telegram chegarasidan katta, yuborilmadi", size // 1024 // 1024)
            return False
        caption = f"Ubox POS zaxira nusxasi · {now():%d.%m.%Y %H:%M} · {size / 1024 / 1024:.1f} MB"
        async with httpx.AsyncClient(timeout=120) as client:
            with packed.open("rb") as f:
                res = await client.post(
                    f"https://api.telegram.org/bot{s.bot_token}/sendDocument",
                    data={"chat_id": str(s.owner_telegram_id), "caption": caption, "disable_notification": "true"},
                    files={"document": (packed.name, f, "application/zip")},
                )
        if res.status_code != 200:
            log.warning("Zaxira Telegram'ga yuborilmadi: %s %s", res.status_code, res.text[:200])
            return False
        return True
    except Exception:
        log.exception("Zaxira Telegram'ga yuborilmadi")
        return False
    finally:
        packed.unlink(missing_ok=True)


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
                if await offsite(path):
                    log.info("Zaxira nusxa ega Telegram chatiga yuborildi")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Avtomatik zaxira nusxa olinmadi")
        await asyncio.sleep(3600)
