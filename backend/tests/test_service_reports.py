"""Telegram bot hisobotlari: har bo'lim × davr — matn, PDF, Excel; raqamlar panel bilan bir xil."""

import io
import re
from datetime import date, datetime, timedelta

from conftest import fund, make_product, make_user, receive
from openpyxl import load_workbook

from app import reportdoc
from app.db import SessionLocal, read_only, today
from app.reportdoc import Report, Stat, Stats, Table
from app.routers.service_reports import SECTIONS

SVC = {"X-Service-Token": "svc"}
NASTY = '=1+1 <b>&"Dori"</b> «Ё Ўғқҳ» 😀'


async def _seed(client, owner) -> None:
    await fund(client, owner)
    p = await make_product(client, owner, name=NASTY)
    sup = (await client.post("/api/suppliers", json={"name": "Vet <Ta'minot>"}, headers=owner)).json()
    await receive(client, owner, p, 10, 32000, supplier_id=sup["id"])
    cashier = await make_user(client, owner, "kassir", "cashier", pin="1234")
    assert (await client.post("/api/shifts/open", json={"openingCash": 0}, headers=cashier)).status_code == 201
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    s = await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 3}], "payments": {"cash": 126000}},
        headers=cashier,
    )
    assert s.status_code == 201, s.text
    r = await client.post(
        f"/api/pos/sales/{s.json()['id']}/return",
        json={"lines": [{"lineId": s.json()["lines"][0]["id"], "qty": 1}], "method": "cash", "reason": "test"},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    cats = (await client.get("/api/cash/categories", headers=owner)).json()
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "expense", "amount": 15000, "method": "cash", "categoryId": cats[0]["id"], "note": "=svet"},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text


def _balanced(html: str) -> bool:
    stack = []
    for close, tag in re.findall(r"<(/?)([a-z]+)>", html):
        if not close:
            stack.append(tag)
        elif not stack or stack.pop() != tag:
            return False
    return not stack


async def test_all_sections_all_formats(client, owner):
    await _seed(client, owner)
    t = today()
    spans = [(t, t), (t - timedelta(days=6), t), (t - timedelta(days=89), t), (t - timedelta(days=364), t)]
    for section in SECTIONS:
        for d1, d2 in spans:
            q = {"section": section, "from": d1.isoformat(), "to": d2.isoformat()}
            res = await client.get("/service/report", params=q, headers=SVC)
            assert res.status_code == 200, (section, res.text)
            text = res.json()["text"]
            assert 0 < len(text) <= 4096 and _balanced(text), section
            assert "<Ta" not in text and '<b>&"' not in text  # HTML xavfsiz

            pdf = await client.get("/service/report", params={**q, "format": "pdf"}, headers=SVC)
            assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-", section
            assert pdf.headers["content-type"] == "application/pdf"
            xl = await client.get("/service/report", params={**q, "format": "xlsx"}, headers=SVC)
            assert xl.status_code == 200, section
            wb = load_workbook(io.BytesIO(xl.content))
            for ws in wb:
                assert len(ws.title) <= 31
                for row in ws.iter_rows():
                    for c in row:
                        assert c.data_type != "f", (section, ws.title, c.coordinate, c.value)


async def test_numbers_match_panel(client, owner):
    await _seed(client, owner)
    t = today().isoformat()

    async def book(section: str):
        res = await client.get(f"/service/report?section={section}&from={t}&to={t}&format=xlsx", headers=SVC)
        wb = load_workbook(io.BytesIO(res.content))
        return wb, {r[0]: r[1] for r in wb["Umumiy"].iter_rows(min_row=6, max_col=2, values_only=True) if r[0]}

    _, kassa = await book("kassa")
    panel = (await client.get(f"/api/reports/sales?from={t}&to={t}", headers=owner)).json()["totals"]
    assert kassa["Sof sotuv"] == panel["net"] == 84000
    assert kassa["Yalpi foyda"] == panel["profit"]
    assert kassa["Xarajatlar"] == 15000
    _, bux = await book("bux")
    pnl = (await client.get(f"/api/accounting/pnl?from={t}&to={t}", headers=owner)).json()
    assert bux["Sof foyda"] == pnl["netProfit"]
    assert bux["Balans tengligi"].startswith("teng ✓")
    _, soliq = await book("soliq")
    tax = (await client.get("/api/taxes", headers=owner)).json()
    assert soliq["Hisoblangan jami"] == tax["total"]
    _, ombor = await book("ombor")
    value = (await client.get("/api/reports/batches-value", headers=owner)).json()
    assert ombor["Tannarxdagi qiymati"] == value["cost"]
    _, kirim = await book("kirim")
    assert kirim["Kirim jami"] == 320000 and kirim["Hujjatlar soni"] == 1
    _, xarajat = await book("xarajat")
    assert xarajat["Xarajatlar"] == 15000
    wb, _ = await book("smena")
    rows = list(wb["Smenalarda sotilgan tovarlar"].iter_rows(min_row=7, values_only=True))
    assert rows[0][1:] == (NASTY, "flakon", 3, 1, 84000)


async def test_report_errors(client, owner):
    assert (await client.get("/service/report")).status_code == 401
    for q in (
        "section=bad",
        "format=doc",
        "from=2026-02-02&to=2026-02-01",
        "from=0001-01-01&to=2026-01-01",
        "from=2005-01-01&to=2026-01-01",
        "from=9999-12-31&to=9999-12-31",
        "from=abc",
    ):
        assert (await client.get(f"/service/report?{q}", headers=SVC)).status_code == 422, q
    # Bo'sh baza va kelajakdagi davr ham ishlaydi
    for section in SECTIONS:
        for f in ("text", "pdf", "xlsx"):
            q = f"/service/report?section={section}&from=2030-01-01&to=2030-03-31&format={f}"
            assert (await client.get(q, headers=SVC)).status_code == 200, (section, f)
    assert (await client.get("/service/recipients", headers=SVC)).json() == {"ids": [111]}


async def test_report_does_not_block_cashier(client, owner):
    """Hisobot o'qiyotgan paytda boshqa tranzaksiya yozа oladi (yozish qulfi olinmaydi)."""
    from sqlalchemy import text

    async with SessionLocal() as reader, SessionLocal() as writer:
        await read_only(reader)
        await reader.execute(text("SELECT count(*) FROM products"))
        await writer.execute(text("UPDATE settings SET key = key"))
        await writer.commit()


def _big() -> Report:
    r = Report(
        "ombor", "📦", "Sinov", date(2026, 1, 1), date(2026, 12, 31), {"name": NASTY, "inn": "1", "address": "x" * 900}
    )
    r.blocks.append(
        Stats("Ko'rsatkichlar", [Stat("=Nomi", 5, hint="▲ +12%"), Stat("Bo'sh", None), Stat("%", -3.5, "pct")])
    )
    cols = [("Tovar", "text"), ("Muddati", "date"), ("Vaqt", "datetime"), ("Miqdor", "num"), ("Summa", "money"),
            ("Marja", "pct"), ("Izoh", "text"), ("Yana", "text"), ("Juda uzun ustun sarlavhasi", "text")]  # fmt: skip
    rows = [
        [f"{NASTY} {i} \x00\x07\x0b", date(2026, 1, 1), datetime(2026, 1, 1, 9, 5), i / 7, -i * 10**9, 1.25, "W" * 400, None, "=SUM(A1)"]
        for i in range(2200)
    ]  # fmt: skip
    r.blocks.append(
        Table(
            "Juda uzun jadval nomi: [a/b] * ? — o'ttiz bir belgidan uzun", cols, rows, totals=["Jami"], text=[0, 4, 1]
        )
    )
    r.blocks.append(Table("Juda uzun jadval nomi: [a/b] * ? — o'ttiz bir belgidan uzunroq", cols, [], text=[0]))
    r.notes = ["Izoh <b>"] * 3
    return r


def test_renderers_survive_anything():
    r = _big()
    text = reportdoc.to_text(r)
    assert len(text) <= 4096 and _balanced(text) and "&lt;b&gt;" in text
    wb = load_workbook(io.BytesIO(reportdoc.to_xlsx(r)))
    assert len(wb.sheetnames) == len({n.lower() for n in wb.sheetnames}) == 3
    ws = wb.worksheets[1]
    assert ws.max_row == 6 + 2200 + 1
    assert ws["I7"].value == "=SUM(A1)" and ws["I7"].data_type == "s"
    assert isinstance(ws["B7"].value, datetime) and ws["E8"].value == -(10**9)
    assert reportdoc.to_pdf(r)[:5] == b"%PDF-"


def test_text_labels():
    def text(rows, **kw):
        cols = [("Tovar", "text"), ("Miqdor", "num"), ("Birlik", "text"), ("Sotuv", "money")]
        t = Table("T", cols, rows, **kw)
        return reportdoc.to_text(Report("x", "📦", "T", date(2026, 1, 1), date(2026, 1, 1), blocks=[t]))

    assert "1. A — 1 000 so'm · miqdor 2 dona" in text([["A", 2, "dona", 1000]], text=[0, 3, 1, 2])
    assert "1. A — miqdor 0 dona" in text([["A", 0, "dona", 1]], text=[0, 1, 2])
    out = text([[str(i), i, "", i] for i in range(5)], text=[0, 3], text_limit=2, text_last=True)
    assert "(oxirgi 2 ta)" in out and "1. 4 — 4 so'm\n2. 3 — 3 so'm" in out and "yana 3 ta" in out
