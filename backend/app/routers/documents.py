"""Korxona hujjatlari: ustav, ta'sischilar hujjatlari, shartnomalar, litsenziyalar va boshqalar.

Fayllar diskda (app/docstore.py: DOCUMENTS_DIR, xesh bo'yicha), bazada — faqat ma'lumotlari: baza kichik qoladi.
Zaxira nusxa olinganda fayllar ham zaxira papkasiga ko'chiriladi va tiklashda qaytariladi. Tekshiruv kelganda «Hujjatlar» bo'limidan darhol ochib ko'rsatiladi yoki hammasi bitta ZIP bo'lib yuklanadi.
"""

import asyncio
import io
import re
import zipfile
from datetime import date
from pathlib import PurePath
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select

from app import docstore
from app.audit import record
from app.db import now, search, today
from app.deps import Me, Session, UserDep
from app.models import Document, DocumentFile
from app.schemas import check_day, iso

router = APIRouter(prefix="/api/documents", tags=["documents"], dependencies=[UserDep])

MAX_FILE = 25 * 1024 * 1024

CATEGORIES: dict[str, str] = {
    "charter": "Korxona ustavi",
    "founders": "Ta'sischilar hujjatlari",
    "registration": "Davlat ro'yxatidan o'tganlik guvohnomasi",
    "license": "Litsenziya va ruxsatnomalar",
    "contract": "Shartnomalar",
    "staff": "Xodimlar hujjatlari (buyruqlar, mehnat shartnomalari)",
    "sanitary": "Sanitariya, yong'in xavfsizligi, veterinariya xulosalari",
    "certificate": "Sertifikatlar",
    "tax": "Soliq va bank hujjatlari",
    "other": "Boshqa hujjatlar",
}

# Faqat ko'rsatish xavfsiz bo'lgan turlar (HTML/SVG kabi skript bo'lishi mumkin bo'lganlari qabul qilinmaydi)
TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".txt": "text/plain; charset=utf-8",
    ".zip": "application/zip",
}

_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]+')


def safe_name(name: str) -> str:
    base = PurePath(name.replace("\\", "/")).name
    base = _UNSAFE.sub("_", base).strip(" .") or "hujjat"
    return base[-150:]


def doc_out(d: Document) -> dict:
    expires_in = (d.valid_until - today()).days if d.valid_until else None
    return {
        "id": d.id,
        "category": d.category,
        "categoryLabel": CATEGORIES.get(d.category, d.category),
        "title": d.title,
        "number": d.number,
        "docDate": iso(d.doc_date),
        "validUntil": iso(d.valid_until),
        "expiresIn": expires_in,
        "party": d.party,
        "note": d.note,
        "fileName": d.file_name,
        "mime": d.mime,
        "size": d.size,
        "createdAt": iso(d.created_at),
        "updatedAt": iso(d.updated_at),
    }


def _day(v: str | None) -> date | None:
    if not v:
        return None
    try:
        d = date.fromisoformat(v)
    except ValueError as e:
        raise HTTPException(422, "Sana YYYY-MM-DD ko'rinishida bo'lsin") from e
    check_day(d)
    return d


def _category(v: str) -> str:
    if v not in CATEGORIES:
        raise HTTPException(422, "Hujjat turi noto'g'ri")
    return v


async def _read_file(file: UploadFile) -> tuple[bytes, str, str]:
    name = safe_name(file.filename or "hujjat")
    ext = PurePath(name).suffix.lower()
    if ext not in TYPES:
        raise HTTPException(422, "Fayl turi qabul qilinmaydi: PDF, rasm (JPG/PNG), Word, Excel yoki ZIP bo'lsin")
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "Fayl 25 MB dan katta bo'lmasin")
    if not data:
        raise HTTPException(422, "Fayl bo'sh")
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(422, "Bu fayl PDF emas")
    return data, name, TYPES[ext]


@router.get("/meta")
async def documents_meta():
    return {"categories": [{"value": k, "label": v} for k, v in CATEGORIES.items()], "maxSize": MAX_FILE}


@router.get("")
async def documents_list(session: Session, category: str | None = None, q: str | None = None):
    stmt = select(Document)
    if category:
        stmt = stmt.where(Document.category == category)
    if q:
        stmt = stmt.where(search(Document.title, q) | search(Document.party, q) | search(Document.number, q))
    rows = await session.scalars(stmt.order_by(Document.category, Document.doc_date.desc(), Document.id.desc()))
    items = [doc_out(d) for d in rows]
    order = list(CATEGORIES)
    items.sort(key=lambda d: order.index(d["category"]) if d["category"] in order else len(order))
    return {"items": items, "expiring": sum(1 for d in items if d["expiresIn"] is not None and d["expiresIn"] <= 30)}


@router.post("", status_code=201)
async def documents_create(
    session: Session,
    request: Request,
    me: Me,
    file: UploadFile = File(...),
    category: str = Form(...),
    title: str = Form("", max_length=200),
    number: str = Form("", max_length=80),
    doc_date: str | None = Form(None, alias="docDate"),
    valid_until: str | None = Form(None, alias="validUntil"),
    party: str = Form("", max_length=200),
    note: str = Form("", max_length=2000),
):
    data, name, mime = await _read_file(file)
    d = Document(
        category=_category(category),
        title=title.strip() or PurePath(name).stem,
        number=number.strip(),
        doc_date=_day(doc_date),
        valid_until=_day(valid_until),
        party=party.strip(),
        note=note.strip(),
        file_name=name,
        mime=mime,
        size=len(data),
        sha256=await asyncio.to_thread(docstore.put, data),
        user_id=me.id,
    )
    session.add(d)
    record(session, request, "document.create", d.title, {"category": d.category, "file": name})
    await session.commit()
    return doc_out(d)


@router.post("/{doc_id}")
async def documents_update(
    doc_id: int,
    session: Session,
    request: Request,
    file: UploadFile | None = File(None),
    category: str = Form(...),
    title: str = Form(..., min_length=1, max_length=200),
    number: str = Form("", max_length=80),
    doc_date: str | None = Form(None, alias="docDate"),
    valid_until: str | None = Form(None, alias="validUntil"),
    party: str = Form("", max_length=200),
    note: str = Form("", max_length=2000),
):
    """Hujjat ma'lumotlarini o'zgartirish; fayl berilsa — fayl ham almashtiriladi (multipart bo'lgani uchun POST)."""
    d = await session.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "Hujjat topilmadi")
    d.category, d.title = _category(category), title.strip()
    d.number, d.party, d.note = number.strip(), party.strip(), note.strip()
    d.doc_date, d.valid_until = _day(doc_date), _day(valid_until)
    d.updated_at = now()
    changes: dict = {}
    if file is not None and file.filename:
        data, name, mime = await _read_file(file)
        sha = await asyncio.to_thread(docstore.put, data)
        old = d.sha256
        blob = await session.get(DocumentFile, d.id)
        if blob:
            await session.delete(blob)  # eski versiyadan qolgan bazadagi nusxa
        d.file_name, d.mime, d.size, d.sha256 = name, mime, len(data), sha
        changes["file"] = name
    else:
        old = None
    record(session, request, "document.update", d.title, changes)
    await session.commit()
    out = doc_out(d)
    if old and old != d.sha256:
        await _forget(session, old)
    return out


async def _forget(session, sha: str) -> None:
    """Faylni boshqa hech bir hujjat ishlatmasa — diskdan o'chiriladi (zaxiradagi nusxasi qoladi)."""
    if sha and not await session.scalar(select(Document.id).where(Document.sha256 == sha).limit(1)):
        await asyncio.to_thread(docstore.discard, sha)


@router.delete("/{doc_id}", status_code=204)
async def documents_delete(doc_id: int, session: Session, request: Request, me: Me):
    if me.role not in ("owner", "manager"):
        raise HTTPException(403, "Hujjatni faqat ega yoki menejer o'chiradi")
    d = await session.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "Hujjat topilmadi")
    record(session, request, "document.delete", d.title, {"category": d.category, "file": d.file_name})
    sha = d.sha256
    await session.delete(d)
    await session.commit()
    await _forget(session, sha)


def _file_response(data: bytes, name: str, mime: str, inline: bool) -> Response:
    kind = "inline" if inline else "attachment"
    return Response(
        data,
        media_type=mime or "application/octet-stream",
        headers={
            "Content-Disposition": f"{kind}; filename*=UTF-8''{quote(name)}",
            "Content-Security-Policy": "sandbox",  # fayl ichidagi skript (agar bo'lsa) ishlamaydi
        },
    )


@router.get("/{doc_id}/preview")
async def documents_preview(doc_id: int, session: Session):
    from app.document_preview import preview

    doc = await session.get(Document, doc_id)
    data = await _content(session, doc) if doc else None
    if data is None:
        raise HTTPException(404, "Hujjat fayli topilmadi")
    name = doc.file_name
    await session.commit()
    try:
        return await asyncio.to_thread(preview, data, name)
    except Exception as exc:
        raise HTTPException(422, "Hujjatni o‘qib bo‘lmadi. Asl faylni yuklab oling yoki PDF nusxasini saqlang.") from exc


@router.get("/{doc_id}/file")
async def documents_file(doc_id: int, session: Session, inline: bool = False):
    d = await session.get(Document, doc_id)
    data = await _content(session, d) if d else None
    if data is None:
        raise HTTPException(404, "Hujjat fayli topilmadi")
    return _file_response(data, d.file_name, d.mime, inline)


async def _content(session, d: Document) -> bytes | None:
    data = await asyncio.to_thread(docstore.get, d.sha256)
    if data is None:  # eski versiya bazasi (tiklangandan keyin, ko'chirish tugamagan bo'lsa)
        blob = await session.get(DocumentFile, d.id)
        data = blob.data if blob else None
    return data


def folder_name(label: str) -> str:
    return _UNSAFE.sub("_", label).replace("'", "")[:60].strip() or "Boshqa"


async def all_files(session) -> list[tuple[Document, bytes]]:
    docs = list(await session.scalars(select(Document).order_by(Document.category, Document.id)))
    out = []
    for d in docs:
        data = await _content(session, d)
        if data is not None:
            out.append((d, data))
    return out


def unique_path(used: set[str], folder: str, d: Document) -> str:
    stem, ext = PurePath(d.file_name).stem, PurePath(d.file_name).suffix
    title = safe_name(d.title)[:80]
    base = f"{folder}/{title}{'' if stem == title else f' - {stem}'}"[:180]
    path, n = f"{base}{ext}", 2
    while path.lower() in used:
        path, n = f"{base} ({n}){ext}", n + 1
    used.add(path.lower())
    return path


def pack(files: list[tuple[Document, bytes]], prefix: str = "") -> bytes:
    buf = io.BytesIO()
    used: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        lines = ["Ubox POS — korxona hujjatlari", f"Tuzildi: {now():%d.%m.%Y %H:%M}", ""]
        for d, data in files:
            path = unique_path(used, prefix + folder_name(CATEGORIES.get(d.category, d.category)), d)
            z.writestr(path, data)
            extra = " · ".join(
                x
                for x in (
                    f"№ {d.number}" if d.number else "",
                    f"sana {d.doc_date:%d.%m.%Y}" if d.doc_date else "",
                    f"amal qiladi {d.valid_until:%d.%m.%Y} gacha" if d.valid_until else "",
                    d.party,
                )
                if x
            )
            lines.append(f"{path}" + (f"  ({extra})" if extra else ""))
        z.writestr(prefix + "ROYXAT.txt", "\r\n".join(lines))
    return buf.getvalue()


@router.get("-pack.zip")
async def documents_pack(session: Session, request: Request):
    """Tekshiruv uchun: barcha hujjatlar turlari bo'yicha papkalarda, bitta ZIP faylda."""
    files = await all_files(session)
    if not files:
        raise HTTPException(404, "Hali hujjat yuklanmagan")
    await session.commit()
    record(session, request, "document.pack", f"{len(files)} ta hujjat")
    await session.commit()
    data = await asyncio.to_thread(pack, files)
    name = f"hujjatlar-{today():%Y%m%d}.zip"
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )
