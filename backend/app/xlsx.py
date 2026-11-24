"""Excel eksport/import yordamchilari. Har bir faylning tepasida «Ubox POS» nomi va logotipi bo'ladi."""

import asyncio
import io
import zipfile
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from fastapi.responses import Response
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.comments import Comment
from openpyxl.drawing.image import Image as XlImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from PIL import Image

BRAND = "Ubox POS"
LOGO = Path(__file__).resolve().parent / "assets" / "logo.png"
MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

HEAD_FILL = PatternFill("solid", fgColor="E8EEFB")
BRAND_FONT = Font(bold=True, size=12, color="0B3BD1")

MAX_IMPORT_ROWS = 20_000
MAX_IMPORT_COLUMNS = 60
MAX_UNPACKED = 120 * 1024 * 1024  # "zip-bomba": kichik fayl ichidan gigabaytlar ochilmasin


@lru_cache(maxsize=4)
def logo_bytes(size: int = 96) -> bytes | None:
    """Kichraytirilgan logotip (PNG). Fayl topilmasa hisobot logotipsiz chiqadi."""
    try:
        with Image.open(LOGO) as im:
            small = im.resize((size, size), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        small.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    except OSError:
        return None


def add_logo(ws, cell: str, px: int) -> bool:
    data = logo_bytes()
    if not data:
        return False
    img = XlImage(io.BytesIO(data))
    img.width = img.height = px
    ws.add_image(img, cell)
    return True


def put(cell, value) -> None:
    """Katakka xavfsiz yozish: "=..." bilan boshlangan matn formula bo'lib bajarilmasin, boshqaruv belgilari tashlansin."""
    if isinstance(value, datetime):
        value = value.strftime("%d.%m.%Y %H:%M")
    elif isinstance(value, date):
        value = value.strftime("%d.%m.%Y")
    if isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)[:32_000]
        if cell.data_type == "f":
            cell.data_type = "s"
        return
    cell.value = value
    if isinstance(value, int | float) and not isinstance(value, bool):
        cell.number_format = "#,##0" if isinstance(value, int) else "#,##0.00"


def brand_row(ws) -> None:
    """1-qator: logotip va dastur nomi (bitta katak — import shabloni sarlavhasini topishga xalaqit bermaydi)."""
    ws.row_dimensions[1].height = 27
    cell = ws.cell(row=1, column=1, value=("        " if add_logo(ws, "A1", 30) else "") + BRAND)
    cell.font = BRAND_FONT
    cell.alignment = Alignment(vertical="center")


def workbook(
    title: str,
    columns: Sequence[str],
    rows: Iterable[Sequence],
    *,
    subtitle: str = "",
    totals: Sequence | None = None,
    notes: dict[str, str] | None = None,
) -> bytes:
    wb = Workbook()
    wb.properties.creator = wb.properties.lastModifiedBy = BRAND
    wb.properties.title = title[:200]
    ws = wb.active
    ws.title = "".join(c for c in title if c not in r"[]:*?/\\")[:31] or BRAND
    brand_row(ws)
    r = 2
    put(ws.cell(row=r, column=1), title)
    ws.cell(row=r, column=1).font = Font(bold=True, size=14)
    r += 1
    if subtitle:
        put(ws.cell(row=r, column=1), subtitle)
        ws.cell(row=r, column=1).font = Font(color="5E5B55")
        r += 1
    r += 1
    for c, name in enumerate(columns, 1):
        cell = ws.cell(row=r, column=c)
        put(cell, name)
        cell.font = Font(bold=True)
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        if notes and name in notes:
            cell.comment = Comment(notes[name], BRAND, height=70, width=220)
    header_row = r
    widths = [len(str(c)) for c in columns]
    for row in rows:
        r += 1
        for c, value in enumerate(row, 1):
            cell = ws.cell(row=r, column=c)
            put(cell, value)
            if c <= len(widths) and cell.value is not None:
                widths[c - 1] = max(widths[c - 1], min(60, len(str(cell.value))))
    if totals:
        r += 1
        for c, value in enumerate(totals, 1):
            cell = ws.cell(row=r, column=c)
            put(cell, value)
            cell.font = Font(bold=True)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(10, w + 2)
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    ws.oddFooter.left.text = BRAND
    ws.oddFooter.right.text = "&P / &N"
    ws.page_setup.orientation = "landscape" if len(columns) > 6 else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{header_row}:{header_row}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def response(data: bytes, filename: str) -> Response:
    return Response(
        data,
        media_type=MIME,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


async def download(filename: str, title: str, columns: Sequence[str], rows: Iterable[Sequence], **kw) -> Response:
    """Fayl alohida oqimda tuziladi: katta hisobot tayyorlanayotganda kassa kutib qolmaydi."""
    data = await asyncio.to_thread(workbook, title, columns, list(rows), **kw)
    return response(data, filename)


class BadFile(ValueError):
    pass


def read_rows(data: bytes) -> list[dict]:
    """Sarlavhali jadvalni o'qiydi (bo'sh qatorlar tashlanadi). Har bir qatorda "#" — Excel'dagi qator raqami."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise BadFile("Fayl juda katta")
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.active
        all_rows = []
        for row in ws.iter_rows(values_only=True, max_col=MAX_IMPORT_COLUMNS):
            all_rows.append(row)
            if len(all_rows) > MAX_IMPORT_ROWS + 20:
                raise BadFile(f"Bitta faylda {MAX_IMPORT_ROWS} tadan ko'p qator bo'lmasin")
        wb.close()
    except BadFile:
        raise
    except Exception as e:  # noqa: BLE001 - buzilgan fayl turlicha xato berishi mumkin
        raise BadFile("Excel faylni o'qib bo'lmadi (.xlsx formatida bo'lsin)") from e
    # Sarlavha qatori: dastlabki 10 qator ichida kamida 3 ta to'ldirilgan katakli birinchi qator
    # (bizning shablonda tepada nom va bo'sh qator bor)
    start = next((i for i, row in enumerate(all_rows[:10]) if sum(1 for v in row if v not in (None, "")) >= 3), None)
    if start is None:
        return []
    header = [str(h).strip().lower() if h is not None else "" for h in all_rows[start]]
    out = []
    for n, row in enumerate(all_rows[start + 1 :], start=start + 2):
        if not row or all(v is None or str(v).strip() == "" for v in row):
            continue
        out.append({"#": n, **{header[i]: row[i] for i in range(min(len(header), len(row))) if header[i]}})
    return out
