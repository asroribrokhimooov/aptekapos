"""Majburiy hisobotlar kalendari va tayyor hujjatlar (Buxgalteriya → Hisobot kalendari)."""

import asyncio
import io
import zipfile
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field

from app import reportdoc, statutory, xlsx
from app.audit import record
from app.db import today
from app.deps import Session, UserDep
from app.schemas import In

router = APIRouter(prefix="/api/accounting/statutory", tags=["accounting"], dependencies=[UserDep])

Year = Query(default_factory=lambda: today().year, ge=2000, le=2100)


class DoneIn(In):
    key: str = Field(max_length=30)
    period: str = Field(max_length=10)
    done: bool = True


def _file(data: bytes, name: str, mime: str) -> Response:
    return Response(
        data, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}
    )


async def _render(r: reportdoc.Report, fmt: str) -> tuple[bytes, str]:
    if fmt == "xlsx":
        return await asyncio.to_thread(reportdoc.to_xlsx, r), xlsx.MIME
    return await asyncio.to_thread(reportdoc.to_pdf, r), "application/pdf"


@router.get("")
async def statutory_calendar(session: Session, year: int = Year):
    return await statutory.calendar(session, year)


@router.post("/done")
async def statutory_done(data: DoneIn, session: Session, request: Request):
    """Hisobotni «topshirildi» deb belgilash (yoki belgini olib tashlash)."""
    if data.key not in statutory.KINDS:
        raise HTTPException(422, "Hisobot turi noto'g'ri")
    try:
        statutory.parse_period(data.period)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    await statutory.set_done(session, data.key, data.period, data.done)
    record(session, request, "settings.update", f"hisobot {data.key} {data.period}", {"topshirildi": data.done})
    await session.commit()
    return {"ok": True}


@router.get("/pack")
async def statutory_pack(session: Session, request: Request, year: int = Year, format: str = "pdf"):
    """Shu yilning davri tugagan barcha hisobotlari — bitta ZIP faylda (PDF yoki Excel)."""
    if format not in ("pdf", "xlsx"):
        raise HTTPException(422, "Format: pdf yoki xlsx")
    cal = await statutory.calendar(session, year)
    reports = []
    for item in cal["items"]:
        if item["status"] == "open":
            continue
        reports.append((item, await statutory.build(session, item["key"], item["period"])))
    if not reports:
        raise HTTPException(404, "Bu yil uchun hali tayyor hisobot yo'q (davrlar tugamagan)")
    await session.commit()
    record(session, request, "statutory.download", f"{year} — {len(reports)} ta hisobot", {"format": format})
    await session.commit()
    await session.close()

    def pack() -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for item, r in reports:
                data = reportdoc.to_xlsx(r) if format == "xlsx" else reportdoc.to_pdf(r)
                z.writestr(f"{item['due']} {item['key']} {item['period']}.{format}", data)
        return buf.getvalue()

    data = await asyncio.to_thread(pack)
    return _file(data, f"hisobotlar-{year}-{format}.zip", "application/zip")


@router.get("/{key}")
async def statutory_report(key: str, session: Session, request: Request, period: str, format: str = "pdf"):
    if format not in ("pdf", "xlsx"):
        raise HTTPException(422, "Format: pdf yoki xlsx")
    try:
        r = await statutory.build(session, key, period)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    await session.commit()
    record(session, request, "statutory.download", f"{key} {period}", {"format": format})
    await session.commit()
    await session.close()
    data, mime = await _render(r, format)
    return _file(data, f"{key}-{period}.{format}", mime)
