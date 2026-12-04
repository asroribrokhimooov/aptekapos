"""Fiskal chek (ERA / PAX A930): QR-ni o'qish, sotuv va qaytarishga biriktirish, API rejimi, qaytarish yaxlitlashi."""

from datetime import timedelta

import httpx
import pytest
from conftest import fund, make_product, make_user, receive
from test_flow import trial_ok

from app import fiscal
from app.db import now  # noqa: E402

ERA_QR = "https://ofd.soliq.uz/check?t=UZ210317250177&r=145&c=20261123111832&s=905173425389"


@pytest.fixture(autouse=True)
async def _scan_required(client, owner):
    """Bu sinovlar QR skanerlash oqimini tekshiradi — sozlamada yoqiladi (standart: o'chiq)."""
    res = await client.patch("/api/settings/fiscal", json={"requireScan": True}, headers=owner)
    assert res.status_code == 200, res.text


def qr(n: int, sign: str, t: str = "UZ210317250177", when=None) -> str:
    return f"https://ofd.soliq.uz/check?t={t}&r={n}&c={(when or now()):%Y%m%d%H%M%S}&s={sign}"


async def test_parse_ofd_qr():
    r = fiscal.parse_ofd_qr(ERA_QR)
    assert r and r.number == "145" and r.sign == "905173425389" and r.terminal == "UZ210317250177"
    assert r.time and r.time.year == 2026 and r.time.hour == 11 and r.time.second == 32
    assert fiscal.parse_ofd_qr("000145").number == "145"
    assert fiscal.parse_ofd_qr("ofd.soliq.uz/epi?t=EP1&r=7&c=20240101000000&s=1").number == "7"
    assert fiscal.parse_ofd_qr("salom") is None
    assert fiscal.parse_ofd_qr("https://example.com/?x=1") is None
    assert fiscal.parse_ofd_qr("") is None


async def _sale(client, h, p, unit, qty, cash):
    res = await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": unit["id"], "qty": qty}], "payments": {"cash": cash}},
        headers=h,
    )
    assert res.status_code == 201, res.text
    return res.json()


async def test_manual_fiscal_flow(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner, name="Ketolayn", base="dona", base_price=1000, pack=None, barcode="222")
    unit = p["units"][0]
    await receive(client, owner, p, 10, 600)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)

    s1 = await _sale(client, owner, p, unit, 3, 3000)
    assert s1["fiscal"]["status"] == "pending"
    cur = (await client.get("/api/shifts/current", headers=owner)).json()
    assert cur["report"]["fiscalPending"] == {
        "count": 1,
        "total": 3000,
        "returnsCount": 0,
        "returnsTotal": 0,
        "required": True,
    }
    sale_qr = qr(145, "905173425389")
    dash = (await client.get("/api/dashboard", headers=owner)).json()["alerts"]
    assert dash["fiscalPending"] == 1
    pending = (await client.get("/api/sales", params={"fiscal": "pending"}, headers=owner)).json()
    assert [x["id"] for x in pending["items"]] == [s1["id"]]

    # Noto'g'ri skan
    res = await client.post(f"/api/pos/sales/{s1['id']}/fiscal", json={"scan": "salom"}, headers=owner)
    assert res.status_code == 422
    # ERA chekidagi QR skanerlandi
    res = await client.post(f"/api/pos/sales/{s1['id']}/fiscal", json={"scan": sale_qr}, headers=owner)
    assert res.status_code == 200, res.text
    f = res.json()["fiscal"]
    assert (f["status"], f["number"], f["sign"]) == ("done", "145", "905173425389")
    # Shu fiskal chek boshqa sotuvga biriktirilmaydi
    s2 = await _sale(client, owner, p, unit, 1, 1000)
    res = await client.post(f"/api/pos/sales/{s2['id']}/fiscal", json={"scan": sale_qr}, headers=owner)
    assert res.status_code == 409
    # Sotuvdan 3 soat oldin urilgan chek — tasdiq so'raladi
    old = qr(140, "777", when=now() - timedelta(hours=3))
    res = await client.post(f"/api/pos/sales/{s2['id']}/fiscal", json={"scan": old}, headers=owner)
    assert res.status_code == 428 and "Baribir" in res.json()["detail"]
    # FM ID sozlangan bo'lsa — boshqa apparat cheki qabul qilinmaydi
    await client.patch("/api/settings/fiscal", json={"fmId": "UZ210317250177"}, headers=owner)
    res = await client.post(f"/api/pos/sales/{s2['id']}/fiscal", json={"scan": qr(9, "888", t="UZ999")}, headers=owner)
    assert res.status_code == 409 and "boshqa kassa" in res.json()["detail"]
    # Urilmagan chek bekor qilinsa — fiskal kutilmaydi
    res = await client.post(f"/api/pos/sales/{s2['id']}/void", json={"reason": "xato"}, headers=owner)
    assert res.json()["fiscal"]["status"] == "none"
    assert (await client.get("/api/dashboard", headers=owner)).json()["alerts"]["fiscalPending"] == 0

    # Fiskal chek qaytarilsa — qaytarish ham ERA'da urilishi kerak
    res = await client.post(
        f"/api/pos/sales/{s1['id']}/return",
        json={"lines": [{"lineId": s1["lines"][0]["id"], "qty": 1}], "method": "cash"},
        headers=owner,
    )
    assert res.status_code == 200, res.text
    ret = res.json()["return"]
    assert ret["fiscal"]["status"] == "pending"
    assert (await client.get("/api/dashboard", headers=owner)).json()["alerts"]["fiscalReturnsPending"] == 1
    detail = (await client.get(f"/api/sales/{s1['id']}", headers=owner)).json()
    assert detail["returns"][0]["fiscal"]["status"] == "pending"
    back_qr = qr(146, "111222333444")
    res = await client.post(f"/api/pos/returns/{ret['id']}/fiscal", json={"scan": back_qr}, headers=owner)
    assert res.status_code == 200, res.text
    assert res.json()["fiscal"]["number"] == "146"
    pending = (await client.get("/api/sales/returns", params={"fiscal": "pending"}, headers=owner)).json()
    assert pending == []
    await trial_ok(client, owner)


async def test_partial_returns_sum_to_line_total(client, owner):
    """3 dona 100 so'mlik qator chegirma bilan 100 so'm: 1+1+1 qaytarilsa jami aniq 100 qaytadi (avval 99 edi)."""
    await fund(client, owner)
    p = await make_product(client, owner, name="Bitsinovet", base="dona", base_price=50, pack=None, barcode="333")
    unit = p["units"][0]
    await receive(client, owner, p, 10, 10)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    res = await client.post(
        "/api/pos/sales",
        json={
            "lines": [{"productId": p["id"], "unitId": unit["id"], "qty": 3, "discount": 50}],
            "payments": {"cash": 100},
        },
        headers=owner,
    )
    sale = res.json()
    assert sale["total"] == 100
    line_id = sale["lines"][0]["id"]
    got = 0
    for _ in range(3):
        res = await client.post(
            f"/api/pos/sales/{sale['id']}/return",
            json={"lines": [{"lineId": line_id, "qty": 1}], "method": "cash"},
            headers=owner,
        )
        assert res.status_code == 200, res.text
        got += res.json()["return"]["total"]
    assert got == 100
    await trial_ok(client, owner)


async def test_api_mode(client, owner, monkeypatch):
    calls: list[dict] = []
    real_post = httpx.AsyncClient.post

    async def fake_post(self, url, json=None, headers=None, **kw):
        if not str(url).startswith("https://era.example"):
            return await real_post(self, url, json=json, headers=headers, **kw)
        calls.append({"url": url, "json": json, "headers": headers})
        if len(calls) == 1:
            raise httpx.ConnectError("offline")
        n = len(calls)
        return httpx.Response(
            200, json={"data": {"qrUrl": f"https://ofd.soliq.uz/check?t=UZ1&r={n}&c=20261123120000&s=99{n}"}}
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    res = await client.patch(
        "/api/settings/fiscal", json={"mode": "api", "apiUrl": "https://era.example/api", "apiKey": "k"}, headers=owner
    )
    assert res.status_code == 200, res.text
    await fund(client, owner)
    p = await make_product(client, owner, name="Ivermek", base="dona", base_price=1000, pack=None, barcode="444")
    await receive(client, owner, p, 5, 500)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    sale = await _sale(client, owner, p, p["units"][0], 1, 1000)
    # Aloqa yo'q — sotuv saqlandi, fiskal "xato"
    assert sale["fiscal"]["status"] == "error" and "aloqa" in sale["fiscal"]["error"]
    assert calls[0]["headers"]["Authorization"] == "Bearer k"
    assert calls[0]["json"]["items"][0]["name"] == "Ivermek"
    # Qayta yuborish
    res = await client.post(f"/api/pos/sales/{sale['id']}/fiscal/send", headers=owner)
    f = res.json()["fiscal"]
    assert (f["status"], f["number"], f["sign"]) == ("done", "2", "992")
    # Qaytarish avtomatik yuboriladi, asl chekka havola bilan
    res = await client.post(f"/api/pos/sales/{sale['id']}/return", json={"method": "cash"}, headers=owner)
    assert res.json()["return"]["fiscal"]["status"] == "done"
    assert calls[-1]["json"]["type"] == "return"
    assert calls[-1]["json"]["refundOf"]["terminalId"] == "UZ1"
    # Kalit javobda yashirin
    settings = (await client.get("/api/settings", headers=owner)).json()
    assert settings["fiscal"]["apiKey"] == "••••"


async def test_settings_validation(client, owner):
    res = await client.patch("/api/settings/pos", json={"returnDays": "abc"}, headers=owner)
    assert res.status_code == 422
    res = await client.patch("/api/settings/notify", json={"dailyReportTime": "25:00"}, headers=owner)
    assert res.status_code == 422
    res = await client.patch("/api/settings/fiscal", json={"mode": "magic"}, headers=owner)
    assert res.status_code == 422
    res = await client.patch("/api/settings/pos", json={"returnDays": "7", "autoPrint": False}, headers=owner)
    assert res.status_code == 200 and res.json()["returnDays"] == 7
    res = await client.patch("/api/settings/notify", json={"dailyReportTime": "9:5"}, headers=owner)
    assert res.json()["dailyReportTime"] == "09:05"


async def test_sale_idempotent_and_concurrent(client, owner):
    """Qayta yuborilgan so'rov ikkinchi chek yaratmaydi; parallel sotuvda oxirgi dona ikki marta sotilmaydi."""
    import asyncio

    await fund(client, owner)
    p = await make_product(client, owner, name="Vitamin", base="dona", base_price=1000, pack=None, barcode="555")
    unit = p["units"][0]
    await receive(client, owner, p, 2, 500)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    body = {"lines": [{"productId": p["id"], "unitId": unit["id"], "qty": 1}], "payments": {"cash": 1000}}
    a = await client.post("/api/pos/sales", json={**body, "clientRef": "abc-1"}, headers=owner)
    b = await client.post("/api/pos/sales", json={**body, "clientRef": "abc-1"}, headers=owner)
    assert a.status_code == 201 and b.status_code == 201 and a.json()["id"] == b.json()["id"]
    prod = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()
    assert prod["stock"]["sellable"] == 1
    # Oxirgi 1 dona — ikki kassa bir vaqtda sotmoqchi
    r1, r2 = await asyncio.gather(
        client.post("/api/pos/sales", json={**body, "clientRef": "x1"}, headers=owner),
        client.post("/api/pos/sales", json={**body, "clientRef": "x2"}, headers=owner),
    )
    assert sorted([r1.status_code, r2.status_code]) == [201, 409], (r1.text, r2.text)
    prod = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()
    assert prod["stock"]["sellable"] == 0
    await trial_ok(client, owner)


async def test_scan_marking_code_with_slash(client, owner):
    p = await make_product(
        client, owner, name="Marked", base="dona", base_price=1000, pack=None, barcode="04780000000123"
    )
    code = "0104780000000123215abcDEF" + chr(29) + "91EE11" + chr(29) + "92ab/cd+ef=="
    res = await client.get("/api/pos/scan", params={"code": code}, headers=owner)
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["product"]["id"] == p["id"] and "/" in out["markingCode"] and chr(29) not in out["markingCode"]


async def test_backup(client, owner):
    res = await client.get("/api/settings/backup", headers=owner)
    assert res.status_code == 200 and res.content[:15] == b"SQLite format 3"


async def test_storekeeper_can_scan_but_not_sell(client, owner):
    await make_product(client, owner, name="Skan", base="dona", base_price=1000, pack=None, barcode="777")
    store = await make_user(client, owner, "ombor", "storekeeper")
    assert (await client.get("/api/pos/scan", params={"code": "777"}, headers=store)).status_code == 200
    assert (await client.get("/api/pos/scan/777", headers=store)).status_code == 200
    assert (await client.get("/api/pos/held", headers=store)).status_code == 403
