"""Bo'lim hisobotlari (A–Z): har bir bo'lim JSON/PDF/Excel, raqamlar boshqa hisobotlar bilan bir xil."""

import io
from datetime import timedelta

from openpyxl import load_workbook
from test_service_reports import _seed

from app.db import today
from app.insights import SECTIONS, previous


async def test_every_section_every_format(client, owner):
    await _seed(client, owner)
    t = today()
    for key in SECTIONS:
        for d1 in (t, t - timedelta(days=29), t - timedelta(days=364)):
            q = {"from": d1.isoformat(), "to": t.isoformat()}
            r = await client.get(f"/api/reports/section/{key}", params=q, headers=owner)
            assert r.status_code == 200, (key, r.text)
            data = r.json()
            assert data["key"] == key and data["kpis"] and data["facts"], key
            for k in data["kpis"]:
                assert {"key", "label", "value", "kind", "prev"} <= set(k), key
            for s in data["series"]:
                assert len(s["points"]) == (t - d1).days + 1, key
                if "prev" in s:
                    assert len(s["prev"]) == len(s["points"])
            for b in data["breakdowns"]:
                assert all({"name", "value", "share"} <= set(row) for row in b["rows"])
            for tb in data["tables"]:
                assert all(len(row) == len(tb["columns"]) for row in tb["rows"]), (key, tb["key"])
                if tb["totals"]:
                    assert len(tb["totals"]) == len(tb["columns"]), (key, tb["key"])
            if data["heatmap"] is not None:
                assert len(data["heatmap"]) == 7 and all(len(row) == 24 for row in data["heatmap"])
            pdf = await client.get(f"/api/reports/section/{key}", params={**q, "format": "pdf"}, headers=owner)
            assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-", key
            xl = await client.get(f"/api/reports/section/{key}", params={**q, "format": "xlsx"}, headers=owner)
            assert xl.status_code == 200, key
            load_workbook(io.BytesIO(xl.content))
    assert (await client.get("/api/reports/section/nope", headers=owner)).status_code == 422


async def test_numbers_match_other_reports(client, owner):
    await _seed(client, owner)
    t = today().isoformat()
    q = {"from": t, "to": t}
    sec = (await client.get("/api/reports/section/sales", params=q, headers=owner)).json()
    old = (await client.get("/api/reports/sales", params={**q, "group": "day"}, headers=owner)).json()["totals"]
    k = {x["key"]: x["value"] for x in sec["kpis"]}
    assert k["net"] == old["net"] == 84000  # 3 × 42 000 sotildi, 1 tasi qaytdi
    assert k["profit"] == old["profit"]
    assert k["count"] == old["count"] == 1
    # Kunlik qator yig'indisi = KPI
    assert sum(p["value"] for p in sec["series"][0]["points"]) == k["net"]
    # Cheklar: issiqlik xaritasida bitta chek
    rec = (await client.get("/api/reports/section/receipts", params=q, headers=owner)).json()
    assert sum(map(sum, rec["heatmap"])) == 1
    # Pul: xarajat
    money = (await client.get("/api/reports/section/money", params=q, headers=owner)).json()
    exp = (await client.get("/api/reports/expenses", params=q, headers=owner)).json()["total"]
    assert {x["key"]: x["value"] for x in money["kpis"]}["expense"] == exp == 15000
    # Ombor qiymati = partiyalar qiymati hisoboti
    st = (await client.get("/api/reports/section/stock", params=q, headers=owner)).json()
    val = (await client.get("/api/reports/batches-value", headers=owner)).json()
    assert {x["key"]: x["value"] for x in st["kpis"]}["value"] == val["cost"]


def test_previous_period():
    from datetime import date

    assert previous(date(2026, 11, 1), date(2026, 11, 30)) == (date(2026, 10, 2), date(2026, 10, 31))
    assert previous(date(2026, 11, 5), date(2026, 11, 5)) == (date(2026, 11, 4), date(2026, 11, 4))
