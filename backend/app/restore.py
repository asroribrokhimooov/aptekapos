"""Zaxira nusxadan tiklash: yuklangan baza (yoki zaxira paketi ZIP) hozirgi bazaning o'rniga qo'yiladi.

Fayl almashtirilmaydi (Windows'da ochiq faylni almashtirib bo'lmaydi, ishlab turgan ulanishlar buziladi) —
SQLite'ning o'z «backup» mexanizmi bilan nusxa sahifama-sahifa ishlab turgan bazaga yoziladi. Tiklashdan oldin
hozirgi baza `oldin-tiklash-*.db` bo'lib zaxira papkasiga saqlanadi: xato tanlov bo'lsa, qaytarish mumkin.
"""

import json
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from app.db import engine

REQUIRED = {"users", "products", "sales", "settings", "journal_entries"}
HEADER = b"SQLite format 3\x00"


class BadBackup(ValueError):
    pass


def live_path() -> Path:
    db = engine.url.database
    if not db or db == ":memory:":
        raise BadBackup("Tiklash faqat fayldagi SQLite baza uchun")
    return Path(db)


def extract(upload: Path, workdir: Path) -> Path:
    """Yuklangan fayldan bazani ajratib oladi: .db o'zi yoki zaxira paketi (ZIP) ichidagi baza/uboxpos.db."""
    with upload.open("rb") as f:
        head = f.read(16)
    if head == HEADER:
        return upload
    if not zipfile.is_zipfile(upload):
        raise BadBackup("Fayl Ubox POS zaxirasi emas: .db yoki zaxira paketi (.zip) tanlang")
    with zipfile.ZipFile(upload) as z:
        names = z.namelist()
        path = None
        if "manifest.json" in names:
            try:
                manifest = json.loads(z.read("manifest.json"))
                path = (manifest.get("db") or {}).get("path")
            except (ValueError, KeyError):
                path = None
        path = path or next((n for n in names if n.lower().endswith(".db") and not n.startswith("__MACOSX")), None)
        if not path or path not in names:
            raise BadBackup(
                "Bu paketda baza yo'q (faqat Excel/PDF/CSV). Tiklash uchun «baza bilan» olingan paket kerak"
            )
        info = z.getinfo(path)
        if info.file_size > 4 * 1024**3:
            raise BadBackup("Paketdagi baza juda katta")
        target = workdir / "tiklash.db"
        with z.open(info) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
    return target


def import_docs(upload: Path) -> int:
    """Zaxira paketidagi hujjat fayllarini joyiga qaytaradi (xeshi tekshiriladi). Nechta qaytganini beradi."""
    from app import docstore

    if not zipfile.is_zipfile(upload):
        return 0
    n = 0
    with zipfile.ZipFile(upload) as z:
        names = set(z.namelist())
        pairs: dict[str, str] = {}
        if "manifest.json" in names:
            try:
                pairs.update(json.loads(z.read("manifest.json")).get("docFiles") or {})
            except ValueError:
                pass
        for name in names:
            parts = name.split("/")
            if len(parts) >= 2 and parts[-2] == "hujjatlar" and docstore.SHA.match(parts[-1]):
                pairs.setdefault(parts[-1], name)
        for sha, name in pairs.items():
            if not docstore.SHA.match(sha) or name not in names or docstore.has(sha):
                continue
            data = z.read(name)
            if docstore.digest(data) == sha:
                docstore.put(data, sha)
                n += 1
    return n


def inspect(db: Path) -> dict:
    """Baza butun va Ubox POS bazasimi: tekshiradi va qisqa ma'lumot qaytaradi."""
    with db.open("rb") as f:
        if f.read(16) != HEADER:
            raise BadBackup("Fayl SQLite baza emas")
    try:
        with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as c:
            check = c.execute("PRAGMA quick_check(1)").fetchone()
            if not check or check[0] != "ok":
                raise BadBackup(f"Zaxira nusxa shikastlangan: {check[0] if check else 'javob yoq'}")
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not REQUIRED <= tables:
                raise BadBackup("Bu fayl Ubox POS (AptekaPOS) bazasi emas")
            owners = c.execute("SELECT count(*) FROM users WHERE role='owner' AND is_active").fetchone()[0]
            if not owners:
                raise BadBackup("Nusxada faol ega (owner) yo'q — undan kirib bo'lmaydi")

            def count(table: str) -> int:
                return c.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] if table in tables else 0  # noqa: S608

            last = c.execute("SELECT max(created_at) FROM sales").fetchone()[0]
            return {
                "products": count("products"),
                "sales": count("sales"),
                "customers": count("customers"),
                "documents": count("documents"),
                "lastSale": last,
                "pageSize": c.execute("PRAGMA page_size").fetchone()[0],
            }
    except sqlite3.DatabaseError as e:
        raise BadBackup(f"Bazani o'qib bo'lmadi: {e}") from e


def copy_into(src: Path, live: Path) -> None:
    """Nusxani ishlab turgan bazaga yozadi (yozish qulfi olinadi; boshqa so'rovlar busy_timeout gacha kutadi)."""
    with (
        closing(sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)) as s,
        closing(sqlite3.connect(live, timeout=60)) as d,
    ):
        d.execute("PRAGMA busy_timeout=60000")
        s.backup(d, pages=0)
        d.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def tempdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="uboxpos-tiklash-"))
