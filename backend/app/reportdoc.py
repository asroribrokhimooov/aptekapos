"""Hisobot hujjati: bitta tuzilma — uch ko'rinish (Telegram matni, Excel, PDF).

Hisobot quruvchi (app.routers.service_reports) faqat ``Report`` ni to'ldiradi; uni qanday ko'rsatish shu yerda.
Shu sababli matn, Excel va PDF dagi raqamlar doim bir xil bo'ladi.
"""

import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import partial
from html import escape as _escape
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app import xlsx

escape = partial(_escape, quote=False)  # Telegram matnida apostrof shundayligicha qoladi
logging.getLogger("fontTools").setLevel(logging.WARNING)  # har PDF da yuzlab qator yozmasin
FONTS = Path(__file__).parent / "fonts"
MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]
NUMERIC = ("money", "int", "num", "pct")
TEXT_LIMIT = 3800  # Telegram: 4096 belgi (HTML teglari bilan)
PDF_ROW_LIMIT = 1500  # juda uzun ro'yxat PDF da qisqartiriladi — to'liq ro'yxat Excel faylda


@dataclass
class Stat:
    label: str
    value: object
    kind: str = "money"  # money | int | num | pct | text | date
    hint: str = ""  # masalan, oldingi davrga nisbatan o'zgarish


@dataclass
class Stats:
    title: str
    items: list[Stat]


@dataclass
class Table:
    title: str
    columns: list[tuple[str, str]]  # (sarlavha, tur)
    rows: list[list]
    totals: list | None = None
    text: list[int] | None = None  # Telegram matnida ko'rsatiladigan ustunlar; None — matnda yo'q (faqat faylda)
    text_limit: int = 10
    text_last: bool = False  # matnda oxirgi qatorlar (eng yangisi tepada) ko'rsatiladi


_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\ufffe\uffff\ud800-\udfff]+")


def clean(v) -> str:
    """Fayllar uchun xavfsiz matn: boshqaruv belgilari Excel va PDF ni buzadi."""
    return _CONTROL.sub(" ", str(v)).strip()


@dataclass
class Report:
    key: str
    icon: str
    title: str
    d1: date
    d2: date
    pharmacy: dict = field(default_factory=dict)
    blocks: list = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    generated: datetime = field(default_factory=datetime.now)
    period_text: str = ""  # davr o'rniga boshqa yozuv (masalan, «Holat: 04.12.2026»)

    @property
    def period(self) -> str:
        return self.period_text or period_label(self.d1, self.d2)

    @property
    def filename(self) -> str:
        return f"{self.key}-{self.d1:%Y%m%d}" + ("" if self.d1 == self.d2 else f"-{self.d2:%Y%m%d}")


def period_label(d1: date, d2: date) -> str:
    if d1 == d2:
        return f"{d1:%d.%m.%Y}"
    return f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y} ({(d2 - d1).days + 1} kun)"


def month_label(d: date) -> str:
    return f"{MONTHS[d.month - 1]} {d.year}"


def _num(v) -> str:
    v = v or 0
    if isinstance(v, float) and not v.is_integer():
        s = f"{v:,.2f}".rstrip("0").rstrip(".")
    else:
        s = f"{int(v):,}"
    return s.replace(",", " ").replace("-", "−")


def fmt(value, kind: str, *, unit: bool = False) -> str:
    if value is None or value == "":
        return "—"
    if kind == "money":
        return _num(value) + (" so'm" if unit else "")
    if kind in ("int", "num"):
        return _num(value)
    if kind == "pct":
        return f"{float(value):.1f}%".replace("-", "−")
    if kind == "datetime" and isinstance(value, datetime):
        return f"{value:%d.%m.%Y %H:%M}"
    if kind == "date" and isinstance(value, date):
        return f"{value:%d.%m.%Y}"
    return clean(value)


def delta(cur: int | float, prev: int | float) -> str:
    """Oldingi davrga nisbatan o'zgarish: ▲ +12% / ▼ −8%."""
    if not prev or prev <= 0:
        return ""
    p = (cur - prev) / prev * 100
    if abs(p) < 0.5:
        return "≈ 0%"
    return f"▲ +{p:.0f}%" if p > 0 else f"▼ −{abs(p):.0f}%"


# ---------------------------------------------------------------- Telegram matni (HTML)


def to_text(r: Report) -> str:
    head = [f"{r.icon} <b>{escape(r.title)}</b>", f"📅 {r.period}"]
    body: list[str] = []
    truncated = False
    for b in r.blocks:
        part: list[str] = [""]
        if isinstance(b, Stats):
            part.append(f"<b>{escape(b.title)}</b>")
            for s in b.items:
                hint = f"  <i>{escape(s.hint)}</i>" if s.hint else ""
                part.append(f"{escape(s.label)}: <b>{escape(fmt(s.value, s.kind, unit=True))}</b>{hint}")
        elif isinstance(b, Table) and b.text is not None:
            more = len(b.rows) - b.text_limit
            part.append(
                f"<b>{escape(b.title)}</b>"
                + (f" <i>({'oxirgi' if b.text_last else 'birinchi'} {b.text_limit} ta)</i>" if more > 0 else "")
            )
            if not b.rows:
                part.append("<i>Ma'lumot yo'q</i>")
            shown = b.rows[: -b.text_limit - 1 : -1] if b.text_last else b.rows[: b.text_limit]
            for i, row in enumerate(shown, 1):
                first, *rest = b.text
                label = escape(fmt(row[first], b.columns[first][1]))
                cells = [c for c in rest if row[c] not in (None, "")]
                vals = ""
                for n, c in enumerate(cells):
                    name, kind = b.columns[c]
                    value = escape(fmt(row[c], kind, unit=n == 0))
                    if name == "Birlik":  # miqdordan keyin: «5 dona»
                        vals += f" {value}"
                        continue
                    if n or kind in ("int", "num"):
                        value = f"{escape(name if name.isupper() else name[:1].lower() + name[1:])} {value}"
                    vals += f" · {value}" if n else value
                part.append(f"{i}. {label}" + (f" — {vals}" if vals else ""))
            if more > 0:
                part.append(f"<i>… yana {more} ta — to'liq ro'yxat PDF/Excel faylda</i>")
        else:
            continue
        chunk = "\n".join(part)
        if len("\n".join(head + body)) + len(chunk) > TEXT_LIMIT:
            truncated = True
            break
        body.append(chunk)
    tail = [""] + [f"ℹ️ {escape(n)}" for n in r.notes] if r.notes else []
    if truncated or any(isinstance(b, Table) and b.text is None for b in r.blocks):
        tail.append("\n📎 <i>To'liq hisobot (barcha jadvallar) — PDF va Excel faylda.</i>")
    text = "\n".join(head + body + tail)
    return text if len(text) <= 4000 else text[:3990].rsplit("\n", 1)[0] + "\n…"


def short(s: str, n: int = 180) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------- Excel


HEAD_FILL = PatternFill("solid", fgColor="ECEAE6")
SECTION_FILL = PatternFill("solid", fgColor="F5F4F1")
THIN = Side(style="thin", color="D6D3CD")
XL_FORMAT = {"money": "#,##0", "int": "#,##0", "num": "#,##0.##", "pct": '0.0"%"'}


def _xl_value(v, kind: str):
    if v is None:
        return None
    if kind in NUMERIC:
        if isinstance(v, int | float):
            return int(v) if kind in ("money", "int") and float(v).is_integer() else v
        return v
    if kind in ("date", "datetime") and isinstance(v, date):
        return v
    return clean(v)


def _xl_text(cell, text) -> None:
    """Matn doim matn bo'lib qoladi: «=» bilan boshlangan nom formulaga aylanmaydi."""
    cell.value = clean(text)
    cell.data_type = "s"


def _xl_cell(ws, row: int, col: int, v, kind: str, *, bold: bool = False):
    cell = ws.cell(row=row, column=col)
    value = _xl_value(v, kind)
    if isinstance(value, str):
        _xl_text(cell, value)
    else:
        cell.value = value
    if kind in XL_FORMAT and isinstance(cell.value, int | float):
        cell.number_format = "#,##0" if kind == "num" and isinstance(cell.value, int) else XL_FORMAT[kind]
        cell.alignment = Alignment(horizontal="right")
    elif kind == "date" and isinstance(cell.value, date):
        cell.number_format = "dd.mm.yyyy"
        cell.alignment = Alignment(horizontal="center")
    elif kind == "datetime" and isinstance(cell.value, datetime):
        cell.number_format = "dd.mm.yyyy hh:mm"
        cell.alignment = Alignment(horizontal="center")
    if bold:
        cell.font = Font(bold=True)
    return cell


def _xl_head(ws, r: Report, subtitle: str) -> int:
    ws.cell(row=1, column=1, value=subtitle).font = Font(bold=True, size=14)
    info = r.pharmacy.get("name") or ""
    if r.pharmacy.get("inn"):
        info += f" · STIR {r.pharmacy['inn']}"
    cell = ws.cell(row=2, column=1)
    _xl_text(cell, info)
    cell.font = Font(color="5E5B55")
    ws.cell(row=3, column=1, value=f"Davr: {r.period}").font = Font(color="5E5B55")
    ws.cell(row=4, column=1, value=f"Tuzildi: {r.generated:%d.%m.%Y %H:%M} · {xlsx.BRAND}").font = Font(
        color="8A867E", size=9
    )
    xlsx.add_logo(ws, "H1", 48)  # rasm katakni egallamaydi — jadval tuzilmasi o'zgarmaydi
    return 6


def _sheet_name(title: str, used: set[str]) -> str:
    base = "".join(ch for ch in title if ch not in "[]:*?/\\").strip()[:31].strip("' ") or "Jadval"
    name, n = base, 2
    while name.lower() in used:
        suffix = f" ({n})"
        name, n = base[: 31 - len(suffix)] + suffix, n + 1
    used.add(name.lower())
    return name


def _fit(ws, widths: dict[int, int], landscape: bool) -> None:
    for c, w in widths.items():
        ws.column_dimensions[get_column_letter(c)].width = max(10, min(60, w + 2))
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def to_xlsx(r: Report) -> bytes:
    wb = Workbook()
    ws = wb.active
    used: set[str] = set()
    ws.title = _sheet_name("Umumiy", used)
    row = _xl_head(ws, r, r.title)
    widths = {1: 30, 2: 18, 3: 14}
    stats = [b for b in r.blocks if isinstance(b, Stats)]
    tables = [b for b in r.blocks if isinstance(b, Table)]
    for b in stats:
        c = ws.cell(row=row, column=1, value=b.title)
        c.font = Font(bold=True)
        for col in (1, 2, 3):
            ws.cell(row=row, column=col).fill = HEAD_FILL
        row += 1
        for s in b.items:
            ws.cell(row=row, column=1, value=s.label)
            _xl_cell(ws, row, 2, s.value, s.kind)
            if s.hint:
                ws.cell(row=row, column=3, value=s.hint).font = Font(color="5E5B55")
            for col in (1, 2, 3):
                ws.cell(row=row, column=col).border = Border(bottom=THIN)
            widths[1] = max(widths[1], len(s.label))
            widths[2] = max(widths[2], len(fmt(s.value, s.kind)))
            row += 1
        row += 1
    if tables:
        ws.cell(row=row, column=1, value="Jadvallar keyingi varaqlarda:").font = Font(color="5E5B55")
        for t in tables:
            row += 1
            ws.cell(row=row, column=1, value=f"• {t.title} ({len(t.rows)} qator)")
        row += 2
    for n in r.notes:
        ws.cell(row=row, column=1, value=n).font = Font(color="5E5B55")
        row += 1
    _fit(ws, widths, False)

    for t in tables:
        ws = wb.create_sheet(_sheet_name(t.title, used))
        row = _xl_head(ws, r, t.title)
        header = row
        widths = {}
        for c, (name, _) in enumerate(t.columns, 1):
            cell = ws.cell(row=row, column=c, value=name)
            cell.font = Font(bold=True)
            cell.fill = HEAD_FILL
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            cell.border = Border(bottom=THIN, top=THIN)
            widths[c] = len(name)
        for data in t.rows:
            row += 1
            for c, (v, (_, kind)) in enumerate(zip(data, t.columns, strict=False), 1):
                _xl_cell(ws, row, c, v, kind)
                widths[c] = max(widths[c], len(fmt(v, kind)))
        if not t.rows:
            row += 1
            ws.cell(row=row, column=1, value="Ma'lumot yo'q").font = Font(color="8A867E")
        if t.totals:
            row += 1
            for c, (v, (_, kind)) in enumerate(zip(t.totals, t.columns, strict=False), 1):
                cell = _xl_cell(ws, row, c, v, kind if c > 1 else "text", bold=True)
                cell.fill = SECTION_FILL
                cell.border = Border(top=THIN)
        if t.rows:
            last = header + len(t.rows)
            ws.auto_filter.ref = f"A{header}:{get_column_letter(len(t.columns))}{last}"
        ws.freeze_panes = ws.cell(row=header + 1, column=2 if len(t.columns) > 4 else 1)
        ws.print_title_rows = f"{header}:{header}"
        _fit(ws, widths, len(t.columns) > 6)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- PDF


INK = (31, 30, 28)
MUTED = (110, 106, 99)
LINE = (214, 211, 205)
HEAD_BG = (236, 234, 230)
ZEBRA = (248, 247, 245)
ALIGN = {"money": "RIGHT", "int": "RIGHT", "num": "RIGHT", "pct": "RIGHT", "date": "CENTER", "datetime": "CENTER"}


class _Pdf(FPDF):
    def __init__(self, report: Report, landscape: bool):
        super().__init__(orientation="L" if landscape else "P", unit="mm", format="A4")
        self.report = report
        self.add_font("DejaVu", "", str(FONTS / "DejaVuSans.ttf"))
        self.add_font("DejaVu", "B", str(FONTS / "DejaVuSans-Bold.ttf"))
        self.set_margins(14, 14, 14)
        self.set_auto_page_break(True, margin=16)
        self.set_title(f"{report.title} — {report.period}")
        self.set_author(report.pharmacy.get("name") or xlsx.BRAND)
        self.set_creator(xlsx.BRAND)

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("DejaVu", "", 7.5)
        self.set_text_color(*MUTED)
        self.cell(
            0,
            4,
            short(clean(f"{self.report.pharmacy.get('name') or ''} · {self.report.title} · {self.report.period}"), 100),
        )
        self.ln(7)
        self.set_text_color(*INK)

    def footer(self):
        self.set_y(-11)
        self.set_font("DejaVu", "", 7.5)
        self.set_text_color(*MUTED)
        self.cell(0, 4, f"{xlsx.BRAND} · tuzildi {self.report.generated:%d.%m.%Y %H:%M}")
        self.set_x(self.l_margin)
        self.cell(0, 4, f"Sahifa {self.page_no()} / {{nb}}", align="R")
        self.set_text_color(*INK)

    def heading(self, text: str) -> None:
        if self.will_page_break(34):
            self.add_page()
        self.ln(3)
        self.set_font("DejaVu", "B", 11)
        self.cell(0, 6, text, new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)


def _widths(t: Table, total: float) -> list[float]:
    sample = t.rows[:300] + ([t.totals] if t.totals else [])
    raw = []
    for c, (name, kind) in enumerate(t.columns):
        longest = max([len(w) for w in name.split()] + [len(fmt(r[c], kind)) for r in sample if c < len(r)] + [4])
        raw.append(min(longest, 46 if kind == "text" else 16) + 2)
    k = total / sum(raw)
    return [w * k for w in raw]


def to_pdf(r: Report) -> bytes:
    landscape = any(isinstance(b, Table) and len(b.columns) > 7 for b in r.blocks)
    pdf = _Pdf(r, landscape)
    pdf.add_page()
    # Logotip va dastur nomi (o'ng yuqori burchakda)
    logo = xlsx.logo_bytes(160)
    if logo:
        pdf.image(io.BytesIO(logo), x=pdf.w - pdf.r_margin - 13, y=pdf.t_margin - 2, w=13, h=13)
    pdf.set_font("DejaVu", "B", 8)
    pdf.set_text_color(11, 59, 209)
    pdf.set_xy(pdf.w - pdf.r_margin - 40, pdf.t_margin + 11.5)
    pdf.cell(40, 4, xlsx.BRAND, align="R")
    pdf.set_text_color(*INK)
    pdf.set_xy(pdf.l_margin, pdf.t_margin)
    # Sarlavha
    pdf.set_font("DejaVu", "B", 17)
    pdf.multi_cell(pdf.w - pdf.l_margin - pdf.r_margin - 44, 8, r.title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 9.5)
    pdf.set_text_color(*MUTED)
    info = [r.pharmacy.get("name") or ""]
    if r.pharmacy.get("inn"):
        info.append(f"STIR {r.pharmacy['inn']}")
    if r.pharmacy.get("address"):
        info.append(r.pharmacy["address"])
    pdf.multi_cell(0, 5, short(clean(" · ".join(i for i in info if i))) or xlsx.BRAND, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(*INK)
    pdf.set_font("DejaVu", "B", 10)
    pdf.cell(0, 6, r.period if r.period_text else f"Davr: {r.period}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*LINE)
    pdf.line(pdf.l_margin, pdf.get_y() + 1.5, pdf.w - pdf.r_margin, pdf.get_y() + 1.5)
    pdf.ln(3)

    for b in r.blocks:
        if isinstance(b, Stats):
            pdf.heading(b.title)
            pdf.set_font("DejaVu", "", 9)
            with pdf.table(
                col_widths=(62, 30, 18),
                width=min(pdf.epw, 190),
                align="LEFT",
                first_row_as_headings=False,
                borders_layout="HORIZONTAL_LINES",
                text_align=("LEFT", "RIGHT", "RIGHT"),
                line_height=5.2,
                padding=(1.2, 1.5),
            ) as table:
                for s in b.items:
                    row = table.row()
                    row.cell(s.label)
                    row.cell(fmt(s.value, s.kind, unit=s.kind == "money"), style=FontFace(emphasis="BOLD"))
                    row.cell(s.hint, style=FontFace(color=MUTED))
        elif isinstance(b, Table):
            pdf.heading(f"{b.title} ({len(b.rows)})" if b.rows else b.title)
            if not b.rows:
                pdf.set_font("DejaVu", "", 9)
                pdf.set_text_color(*MUTED)
                pdf.cell(0, 5, "Ma'lumot yo'q", new_x="LMARGIN", new_y="NEXT")
                pdf.set_text_color(*INK)
                continue
            rows = b.rows[:PDF_ROW_LIMIT]
            pdf.set_font("DejaVu", "", 8 if len(b.columns) > 6 else 8.5)
            with pdf.table(
                col_widths=_widths(b, pdf.epw),
                width=pdf.epw,
                headings_style=FontFace(emphasis="BOLD", fill_color=HEAD_BG),
                cell_fill_color=ZEBRA,
                cell_fill_mode="ROWS",
                borders_layout="SINGLE_TOP_LINE",
                text_align=tuple(ALIGN.get(k, "LEFT") for _, k in b.columns),
                line_height=4.6,
                padding=(1, 1.4),
                repeat_headings=1,
            ) as table:
                head = table.row()
                for name, _ in b.columns:
                    head.cell(name)
                for data in rows:
                    row = table.row()
                    for v, (_, kind) in zip(data, b.columns, strict=False):
                        row.cell(short(fmt(v, kind)))
                if b.totals:
                    row = table.row()
                    for i, (_, kind) in enumerate(b.columns):
                        v = b.totals[i] if i < len(b.totals) else ""
                        row.cell(fmt(v, kind) if v not in (None, "") else "", style=FontFace(emphasis="BOLD"))
            if len(b.rows) > PDF_ROW_LIMIT:
                pdf.set_font("DejaVu", "", 8)
                pdf.set_text_color(*MUTED)
                pdf.cell(0, 5, f"… yana {len(b.rows) - PDF_ROW_LIMIT} qator — to'liq ro'yxat Excel faylda")
                pdf.ln(5)
                pdf.set_text_color(*INK)
    if r.notes:
        pdf.ln(4)
        pdf.set_font("DejaVu", "", 8.5)
        pdf.set_text_color(*MUTED)
        for n in r.notes:
            pdf.multi_cell(0, 4.5, f"• {n}", new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(*INK)
    return bytes(pdf.output())
