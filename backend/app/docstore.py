"""Hujjat fayllari diskda: baza kichik qoladi, kunlik zaxira va tiklash tez ishlaydi.

Fayl nomi — mazmunining SHA-256 xeshi (``ab/abcdef…``): bir xil fayl bir marta saqlanadi va hech qachon
o'zgarmaydi. Joyi — ``DOCUMENTS_DIR``, berilmasa bazaning yonidagi ``documents/`` papkasi (desktop, Railway volume,
mahalliy o'rnatish — hammasida ma'lumotlar bilan birga turadi).

Zaxira: har nusxa olinganda yangi fayllar ``BACKUP_DIR/hujjatlar`` ga ham ko'chiriladi (u yerdan hech narsa
o'chirilmaydi — eski nusxadan tiklansa ham hujjatlari topiladi). Telegram'ga yuboriladigan zaxira va «baza bilan»
olingan paket ichida ham fayllar bor, tiklashda ular avtomatik joyiga qaytariladi.
"""

import hashlib
import logging
import os
import re
import shutil
from pathlib import Path

from app.config import get_settings

log = logging.getLogger("aptekapos.docstore")

SHA = re.compile(r"^[0-9a-f]{64}$")


def root() -> Path:
    s = get_settings()
    if s.documents_dir.strip():
        base = Path(s.documents_dir)
    else:
        url = s.database_url
        db = url.split("///", 1)[1] if url.startswith("sqlite") and "///" in url else ""
        base = Path(db).parent / "documents" if db and db != ":memory:" else Path("./documents")
    base.mkdir(parents=True, exist_ok=True)
    return base


def mirror_root() -> Path:
    from app.backup import folder

    path = folder() / "hujjatlar"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _path(base: Path, sha: str) -> Path:
    if not SHA.match(sha or ""):
        raise ValueError("noto'g'ri fayl xeshi")
    return base / sha[:2] / sha


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    with tmp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)


def put(data: bytes, sha: str | None = None) -> str:
    """Faylni saqlaydi (bor bo'lsa — qayta yozilmaydi) va uning xeshini qaytaradi."""
    sha = sha or digest(data)
    target = _path(root(), sha)
    if not (target.is_file() and target.stat().st_size == len(data)):
        _write(target, data)
    return sha


def get(sha: str) -> bytes | None:
    """Fayl mazmuni. Asosiy joyda bo'lmasa — zaxiradagi nusxadan olinadi va asosiy joyga qaytariladi."""
    if not SHA.match(sha or ""):
        return None
    main = _path(root(), sha)
    if main.is_file():
        return main.read_bytes()
    spare = _path(mirror_root(), sha)
    if spare.is_file():
        data = spare.read_bytes()
        if digest(data) == sha:
            _write(main, data)
            return data
    return None


def has(sha: str) -> bool:
    return bool(SHA.match(sha or "")) and (_path(root(), sha).is_file() or _path(mirror_root(), sha).is_file())


def discard(sha: str) -> None:
    """Hech bir hujjat ishlatmaydigan faylni asosiy joydan o'chiradi (zaxiradagi nusxasi qoladi)."""
    if SHA.match(sha or ""):
        _path(root(), sha).unlink(missing_ok=True)


def mirror() -> int:
    """Asosiy joydagi, zaxirada hali yo'q fayllarni zaxira papkasiga ko'chiradi. Nechtasi ko'chganini qaytaradi."""
    src, dst, n = root(), mirror_root(), 0
    for f in src.glob("??/*"):
        if not SHA.match(f.name):
            continue
        target = _path(dst, f.name)
        if not target.is_file() or target.stat().st_size != f.stat().st_size:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            n += 1
    return n


def path_of(sha: str) -> Path | None:
    """Zaxira paketiga qo'shish uchun fayl yo'li (asosiy joy yoki zaxira nusxasi)."""
    if not SHA.match(sha or ""):
        return None
    for base in (root(), mirror_root()):
        p = _path(base, sha)
        if p.is_file():
            return p
    return None


async def migrate(session) -> int:
    """Eski versiyada bazada (document_files) saqlangan fayllarni diskka ko'chiradi — bittadan, xotira to'lmaydi."""
    import asyncio

    from sqlalchemy import select

    from app.models import Document, DocumentFile

    ids = list(await session.scalars(select(DocumentFile.document_id)))
    for doc_id in ids:
        row = await session.get(DocumentFile, doc_id)
        if row is None:
            continue
        data = row.data or b""
        doc = await session.get(Document, doc_id)
        if doc is not None and data:
            sha = await asyncio.to_thread(put, data)
            doc.sha256, doc.size = sha, len(data)
        await session.delete(row)
        await session.commit()
        session.expunge_all()
    if ids:
        log.info("Hujjatlar: %s ta fayl bazadan diskka ko'chirildi (%s)", len(ids), root())
    return len(ids)
