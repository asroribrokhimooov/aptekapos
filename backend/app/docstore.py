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
import tempfile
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
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def _valid(path: Path, sha: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == sha


def put(data: bytes, sha: str | None = None) -> str:
    """Faylni saqlaydi (bor bo'lsa — qayta yozilmaydi) va uning xeshini qaytaradi."""
    computed = digest(data)
    if sha is not None and sha != computed:
        raise ValueError("Fayl shikastlangan")
    sha = computed
    target = _path(root(), sha)
    if not _valid(target, sha):
        _write(target, data)
    return sha


def get(sha: str) -> bytes | None:
    """Fayl mazmuni. Asosiy joyda bo'lmasa — zaxiradagi nusxadan olinadi va asosiy joyga qaytariladi."""
    if not SHA.match(sha or ""):
        return None
    main = _path(root(), sha)
    if main.is_file():
        data = main.read_bytes()
        if digest(data) == sha:
            return data
    spare = _path(mirror_root(), sha)
    if spare.is_file():
        data = spare.read_bytes()
        if digest(data) == sha:
            _write(main, data)
            return data
    return None


def has(sha: str) -> bool:
    return path_of(sha) is not None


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
        if not _valid(target, f.name):
            data = f.read_bytes()
            if digest(data) == f.name:
                _write(target, data)
                n += 1
    return n


def path_of(sha: str) -> Path | None:
    """Zaxira paketiga qo'shish uchun fayl yo'li (asosiy joy yoki zaxira nusxasi)."""
    if not SHA.match(sha or ""):
        return None
    for base in (root(), mirror_root()):
        p = _path(base, sha)
        if _valid(p, sha):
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
