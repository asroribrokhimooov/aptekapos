"""Excel eksport/import yordamchilari."""

import io
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from urllib.parse import quote

from fastapi.responses import StreamingResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD_FILL = PatternFill("solid", fgColor="ECEAE6")


def workbook(
    title: str, columns: Sequence[str], rows: Iterable[Sequence], *, subtitle: str = "", totals: Sequence | None = None
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    r = 1
    ws.cell(row=r, column=1, value=title).font = Font(bold=True, size=14)
    r += 1
    if subtitle:
        ws.cell(row=r, column=1, value=subtitle).font = Font(color="5E5B55")
        r += 1
    r += 1
    for c, name in enumerate(columns, 1):
        cell = ws.cell(row=r, column=c, value=name)
        cell.font = Font(bold=True)
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    header_row = r
    widths = [len(str(c)) for c in columns]
    for row in rows:
        r += 1
        for c, value in enumerate(row, 1):
            if isinstance(value, datetime):
                value = value.strftime("%d.%m.%Y %H:%M")
            elif isinstance(value, date):
                value = value.strftime("%d.%m.%Y")
            cell = ws.cell(row=r, column=c, value=value)
            if isinstance(value, int | float):
                cell.number_format = "#,##0" if isinstance(value, int) else "#,##0.00"
            widths[c - 1] = max(widths[c - 1], min(60, len(str(value)) if value is not None else 0))
    if totals:
        r += 1
        for c, value in enumerate(totals, 1):
            cell = ws.cell(row=r, column=c, value=value)
            cell.font = Font(bold=True)
            if isinstance(value, int | float):
                cell.number_format = "#,##0"
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(10, w + 2)
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def response(data: bytes, filename: str) -> StreamingResponse:
    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


def read_rows(data: bytes) -> list[dict]:
    """Birinchi qator — sarlavha. Bo'sh qatorlar tashlanadi."""
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.active
    all_rows = list(ws.iter_rows(values_only=True))
    # Sarlavha qatori: dastlabki 10 qator ichida kamida 3 ta to'ldirilgan katakli birinchi qator
    # (bizning shablonda tepada nom va bo'sh qator bor)
    start = next((i for i, row in enumerate(all_rows[:10]) if sum(1 for v in row if v not in (None, "")) >= 3), None)
    if start is None:
        return []
    header = [str(h).strip().lower() if h is not None else "" for h in all_rows[start]]
    out = []
    for row in all_rows[start + 1 :]:
        if not row or all(v is None or str(v).strip() == "" for v in row):
            continue
        out.append({header[i]: row[i] for i in range(min(len(header), len(row))) if header[i]})
    return out
