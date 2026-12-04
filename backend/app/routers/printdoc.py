"""Sahifadagi ro'yxat yoki hujjatni PDF ga aylantirish.

Ma'lumotni sahifaning o'zi yuboradi (u foydalanuvchiga allaqachon ko'rsatilgan) — server faqat chiroyli PDF chizadi.
Shu bilan yetkazib beruvchilar, mijozlar, kirimlar, pul harakatlari va boshqa ro'yxatlar bir xil uslubda chiqadi."""

import asyncio
import re
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import Field

from app import reportdoc, store
from app.db import now, today
from app.deps import Session, UserDep
from app.schemas import In

router = APIRouter(prefix="/api/print", tags=["print"], dependencies=[UserDep])

Kind = Literal["money", "int", "num", "pct", "text", "date"]
Cell = str | int | float | None


class StatIn(In):
    label: str = Field(max_length=120)
    value: Cell = None
    kind: Kind = "money"
    hint: str = Field(default="", max_length=120)


class ColumnIn(In):
    name: str = Field(max_length=80)
    kind: Kind = "text"


class TableIn(In):
    title: str = Field(max_length=160)
    columns: list[ColumnIn] = Field(min_length=1, max_length=14)
    rows: list[list[Cell]] = Field(default_factory=list, max_length=5000)
    totals: list[Cell] | None = None


class DocIn(In):
    title: str = Field(min_length=1, max_length=200)
    subtitle: str = Field(default="", max_length=300)
    filename: str = Field(default="hujjat", max_length=80)
    stats: list[StatIn] = Field(default_factory=list, max_length=40)
    stats_title: str = Field(default="Asosiy koʻrsatkichlar", max_length=120)
    tables: list[TableIn] = Field(default_factory=list, max_length=10)
    notes: list[str] = Field(default_factory=list, max_length=20)


def _cell(v: Cell, kind: str):
    if isinstance(v, str):
        v = v[:400]
        if kind in ("money", "int", "num", "pct"):
            t = re.sub(r"[\s ]", "", v).replace(",", ".").replace("−", "-")
            try:
                return float(t) if "." in t else int(t)
            except ValueError:
                return v
    return v


@router.post("/pdf")
async def pdf(data: DocIn, session: Session):
    pharmacy = await store.get(session, "pharmacy")
    await session.close()
    d = today()
    r = reportdoc.Report(
        re.sub(r"[^\w.-]+", "-", data.filename).strip("-") or "hujjat",
        "",
        data.title,
        d,
        d,
        pharmacy=pharmacy,
        generated=now(),
        period_text=data.subtitle or f"Holat: {d:%d.%m.%Y}",
    )
    if data.stats:
        r.blocks.append(
            reportdoc.Stats(
                data.stats_title, [reportdoc.Stat(s.label, _cell(s.value, s.kind), s.kind, s.hint) for s in data.stats]
            )
        )
    for t in data.tables:
        cols = [(c.name, c.kind) for c in t.columns]
        rows = [[_cell(row[i] if i < len(row) else None, k) for i, (_, k) in enumerate(cols)] for row in t.rows]
        totals = (
            [_cell(t.totals[i] if i < len(t.totals) else None, k) for i, (_, k) in enumerate(cols)]
            if t.totals
            else None
        )
        r.blocks.append(reportdoc.Table(t.title, cols, rows, totals))
    r.notes = [n[:300] for n in data.notes]
    body = await asyncio.to_thread(reportdoc.to_pdf, r)
    name = f"{r.key}-{d:%Y%m%d}.pdf"
    return Response(
        body,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )
