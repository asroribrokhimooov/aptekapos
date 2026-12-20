"""Zaxira nusxadan tiklash: yuklangan baza (yoki zaxira paketi ZIP) hozirgi bazaning o'rniga qo'yiladi.

Fayl almashtirilmaydi (Windows'da ochiq faylni almashtirib bo'lmaydi, ishlab turgan ulanishlar buziladi) —
SQLite'ning o'z «backup» mexanizmi bilan nusxa sahifama-sahifa ishlab turgan bazaga yoziladi. Tiklashdan oldin
hozirgi baza `oldin-tiklash-*.db` bo'lib zaxira papkasiga saqlanadi: xato tanlov bo'lsa, qaytarish mumkin.
"""

import hashlib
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
    try:
        with zipfile.ZipFile(upload) as z:
            names = z.namelist()
            if len(names) != len(set(names)):
                raise BadBackup("Paketda takrorlangan fayl nomlari bor")
            meta = {}
            if "manifest.json" in names:
                if z.getinfo("manifest.json").file_size > 8 * 1024**2:
                    raise BadBackup("Paket tavsifi juda katta")
                meta = json.loads(z.read("manifest.json")).get("db") or {}
            files = [n for n in names if n.lower().endswith(".db") and not n.startswith("__MACOSX")]
            if not meta.get("path") and len(files) > 1:
                raise BadBackup("Paketda bir nechta baza bor. Bitta bazani tanlang")
            path = meta.get("path") or next(iter(files), None)
            if not path or path not in files:
                raise BadBackup("Bu paketda baza yo'q. Tiklash uchun «baza bilan» olingan paket kerak")
            info = z.getinfo(path)
            if info.file_size > 4 * 1024**3 or info.file_size * 2 > shutil.disk_usage(workdir).free:
                raise BadBackup("Paketdagi baza juda katta yoki diskda joy yetarli emas")
            target = workdir / "tiklash.db"
            sha = hashlib.sha256()
            with z.open(info) as src, target.open("wb") as dst:
                while block := src.read(1024 * 1024):
                    sha.update(block)
                    dst.write(block)
            if meta.get("size", info.file_size) != info.file_size or meta.get("sha256", sha.hexdigest()) != sha.hexdigest():
                raise BadBackup("Bazaning hajmi yoki nazorat yig‘indisi paket tavsifiga mos kelmadi")
            return target
    except BadBackup:
        raise
    except (zipfile.BadZipFile, ValueError, AttributeError, TypeError, RuntimeError, KeyError) as exc:
        raise BadBackup("Paket buzilgan yoki shifrlangan") from exc


def check_files(upload: Path, db: Path, *, store: bool = False) -> int:
    """Faqat nusxadagi hujjatlarni tekshirish. DB almashtirilishidan oldin nusxalanadi."""
    from app import docstore
    from app.backup import referenced_docs

    needed = set(referenced_docs(db))
    if not needed:
        return 0
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='document_files'").fetchone():
                for sha, blob in con.execute("SELECT d.sha256, f.data FROM documents d JOIN document_files f ON d.id=f.document_id"):
                    if sha and docstore.digest(blob) == sha:
                        needed.discard(sha)
        if upload != db and zipfile.is_zipfile(upload):
            with zipfile.ZipFile(upload) as z:
                pairs = {}
                if "manifest.json" in z.namelist():
                    pairs = json.loads(z.read("manifest.json")).get("docFiles") or {}
                if not isinstance(pairs, dict):
                    raise BadBackup("Hujjatlar ro‘yxati o‘qilmadi")
                for name in z.namelist():
                    parts = name.split("/")
                    if len(parts) > 1 and parts[-2] == "hujjatlar":
                        pairs.setdefault(parts[-1], name)
                for sha in list(needed):
                    filename = pairs.get(sha)
                    if not filename:
                        continue
                    if z.getinfo(filename).file_size > 25 * 1024**2:
                        raise BadBackup("Nusxadagi hujjat hajmi chegaradan katta")
                    data = z.read(filename)
                    if docstore.digest(data) != sha:
                        raise BadBackup("Paketdagi hujjat nazorat yig‘indisi mos kelmadi")
                    if store:
                        docstore.put(data, sha)
                    needed.remove(sha)
        for sha in needed:
            path = docstore.path_of(sha)
            if not path or docstore.digest(path.read_bytes()) != sha:
                raise BadBackup("Nusxaga kerakli hujjat topilmadi yoki shikastlangan. To‘liq ZIP paketini tanlang")
        return len(needed)
    except BadBackup:
        raise
    except (zipfile.BadZipFile, ValueError, AttributeError, TypeError, RuntimeError, KeyError, sqlite3.DatabaseError) as exc:
        raise BadBackup("Paketdagi hujjatni o‘qib bo‘lmadi") from exc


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
            if c.execute("PRAGMA foreign_key_check").fetchone():
                raise BadBackup("Bazadagi yozuvlar o‘rtasidagi bog‘lanish buzilgan")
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
