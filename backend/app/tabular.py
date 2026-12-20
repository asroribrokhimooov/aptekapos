"""Har qanday jadval faylini o'qish: Excel (.xlsx/.xlsm/.xls), CSV/TSV/TXT, OpenDocument (.ods), Word (.docx)
jadvallari, HTML jadval (1C va boshqa dasturlar «.xls» deb saqlaydigan HTML ham), JSON ro'yxat.

Natija — varaqlar ro'yxati, har bir varaq — qatorlar (kataklar ro'yxati). Ustunlarni tanish (sarlavha qaysi qatorda,
qaysi ustun nima) — catalog.py dagi import qismida."""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

from app.xlsx import MAX_IMPORT_COLUMNS, MAX_IMPORT_ROWS, MAX_UNPACKED, BadFile

Sheet = list[list]
MAX_ROWS = MAX_IMPORT_ROWS + 50


def _zip_guard(data: bytes) -> zipfile.ZipFile:
    z = zipfile.ZipFile(io.BytesIO(data))
    if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
        raise BadFile("Fayl juda katta")
    return z


def _trim(rows: list[list]) -> Sheet:
    out = []
    if len(rows) > MAX_ROWS:
        raise BadFile(f"Jadval juda uzun. Faylni {MAX_IMPORT_ROWS} qatorli qismlarga ajrating")
    for row in rows:
        if any(v not in (None, "") for v in row[MAX_IMPORT_COLUMNS:]):
            raise BadFile(f"Jadvalda {MAX_IMPORT_COLUMNS} dan ortiq ustun bor")
        row = list(row[:MAX_IMPORT_COLUMNS])
        while row and (row[-1] is None or str(row[-1]).strip() == ""):
            row.pop()
        out.append(row)
    return out


# ---------------------------------------------------------------- Excel


def _formatted_number(value, fmt):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "%" in fmt:
            return round(value * 100, 10)
        if re.fullmatch(r"0{2,32}", fmt) and float(value).is_integer():
            return str(int(value)).zfill(len(fmt))
    return value


def _xlsx(data: bytes) -> list[Sheet]:
    from openpyxl import load_workbook

    _zip_guard(data).close()
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheets = []
        for ws in wb.worksheets:
            # Ba'zi dasturlar noto‘g‘ri dimension (A1:A1) yozadi.
            ws.reset_dimensions()
            rows = []
            for row in ws.iter_rows():
                values = []
                for cell in row:
                    value = cell.value
                    if cell.data_type == "e":
                        raise BadFile(f"{ws.title} {cell.coordinate} katakda Excel xatosi bor")
                    value = _formatted_number(value, cell.number_format or "")
                    values.append(value)
                rows.append(values)
                if len(rows) > MAX_ROWS:
                    raise BadFile(f"{ws.title} varag‘i juda uzun. Faylni bo‘lib yuklang")
            sheets.append(_trim(rows))
        # Excel hisoblamagan formula data_only rejimida bo‘sh katak bo‘lib qoladi.
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for entry in z.namelist():
                if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", entry):
                    raw = z.read(entry)
                    if b"<f" not in raw:
                        continue
                    for _, c in ET.iterparse(io.BytesIO(raw)):
                        if c.tag.endswith("}c"):
                            if c.find("{*}f") is not None and not c.findtext("{*}v"):
                                raise BadFile(f"{entry.split('/')[-1]} {c.get('r')} formulasi hisoblanmagan. "
                                              "Excelda qayta hisoblab saqlang yoki qiymatlarni joylang")
                            c.clear()
        return sheets
    finally:
        wb.close()


def _xls(data: bytes) -> list[Sheet]:
    import xlrd

    book = xlrd.open_workbook(file_contents=data, on_demand=True, formatting_info=True)
    try:
        sheets = []
        for sh in book.sheets():
            rows = []
            if sh.nrows > MAX_ROWS or sh.ncols > MAX_IMPORT_COLUMNS:
                raise BadFile("XLS jadvali juda katta, faylni bo‘lib yuklang")
            for r in range(sh.nrows):
                row = []
                for c in range(min(sh.ncols, MAX_IMPORT_COLUMNS)):
                    cell = sh.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            row.append(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode))
                        except (ValueError, OverflowError):
                            row.append(cell.value)
                    elif cell.ctype == xlrd.XL_CELL_ERROR:
                        raise BadFile(f"{sh.name} {r + 1}-qator {c + 1}-ustunda Excel xatosi bor")
                    elif cell.ctype == xlrd.XL_CELL_NUMBER:
                        fmt = book.format_map.get(book.xf_list[cell.xf_index].format_key)
                        row.append(_formatted_number(cell.value, fmt.format_str if fmt else ""))
                    elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        row.append(None)
                    else:
                        row.append(cell.value)
                rows.append(row)
            sheets.append(_trim(rows))
        return sheets
    finally:
        book.release_resources()


# ---------------------------------------------------------------- Matn (CSV/TSV/TXT)


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _text_table(data: bytes) -> list[Sheet]:
    text = _decode(data)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and re.fullmatch(r"sep=.", lines[0], re.I):
        return [_trim([[], *csv.reader(io.StringIO(text.split("\n", 1)[-1]), delimiter=lines[0][-1])])]
    if not lines:
        return [[]]
    sample = "\n".join(lines[:50])
    counts = {d: sum(ln.count(d) for ln in lines[:50]) for d in ("\t", ";", ",", "|")}
    delim = max(counts, key=counts.get)
    if counts[delim] == 0:
        # Ajratuvchisiz ro'yxat: «Nomi    12 000» — 2+ bo'shliq bilan bo'lingan yoki faqat nomlar
        return [_trim([re.split(r"\s{2,}", ln.strip()) for ln in lines])]
    try:
        delim = csv.Sniffer().sniff(sample, delimiters="\t;,|").delimiter
    except csv.Error:
        pass
    return [_trim([row for row in csv.reader(io.StringIO(text), delimiter=delim)])]


# ---------------------------------------------------------------- OpenDocument (.ods)

_T = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
_P = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}p"
_O = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"


def _ods(data: bytes) -> list[Sheet]:
    with _zip_guard(data) as z:
        root = ET.fromstring(z.read("content.xml"))
    t, o = _T, _O
    sheets = []
    for table in root.iter(t + "table"):
        rows = []
        for tr in table.iter(t + "table-row"):
            row = []
            for cell in tr:
                if cell.tag not in (t + "table-cell", t + "covered-table-cell"):
                    continue
                rep = min(int(cell.get(t + "number-columns-repeated", "1")), MAX_IMPORT_COLUMNS)
                vt = cell.get(o + "value-type")
                if vt in ("float", "currency", "percentage"):
                    v = float(cell.get(o + "value", "0")) * (100 if vt == "percentage" else 1)
                elif vt == "date":
                    v = cell.get(o + "date-value", "")[:10]
                else:
                    v = "\n".join("".join(p.itertext()) for p in cell.iter(_P)) or None
                row.extend([v] * rep)
            rep_rows = min(int(tr.get(t + "number-rows-repeated", "1")), MAX_ROWS + 1)
            if any(x not in (None, "") for x in row):
                rows.extend([row] * rep_rows)
            if len(rows) > MAX_ROWS:
                break
        sheets.append(_trim(rows))
    return sheets


# ---------------------------------------------------------------- Word (.docx) jadvallari

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx(data: bytes) -> list[Sheet]:
    with _zip_guard(data) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    sheets = []
    for tbl in root.iter(_W + "tbl"):
        rows = []
        for tr in tbl.iter(_W + "tr"):
            rows.append(["".join(x.text or "" for x in tc.iter(_W + "t")).strip() or None for tc in tr.iter(_W + "tc")])
        sheets.append(_trim(rows))
    if not sheets:  # jadvalsiz hujjat: har bir xatboshi — bitta qator
        paras = ["".join(x.text or "" for x in p.iter(_W + "t")).strip() for p in root.iter(_W + "p")]
        sheets.append(_trim([re.split(r"\t|\s{2,}", p) for p in paras if p]))
    return sheets


# ---------------------------------------------------------------- HTML jadval


class _Tables(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list]] = []
        self._stack: list[list[list]] = []
        self._cell: list[str] | None = None
        self._span = 1

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._stack.append([])
        elif tag == "tr" and self._stack:
            self._stack[-1].append([])
        elif tag in ("td", "th") and self._stack:
            if not self._stack[-1]:
                self._stack[-1].append([])
            self._cell = []
            span = dict(attrs).get("colspan") or "1"
            self._span = min(int(span), 20) if span.isdigit() else 1
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._stack:
            text = " ".join("".join(self._cell).split()) or None
            self._stack[-1][-1].extend([text] + [None] * (self._span - 1))
            self._cell = None
        elif tag == "table" and self._stack:
            self.tables.append(self._stack.pop())

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _html(data: bytes) -> list[Sheet]:
    p = _Tables()
    p.feed(_decode(data))
    p.close()
    return [_trim(t) for t in p.tables if t] or [[]]


# ---------------------------------------------------------------- JSON


def _json(data: bytes) -> list[Sheet]:
    obj = json.loads(_decode(data))
    if isinstance(obj, dict):  # {"items": [...]} yoki {"products": [...]}
        obj = next((v for v in obj.values() if isinstance(v, list)), [])
    if not isinstance(obj, list) or not obj:
        return [[]]
    if all(isinstance(x, dict) for x in obj):
        keys: list[str] = []
        for x in obj[:MAX_ROWS]:
            keys.extend(k for k in x if k not in keys)
        if len(obj) > MAX_IMPORT_ROWS or len(keys) > MAX_IMPORT_COLUMNS:
            raise BadFile("JSON jadvali juda katta, faylni bo‘lib yuklang")
        return [[keys] + [[x.get(k) for k in keys] for x in obj[:MAX_ROWS]]]
    return [_trim([x if isinstance(x, list) else [x] for x in obj])]


# ---------------------------------------------------------------- Kirish nuqtasi


def sniff(data: bytes, filename: str) -> str:
    name = (filename or "").lower()
    head = data[:2048].lstrip().lower()
    if data.startswith(b"PK"):
        try:
            names = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
        except zipfile.BadZipFile:
            names = set()
        if "word/document.xml" in names:
            return "docx"
        if "content.xml" in names:
            return "ods"
        return "xlsx"
    if data.startswith(bytes([0xD0, 0xCF, 0x11, 0xE0])):
        return "xls"
    if head.startswith((b"<!doctype html", b"<html", b"<table", b"<?xml")) or b"<table" in head:
        return "html"
    if head.startswith((b"[", b"{")) or name.endswith(".json"):
        return "json"
    if name.endswith(".pdf") or data.startswith(b"%PDF"):
        return "pdf"
    return "text"


def read(data: bytes, filename: str = "") -> list[Sheet]:
    kind = sniff(data, filename)
    if kind == "pdf":
        raise BadFile("PDF dan roʻyxat oʻqilmaydi — Excel, CSV, Word yoki boshqa jadval faylini yuklang")
    readers = {
        "xlsx": _xlsx,
        "xls": _xls,
        "ods": _ods,
        "docx": _docx,
        "html": _html,
        "json": _json,
        "text": _text_table,
    }
    try:
        return readers[kind](data)
    except BadFile:
        raise
    except Exception as e:  # noqa: BLE001 - buzilgan fayl turlicha xato berishi mumkin
        raise BadFile("Faylni oʻqib boʻlmadi: buzilgan yoki jadval topilmadi") from e
