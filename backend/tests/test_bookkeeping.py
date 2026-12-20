"""Buxgalter tavsiyasidagi hisoblar: bo'nak (4310), avans (4210), xodim qarzi (4710), kamomad (5910 → 4710/4860/9430),
asosiy vositalar (01xx/0200), materiallar (1010/1080), umidsiz qarz (4910), tovar hisobi almashuvi (2920 ↔ 2810),
oy yopilishi, hisobot to'plami va Telegram orqali kirish."""

from datetime import date, timedelta

from conftest import fund, make_product, receive
from test_integrity import integrity_ok

from app.routers import telegram_auth


def last_month() -> str:
    first = date.today().replace(day=1)
    prev = first - timedelta(days=1)
    return f"{prev:%Y-%m}"


async def balance(client, h, code: str) -> int:
    res = await client.get(
        f"/api/accounting/account/{code}", params={"from": f"{date.today().year - 1}-01-01"}, headers=h
    )
    assert res.status_code == 200, res.text
    return res.json()["closing"]


async def test_supplier_prepayment_and_offset(client, owner):
    await fund(client, owner)
    sup = (await client.post("/api/suppliers", json={"name": "VetFarm"}, headers=owner)).json()
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "supplier_payment", "amount": 300_000, "method": "cash", "supplierId": sup["id"]},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    assert await balance(client, owner, "4310") == 300_000
    assert await balance(client, owner, "6010") == 0
    p = await make_product(client, owner)
    await receive(client, owner, p, 10, 42_000, supplier_id=sup["id"])  # 420 000: 300 000 bo'nakdan yopiladi
    assert await balance(client, owner, "4310") == 0
    assert await balance(client, owner, "6010") == -120_000
    assert await balance(client, owner, "2920") == 420_000
    await integrity_ok(client, owner)


async def test_advance_offset_by_payroll(client, owner, payroll_enabled):
    groups = (await client.get("/api/accounting/groups", headers=owner)).json()["groups"]
    assert [g["key"] for g in groups] == ["goods", "staff", "partners", "taxes", "losses"]
    await fund(client, owner)
    emp = (
        await client.post("/api/payroll/employees", json={"fullName": "Ali", "salary": 3_000_000}, headers=owner)
    ).json()
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "advance", "amount": 500_000, "method": "cash", "employeeId": emp["id"]},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    assert await balance(client, owner, "4210") == 500_000
    run = (await client.post("/api/payroll/runs", json={"period": last_month()}, headers=owner)).json()
    r = await client.post(f"/api/payroll/runs/{run['id']}/post", headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "4210") == 0
    e = (await client.get(f"/api/payroll/employees/{emp['id']}", headers=owner)).json()
    assert e["advance"] == 0
    assert e["balance"] == run["netTotal"] - 500_000
    await integrity_ok(client, owner)


async def test_shortage_flow(client, owner, payroll_enabled):
    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 4, 40_000)
    batch = (await client.get("/api/batches", params={"productId": p["id"]}, headers=owner)).json()
    batch_id = (batch["items"] if isinstance(batch, dict) else batch)[0]["id"]
    r = await client.post(
        "/api/writeoffs",
        json={"reason": "lost", "lines": [{"batchId": batch_id, "qty": 50}], "note": "Javondan yo'qoldi"},
        headers=owner,
    )
    assert r.status_code == 201, r.text
    assert await balance(client, owner, "5910") == 40_000
    items = (await client.get("/api/accounting/shortages", headers=owner)).json()["items"]
    assert len(items) == 1 and items[0]["left"] == 40_000
    emp = (await client.post("/api/payroll/employees", json={"fullName": "Vali"}, headers=owner)).json()
    sid = items[0]["id"]
    r = await client.post(
        f"/api/accounting/shortages/{sid}/resolve",
        json={"kind": "employee", "amount": 30_000, "employeeId": emp["id"]},
        headers=owner,
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"/api/accounting/shortages/{sid}/resolve", json={"kind": "expense", "amount": 10_000}, headers=owner
    )
    assert r.json()["status"] == "closed"
    assert await balance(client, owner, "5910") == 0
    assert await balance(client, owner, "4710") == 30_000
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "employee_repay", "amount": 40_000, "method": "cash", "employeeId": emp["id"]},
        headers=owner,
    )
    assert r.status_code == 422  # qarzidan ko'p emas
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "employee_repay", "amount": 30_000, "method": "cash", "employeeId": emp["id"]},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    assert await balance(client, owner, "4710") == 0
    await integrity_ok(client, owner)


async def test_assets_depreciation_and_close(client, owner):
    await fund(client, owner)
    acquired = (date.today().replace(day=1) - timedelta(days=40)).isoformat()  # o'tgan oydan oldingi oy
    r = await client.post(
        "/api/accounting/assets",
        json={"name": "Muzlatkich", "account": "0130", "cost": 6_000_000, "lifeMonths": 60, "acquiredAt": acquired},
        headers=owner,
    )
    assert r.status_code == 201, r.text
    r = await client.post("/api/accounting/close", json={"period": last_month()}, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["summary"]["depreciation"] == 100_000
    # Qayta yopish ikki marta yozmaydi
    r = await client.post("/api/accounting/close", json={"period": last_month()}, headers=owner)
    assert r.json()["summary"]["depreciation"] == 0
    assert await balance(client, owner, "0200") == -100_000
    r = await client.post("/api/accounting/close", json={"period": f"{date.today():%Y-%m}"}, headers=owner)
    assert r.status_code == 409  # oy tugamagan
    # Materiallar: sotib olish va sarflash
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "material", "amount": 200_000, "method": "cash", "account": "1010", "note": "Paketlar"},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    r = await client.post("/api/accounting/materials/use", json={"account": "1010", "amount": 50_000}, headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "1010") == 150_000
    asset = (await client.get("/api/accounting/assets", headers=owner)).json()["items"][0]
    r = await client.post(f"/api/accounting/assets/{asset['id']}/dispose", json={"price": 1_000_000}, headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "0130") == 0
    await integrity_ok(client, owner)
    groups = (await client.get("/api/accounting/groups", headers=owner)).json()["groups"]
    assert [g["key"] for g in groups] == ["goods", "partners", "taxes", "losses"]
    ov = (await client.get("/api/accounting/overview", headers=owner)).json()
    assert ov["previousClosed"] is True


async def test_bad_debt_and_stock_account_switch(client, owner):
    await fund(client, owner)
    c = (await client.post("/api/customers", json={"name": "Fermer", "openingDebt": 250_000}, headers=owner)).json()
    r = await client.post(f"/api/accounting/doubtful/{c['id']}/write-off", json={}, headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "4010") == 0
    p = await make_product(client, owner)
    await receive(client, owner, p, 2, 40_000)
    r = await client.patch("/api/settings/accounting", json={"stockAccount": "2810"}, headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "2920") == 0
    assert await balance(client, owner, "2810") == 80_000
    await receive(client, owner, p, 1, 40_000)
    assert await balance(client, owner, "2810") == 120_000
    await integrity_ok(client, owner)
    for fmt, magic in (("pdf", b"%PDF-"), ("xlsx", b"PK")):
        r = await client.get("/api/accounting/pack", params={"format": fmt}, headers=owner)
        assert r.status_code == 200, r.text
        assert r.content.startswith(magic)


async def test_telegram_login(client, owner, monkeypatch):
    r = await client.get("/api/auth/telegram/config")
    assert r.json()["enabled"] is False
    r = await client.patch(
        "/api/settings/telegram", json={"clientId": "9078925086", "clientSecret": "s3cret"}, headers=owner
    )
    assert r.status_code == 200, r.text
    assert r.json()["clientSecret"] == "••••"
    assert (await client.get("/api/settings", headers=owner)).json()["telegram"]["clientSecret"] == "••••"
    assert (await client.get("/api/auth/telegram/config")).json()["enabled"] is True
    r = await client.post("/api/auth/telegram/start", json={"redirectUri": "https://evil.example/cb"})
    assert r.status_code == 422
    r = await client.post("/api/auth/telegram/start", json={})
    assert r.status_code == 200, r.text
    start = r.json()
    assert start["url"].startswith("https://oauth.telegram.org/auth?client_id=9078925086")
    assert "code_challenge_method=S256" in start["url"]

    async def fake_exchange(session, p, code):
        assert p.redirect_uri == start["redirectUri"] and code == "abc123"
        return {"id": 111, "name": "Ega"}  # conftest: OWNER_TELEGRAM_ID=111

    monkeypatch.setattr(telegram_auth, "_exchange", fake_exchange)
    r = await client.post("/api/auth/telegram/finish", json={"code": "abc123", "state": start["state"]})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["role"] == "owner"
    # state bir martalik
    r = await client.post("/api/auth/telegram/finish", json={"code": "abc123", "state": start["state"]})
    assert r.status_code == 401
    # Biriktirilmagan akkaunt
    start = (await client.post("/api/auth/telegram/start", json={})).json()

    async def stranger(session, p, code):
        return {"id": 999, "name": "Begona"}

    monkeypatch.setattr(telegram_auth, "_exchange", stranger)
    r = await client.post("/api/auth/telegram/finish", json={"code": "abc123", "state": start["state"]})
    assert r.status_code == 403
    assert "999" in r.json()["detail"]


async def test_telegram_remembers_account(client, owner, monkeypatch):
    """Telegram orqali kirgan: chiqib, qayta kirsa — o'sha hisob; sessiya eslab qolinadi va o'zi uzayadi."""
    import jwt as pyjwt

    from app.routers import auth as auth_router

    await client.patch(
        "/api/settings/telegram", json={"clientId": "9078925086", "clientSecret": "s3cret"}, headers=owner
    )
    # Kassirni yaratib, profilidan Telegram'ni biriktiramiz (link)
    r = await client.post(
        "/api/staff",
        json={"username": "kassir1", "password": "Kassir-parol-77", "fullName": "Kassir", "role": "cashier"},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    tok = (await client.post("/api/auth/login", json={"username": "kassir1", "password": "Kassir-parol-77"})).json()
    cashier = {"Authorization": f"Bearer {tok['accessToken']}"}
    start = (await client.post("/api/auth/telegram/link/start", json={}, headers=cashier)).json()

    async def as_222(session, p, code):
        return {"id": 222, "name": "Kassir TG"}

    monkeypatch.setattr(telegram_auth, "_exchange", as_222)
    r = await client.post(
        "/api/auth/telegram/finish", json={"code": "c0de", "state": start["state"]}, headers=cashier
    )
    assert r.status_code == 200 and r.json()["linked"] is True
    # Birinchi Telegram kirishi: login/parolni hali o'zi yaratmagan — avval yaratadi (30 daqiqalik cheklangan token)
    start = (await client.post("/api/auth/telegram/start", json={})).json()
    r = await client.post("/api/auth/telegram/finish", json={"code": "c0de", "state": start["state"]})
    assert r.status_code == 200 and r.json()["setupRequired"] is True
    setup = {"Authorization": f"Bearer {r.json()['accessToken']}"}
    r = await client.post("/api/auth/setup", json={"username": "kassir1", "password": "Kassir-parol-77"}, headers=setup)
    assert r.status_code == 200, r.text
    # Chiqish (token o'chiriladi) va Telegram orqali qayta kirish — ikki marta ham o'sha hisob
    for _ in range(2):
        start = (await client.post("/api/auth/telegram/start", json={})).json()
        r = await client.post("/api/auth/telegram/finish", json={"code": "c0de", "state": start["state"]})
        assert r.status_code == 200, r.text
        assert r.json()["user"]["username"] == "kassir1"
        claims = pyjwt.decode(r.json()["accessToken"], options={"verify_signature": False})
        assert claims["rem"] is True and claims["exp"] - claims["iat"] >= 29 * 24 * 3600
    # Kirish holati bazada saqlanadi (server qayta ishga tushsa ham yo'qolmaydi)
    from app.db import SessionLocal
    from app.models import OAuthState

    start = (await client.post("/api/auth/telegram/start", json={})).json()
    async with SessionLocal() as s:
        assert await s.get(OAuthState, start["state"]) is not None
    # Yangilash: 12 soatdan keyin yangi token beriladi
    headers = {"Authorization": f"Bearer {r.json()['accessToken']}"}
    assert (await client.post("/api/auth/refresh", headers=headers)).json() == {"refreshed": False}
    real = auth_router.now_ts
    monkeypatch.setattr(auth_router, "now_ts", lambda: real() + 13 * 3600)
    r = await client.post("/api/auth/refresh", headers=headers)
    assert r.json()["refreshed"] is True and r.json()["accessToken"]
    # PIN bilan kirish — bir smenalik, uzaytirilmaydi
    monkeypatch.setattr(auth_router, "now_ts", real)
    pw = (
        await client.post(
            "/api/auth/login", json={"username": "kassir1", "password": "Kassir-parol-77", "remember": False}
        )
    ).json()
    claims = pyjwt.decode(pw["accessToken"], options={"verify_signature": False})
    assert claims["rem"] is False and claims["exp"] - claims["iat"] <= 15 * 3600


async def test_payroll_deduction_after_tax(client, owner, payroll_enabled):
    """Ushlanma yalpi ish haqini va soliq bazasini kamaytirmaydi: qo'lga beriladigan summadan ayriladi."""
    await fund(client, owner)
    emp = (
        await client.post("/api/payroll/employees", json={"fullName": "Vali", "salary": 2_000_000}, headers=owner)
    ).json()
    run = (await client.post("/api/payroll/runs", json={"period": last_month()}, headers=owner)).json()
    line = next(x for x in run["lines"] if x["employeeId"] == emp["id"])
    r = await client.patch(
        f"/api/payroll/runs/{run['id']}", json={"lines": [{"id": line["id"], "deduction": 100_000}]}, headers=owner
    )
    assert r.status_code == 200, r.text
    line = next(x for x in r.json()["lines"] if x["employeeId"] == emp["id"])
    assert line["gross"] == 2_000_000
    assert line["pit"] == 2_000_000 * 12 // 100
    assert line["net"] == 2_000_000 - line["pit"] - 100_000
    # Qo'lga beriladigandan katta ushlanma rad etiladi
    r = await client.patch(
        f"/api/payroll/runs/{run['id']}", json={"lines": [{"id": line["id"], "deduction": 1_900_000}]}, headers=owner
    )
    assert r.status_code == 422
    r = await client.post(f"/api/payroll/runs/{run['id']}/post", headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "9390") == -100_000  # jarima / zararni qoplash — daromad
    e = (await client.get(f"/api/payroll/employees/{emp['id']}", headers=owner)).json()
    assert e["balance"] == line["net"]
    await integrity_ok(client, owner)


async def test_payroll_expense_account_by_role(client, owner, payroll_enabled):
    """Savdo xodimining ish haqi 9410 ga, ma'muriy xodimniki 9420 ga yoziladi."""
    await fund(client, owner)
    seller = {"fullName": "Sotuvchi", "salary": 1_000_000, "expenseAccount": "9410"}
    assert (await client.post("/api/payroll/employees", json=seller, headers=owner)).json()["expenseAccount"] == "9410"
    await client.post("/api/payroll/employees", json={"fullName": "Hisobchi", "salary": 2_000_000}, headers=owner)
    run = (await client.post("/api/payroll/runs", json={"period": last_month()}, headers=owner)).json()
    assert (await client.post(f"/api/payroll/runs/{run['id']}/post", headers=owner)).status_code == 200
    social = 12 / 100
    assert await balance(client, owner, "9410") == int(1_000_000 * (1 + social))
    assert await balance(client, owner, "9420") == int(2_000_000 * (1 + social))
    await integrity_ok(client, owner)
