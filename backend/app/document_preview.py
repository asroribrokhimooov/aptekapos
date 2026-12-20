"""Hujjat matni va jadvallarini tashqi xizmatga bermasdan ko‘rsatish."""

import io
import re
import struct
import zipfile
from itertools import islice
from pathlib import PurePath
from xml.etree import ElementTree as ET

import olefile

from app import tabular


def _word(data: bytes) -> str:
    """Word 97–2003. Asosiy matnni hujjatdagi bo‘laklar tartibida o‘qiymiz."""
    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        word = ole.openstream("WordDocument").read()
        flags = struct.unpack_from("<H", word, 10)[0]
        if flags & 0x0100:
            raise ValueError
        table = ole.openstream("1Table" if flags & 0x0200 else "0Table").read()
        chars = struct.unpack_from("<I", word, 76)[0]
        offset, length = struct.unpack_from("<II", word, 418)
        clx = table[offset : offset + length]
        i = 0
        while clx[i] == 1:
            i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
        if clx[i] != 2:
            raise ValueError
        n = (struct.unpack_from("<I", clx, i + 1)[0] - 4) // 12
        if n <= 0 or n > 100_000 or chars > 10_000_000:
            raise ValueError
        i += 5
        parts = []
        prev = 0
        for j in range(n):
            start, end = struct.unpack_from("<II", clx, i + j * 4)
            if start != prev or end < start:
                raise ValueError
            prev = end
            if start >= chars:
                break
            fc = struct.unpack_from("<I", clx, i + 4 * (n + 1) + j * 8 + 2)[0]
            compressed = bool(fc & 0x40000000)
            pos = (fc & 0x3fffffff) // (2 if compressed else 1)
            size = (min(chars, end) - start) * (1 if compressed else 2)
            if pos + size > len(word):
                raise ValueError
            parts.append(word[pos : pos + size].decode("cp1251" if compressed else "utf-16-le", "replace"))
        return re.sub(r"[\x00-\x08\x0b-\x1f]", " ", "".join(parts).replace("\r", "\n"))


def preview(data: bytes, name: str) -> dict:
    ext = PurePath(name).suffix.lower()
    if ext == ".zip":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            files = [f for f in z.infolist() if not f.is_dir()]
            return {"rows": [[f.filename[:400], f"{f.file_size:,} B"] for f in files[:500]], "limited": len(files) > 500}
    if ext in {".xls", ".xlsx"}:
        if ext == ".xlsx":
            from openpyxl import load_workbook

            tabular._zip_guard(data).close()
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
            try:
                sheets = []
                limited = len(wb.worksheets) > 10
                for ws in wb.worksheets[:10]:
                    if (ws.max_column or 0) > 40 or (ws.max_row or 0) > 200:
                        limited = True
                    rows = list(islice(ws.values, 201))
                    sheets.append((ws.title, rows))
            finally:
                wb.close()
        else:
            sheets = [(f"{i + 1}-varaq", rows) for i, rows in enumerate(tabular._xls(data))]
            limited = len(sheets) > 10
        result = []
        budget = 500_000
        for title, raw in sheets[:10]:
            rows = []
            limited |= len(raw) > 200
            for row in raw[:200]:
                if budget <= 0:
                    limited = True
                    break
                limited |= len(row) > 40
                cells = ["" if v is None else str(v) for v in row[:40]]
                limited |= any(len(v) > 300 for v in cells)
                cells = [v[:300] for v in cells]
                budget -= sum(map(len, cells))
                if any(cells):
                    rows.append(cells)
            result.append({"name": title, "rows": rows})
        return {"sheets": result, "limited": limited,
                "formulas": any(v.startswith("=") for s in result for row in s["rows"] for v in row)}
    if ext in {".docx", ".odt"}:
        with tabular._zip_guard(data) as z:
            path = "word/document.xml" if ext == ".docx" else "content.xml"
            if z.getinfo(path).file_size > 16 * 1024**2:
                raise ValueError
            tree = ET.fromstring(z.read(path))
            text = "\n".join("".join(p.itertext()) for p in tree.iter() if p.tag.endswith(("}p", "}h")))
    elif ext == ".txt":
        text = tabular._decode(data)
    elif ext == ".doc":
        text = _word(data)
    else:
        raise ValueError
    return {"text": text[:500_000].strip(), "limited": len(text) > 500_000}
