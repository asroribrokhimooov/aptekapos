"""Zaxira (bo'lim × format eksport, paketdan tiklash), korxona hujjatlari, majburiy hisobotlar kalendari."""

import io
import json
import zipfile
from datetime import date, datetime

from conftest import fund, make_product, make_user, receive
from openpyxl import load_workbook

from app import ledger, statutory
from app.db import SessionLocal

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


async def _sell(client, h, p, qty=2):
    unit = p["units"][-1]
    res = await client.post(
        "/api/pos/sales",
        json={
            "lines": [{"productId": p["id"], "unitId": unit["id"], "qty": qty}],
            "payments": {"cash": unit["price"] * qty},
        },
        headers=h,
    )
    assert res.status_code == 201, res.text
    return res.json()


async def _shop(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 10, 30000)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    sale = await _sell(client, owner, p)
    await client.post("/api/customers", json={"name": "Ferma Bahor", "phone": "+998901112233"}, headers=owner)
    return p, sale


async def test_manual_fiscal_without_scan_is_not_pending(client, owner):
    # Sukut bo'yicha skanerlash ixtiyoriy — fiskal cheksiz sotuv «urilmagan» navbatiga tushmaydi
    fresh = (await client.get("/api/settings", headers=owner)).json()
    assert fresh["fiscal"]["requireScan"] is False
    p, sale = await _shop(client, owner)
    assert sale["fiscal"]["status"] == "none"
    cur = (await client.get("/api/shifts/current", headers=owner)).json()
    assert cur["report"]["fiscalPending"]["count"] == 0
    settings = (await client.get("/api/settings", headers=owner)).json()
    assert settings["fiscal"]["requireScan"] is False and settings["pos"]["autoClose"] is True


async def test_export_single_and_package(client, owner):
    await _shop(client, owner)
    meta = (await client.get("/api/backup/meta", headers=owner)).json()
    assert [s["value"] for s in meta["sections"]] == ["kassa", "klientlar", "ombor", "hisobotlar", "hujjatlar"]

    res = await client.get("/api/backup/export", params={"sections": "kassa", "formats": "xlsx"}, headers=owner)
    assert res.status_code == 200, res.text
    assert "spreadsheetml" in res.headers["content-type"]
    wb = load_workbook(io.BytesIO(res.content))
    assert "Cheklar" in wb.sheetnames and "Chek qatorlari" in wb.sheetnames

    res = await client.get("/api/backup/export", params={"sections": "klientlar", "formats": "pdf"}, headers=owner)
    assert res.content.startswith(b"%PDF")

    res = await client.get(
        "/api/backup/export",
        params={"sections": "kassa,klientlar,ombor,hisobotlar", "formats": "xlsx,pdf,csv,html,json"},
        headers=owner,
    )
    assert res.status_code == 200, res.text
    z = zipfile.ZipFile(io.BytesIO(res.content))
    names = set(z.namelist())
    assert {"Kassa/kassa.xlsx", "Kassa/kassa.pdf", "Kassa/kassa.html", "Kassa/kassa.json", "Ombor/ombor.xlsx"} <= names
    assert "Klientlar/csv/mijozlar.csv" in names and "manifest.json" in names
    assert not any(n.startswith("baza/") for n in names)
    csv_text = z.read("Klientlar/csv/mijozlar.csv").decode("utf-8-sig")
    assert "Ferma Bahor" in csv_text and csv_text.splitlines()[0].startswith("ID;")
    data = json.loads(z.read("Kassa/kassa.json"))
    assert len(data["tables"]["Cheklar"]) == 1

    bad = await client.get("/api/backup/export", params={"sections": "yoq"}, headers=owner)
    assert bad.status_code == 422
    cashier = await make_user(client, owner, "kassir1", "cashier", "7391")
    assert (await client.get("/api/backup/export", headers=cashier)).status_code == 403


async def test_full_backup_restore_continues(client, owner):
    p, sale = await _shop(client, owner)
    await client.post(
        "/api/documents",
        data={"category": "charter", "title": "Ustav"},
        files={"file": ("ustav.pdf", PDF, "application/pdf")},
        headers=owner,
    )
    res = await client.get("/api/backup/export", params={"db": "true"}, headers=owner)
    assert res.status_code == 200, res.text
    package = res.content
    z = zipfile.ZipFile(io.BytesIO(package))
    manifest = json.loads(z.read("manifest.json"))
    assert manifest["db"]["path"] == "baza/uboxpos.db"
    assert any(n.startswith("Hujjatlar/fayllar/") and n.endswith(".pdf") for n in z.namelist())

    # Zaxiradan keyin yana ish qilindi — tiklangach o'sha holatga qaytishi kerak
    await _sell(client, owner, p, 1)
    assert (await client.get("/api/sales", headers=owner)).json()["total"] == 2

    check = await client.post(
        "/api/backup/restore/check", files={"file": ("z.zip", package, "application/zip")}, headers=owner
    )
    assert check.status_code == 200, check.text
    assert check.json()["sales"] == 1 and check.json()["documents"] == 1

    res = await client.post("/api/backup/restore", files={"file": ("z.zip", package, "application/zip")}, headers=owner)
    assert res.status_code == 200, res.text
    assert res.json()["safety"].startswith("oldin-tiklash-")
    # Tiklashdan oldingi barcha sessiyalar bekor bo'ladi
    assert (await client.get("/api/auth/me", headers=owner)).status_code == 401

    login = await client.post("/api/auth/login", json={"username": "admin", "password": "apteka-admin"})
    h = {"Authorization": f"Bearer {login.json()['accessToken']}"}
    sales = (await client.get("/api/sales", headers=h)).json()
    assert sales["total"] == 1 and sales["items"][0]["number"] == sale["number"]
    # Ochiq smena va raqamlash davom etadi
    cur = (await client.get("/api/shifts/current", headers=h)).json()
    assert cur and cur["status"] == "open"
    nxt = await _sell(client, h, p, 1)
    assert nxt["number"] != sale["number"]
    docs = (await client.get("/api/documents", headers=h)).json()["items"]
    assert [d["title"] for d in docs] == ["Ustav"]
    integrity = (await client.get("/api/accounting/integrity", headers=h)).json()
    assert integrity["ok"], integrity


async def test_restore_rejects_bad_files(client, owner):
    res = await client.post(
        "/api/backup/restore", files={"file": ("x.db", b"salom dunyo" * 10, "application/octet-stream")}, headers=owner
    )
    assert res.status_code == 422
    only_reports = (
        await client.get("/api/backup/export", params={"sections": "kassa", "formats": "csv"}, headers=owner)
    ).content
    res = await client.post(
        "/api/backup/restore", files={"file": ("k.zip", only_reports, "application/zip")}, headers=owner
    )
    assert res.status_code == 422 and "baza yo'q" in res.json()["detail"]


async def test_documents(client, owner):
    meta = (await client.get("/api/documents/meta", headers=owner)).json()
    assert {"charter", "founders", "contract", "license"} <= {c["value"] for c in meta["categories"]}
    res = await client.post(
        "/api/documents",
        data={
            "category": "contract",
            "title": "Yetkazib berish shartnomasi",
            "number": "12/2026",
            "party": "VetFarm MChJ",
            "validUntil": date.today().isoformat(),
        },
        files={"file": ("shartnoma.pdf", PDF, "application/pdf")},
        headers=owner,
    )
    assert res.status_code == 201, res.text
    doc = res.json()
    assert doc["expiresIn"] == 0 and doc["size"] == len(PDF)
    res = await client.post(
        "/api/documents",
        data={"category": "charter"},
        files={"file": ("x.html", b"<script>", "text/html")},
        headers=owner,
    )
    assert res.status_code == 422
    res = await client.post(
        "/api/documents",
        data={"category": "charter"},
        files={"file": ("x.pdf", b"not pdf", "application/pdf")},
        headers=owner,
    )
    assert res.status_code == 422

    listing = (await client.get("/api/documents", headers=owner)).json()
    assert listing["expiring"] == 1
    f = await client.get(f"/api/documents/{doc['id']}/file", headers=owner)
    assert f.content == PDF and f.headers["content-security-policy"] == "sandbox"

    upd = await client.post(
        f"/api/documents/{doc['id']}",
        data={"category": "contract", "title": "Shartnoma (yangi)"},
        files={"file": ("yangi.png", b"\x89PNG\r\n\x1a\n0000", "image/png")},
        headers=owner,
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["mime"] == "image/png" and upd.json()["validUntil"] is None

    pack = await client.get("/api/documents-pack.zip", headers=owner)
    assert pack.status_code == 200
    assert any(n.startswith("Shartnomalar/") for n in zipfile.ZipFile(io.BytesIO(pack.content)).namelist())

    cashier = await make_user(client, owner, "kassir2", "cashier", "7391")
    assert (await client.get("/api/documents", headers=cashier)).status_code == 403
    accountant = await make_user(client, owner, "buxgalter", "accountant")
    assert (await client.get("/api/documents", headers=accountant)).status_code == 200
    assert (await client.delete(f"/api/documents/{doc['id']}", headers=accountant)).status_code == 403
    assert (await client.delete(f"/api/documents/{doc['id']}", headers=owner)).status_code == 204


def test_due_dates_shift_from_weekend():
    assert statutory.work_day(date(2026, 11, 15)) == date(2026, 11, 16)  # yakshanba → dushanba
    p = statutory.month_period(2026, 12)
    assert statutory.KINDS["aylanma"].due(p) == date(2027, 1, 15)
    assert statutory.KINDS["moliyaviy"].due(statutory.year_period(2026)) == date(2027, 3, 1)
    assert statutory.parse_period("2026-Q3").end == date(2026, 9, 30)


async def test_statutory_calendar_and_reports(client, owner, payroll_enabled):
    await _shop(client, owner)
    year = date.today().year
    cal = (await client.get("/api/accounting/statutory", params={"year": year}, headers=owner)).json()
    keys = {i["key"] for i in cal["items"]}
    assert {"aylanma", "jshds", "moliyaviy", "aylanma-yillik", "jshds-yillik"} <= keys
    assert "qqs" not in keys  # aylanma soliq rejimida QQS hisoboti yo'q
    month = f"{date.today():%Y-%m}"
    item = next(i for i in cal["items"] if i["key"] == "aylanma" and i["period"] == month)
    assert item["status"] == "open" and item["due"] >= f"{month}-15"

    pdf = await client.get("/api/accounting/statutory/aylanma", params={"period": month}, headers=owner)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    xl = await client.get(
        "/api/accounting/statutory/moliyaviy", params={"period": str(year), "format": "xlsx"}, headers=owner
    )
    assert xl.status_code == 200
    assert "1-shakl" in " ".join(load_workbook(io.BytesIO(xl.content)).sheetnames)
    assert (
        await client.get("/api/accounting/statutory/aylanma", params={"period": str(year)}, headers=owner)
    ).status_code == 422

    # Tizim ishlatilishidan oldingi davrlar ko'rsatilmaydi
    assert not any(i["period"] == f"{year - 1}-12" for i in cal["items"])
    assert (
        await client.get("/api/accounting/statutory/pack", params={"year": year - 1}, headers=owner)
    ).status_code == 404
    async with SessionLocal() as session:  # tizim o'tgan yildan beri ishlatilgandek
        await ledger.post(
            session, "test", None, "eski qoldiq", [("5010", 1000, 0), ("8710", 0, 1000)], date=datetime(year - 1, 11, 1)
        )
        await session.commit()

    prev = f"{year - 1}-12"
    cal = (await client.get("/api/accounting/statutory", params={"year": year}, headers=owner)).json()
    assert next(i for i in cal["items"] if i["key"] == "aylanma" and i["period"] == prev)["status"] == "overdue"
    done = await client.post("/api/accounting/statutory/done", json={"key": "aylanma", "period": prev}, headers=owner)
    assert done.status_code == 200
    cal = (await client.get("/api/accounting/statutory", params={"year": year}, headers=owner)).json()
    assert next(i for i in cal["items"] if i["key"] == "aylanma" and i["period"] == prev)["status"] == "done"

    pack = await client.get("/api/accounting/statutory/pack", params={"year": year - 1}, headers=owner)
    assert pack.status_code == 200 and zipfile.ZipFile(io.BytesIO(pack.content)).namelist()
    cashier = await make_user(client, owner, "kassir3", "cashier", "7391")
    assert (await client.get("/api/accounting/statutory", headers=cashier)).status_code == 403
