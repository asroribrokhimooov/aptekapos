"""2026-12 audit tuzatishlari: PIN bilan kirish, sessiyalar, kechiktirilgan cheklar, kassir huquqlari,
tovar kartasi tekshiruvlari va soliq hisoblari."""

from datetime import date

from conftest import fund, make_product, make_user, receive

from app import throttle


async def test_pin_login_needs_username(client, owner):
    await make_user(client, owner, "kassir", "cashier", pin="2580")
    # Faqat PIN bilan kirib bo'lmaydi: login ham kerak (PIN kimga tegishli ekanini taxmin qilib bo'lmaydi)
    assert (await client.post("/api/auth/pin", json={"pin": "2580"})).status_code == 422
    r = await client.post("/api/auth/pin", json={"username": "KASSIR", "pin": "2580"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["username"] == "kassir"
    bad = await client.post("/api/auth/pin", json={"username": "kassir", "pin": "0000"})
    assert bad.status_code == 401 and bad.json()["detail"] == "Login yoki PIN noto'g'ri"
    # Mavjud bo'lmagan login ham xuddi shunday javob oladi
    ghost = await client.post("/api/auth/pin", json={"username": "yoq-odam", "pin": "2580"})
    assert ghost.status_code == 401 and ghost.json()["detail"] == bad.json()["detail"]


async def test_pin_throttle_is_per_login(client, owner):
    await make_user(client, owner, "kassir", "cashier", pin="2580")
    await make_user(client, owner, "kassir2", "cashier", pin="3691")
    for _ in range(5):
        assert (await client.post("/api/auth/pin", json={"username": "kassir", "pin": "1111"})).status_code == 401
    assert (await client.post("/api/auth/pin", json={"username": "kassir", "pin": "2580"})).status_code == 429
    # Boshqa kassir bloklanmaydi (oldin PIN cheklovi butun apteka uchun bitta edi)
    assert (await client.post("/api/auth/pin", json={"username": "kassir2", "pin": "3691"})).status_code == 200
    throttle.reset()


async def test_logout_other_devices(client, owner):
    other = await client.post("/api/auth/login", json={"username": "admin", "password": "apteka-admin"})
    other_h = {"Authorization": f"Bearer {other.json()['accessToken']}"}
    r = await client.post("/api/auth/logout-others", headers=owner)
    assert r.status_code == 200, r.text
    fresh = {"Authorization": f"Bearer {r.json()['accessToken']}"}
    assert (await client.get("/api/auth/me", headers=other_h)).status_code == 401
    assert (await client.get("/api/auth/me", headers=owner)).status_code == 401
    assert (await client.get("/api/auth/me", headers=fresh)).status_code == 200


async def test_default_password_flag(client, owner):
    me = (await client.get("/api/auth/me", headers=owner)).json()
    assert "mustChangePassword" in me


async def test_held_cart_owner_only(client, owner):
    a = await make_user(client, owner, "kassira", "cashier")
    b = await make_user(client, owner, "kassirb", "cashier")
    h = (await client.post("/api/pos/held", json={"label": "A", "payload": {"items": []}}, headers=a)).json()
    assert h["userId"] and h["user"]
    assert (await client.delete(f"/api/pos/held/{h['id']}", headers=b)).status_code == 403
    # Qayta kechiktirilganda eskisi o'rniga yoziladi (dublikat qolmaydi)
    r = await client.post(
        "/api/pos/held", json={"label": "B", "payload": {"items": []}, "replaceId": h["id"]}, headers=b
    )
    assert r.status_code == 201
    labels = [x["label"] for x in (await client.get("/api/pos/held", headers=b)).json()]
    assert labels == ["B"]
    assert (await client.delete(f"/api/pos/held/{r.json()['id']}", headers=owner)).status_code == 204


async def test_cashier_sees_only_drawer(client, owner):
    cashier = await make_user(client, owner, "kassir", "cashier")
    assert set((await client.get("/api/cash/balances", headers=cashier)).json()) == {"drawer"}
    assert "cash" in (await client.get("/api/cash/balances", headers=owner)).json()


async def test_product_checks(client, owner):
    base = {"name": "Ivermek 1%", "baseUnit": "ml", "units": [{"name": "ml", "factor": 1, "price": 900}]}
    r = await client.post("/api/products", json={**base, "ikpuCode": "123"}, headers=owner)
    assert r.status_code == 422
    r = await client.post("/api/products", json={**base, "vatRate": 15}, headers=owner)
    assert r.status_code == 422
    r = await client.post("/api/products", json={**base, "animals": ["Qo'y", "qoʻy-echki", "sigir"]}, headers=owner)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["animals"] == ["qoʻy-echki", "qoramol"]
    # Bir xil nom — tasdiqsiz yaratilmaydi
    assert (await client.post("/api/products", json=base, headers=owner)).status_code == 409
    assert (await client.post("/api/products", json={**base, "allowDuplicate": True}, headers=owner)).status_code == 201
    # Omborda harakati bor tovarning asosiy birligi qulflanadi
    await fund(client, owner)
    flakon = await make_product(client, owner, name="Tetravit")
    await receive(client, owner, flakon, 1, 30000)
    full = (await client.get(f"/api/products/{flakon['id']}", headers=owner)).json()
    assert full["hasMoves"] is True
    body = {"name": full["name"], "baseUnit": "dona", "units": [{"name": "dona", "factor": 1, "price": 100}]}
    assert (await client.put(f"/api/products/{flakon['id']}", json=body, headers=owner)).status_code == 422


async def test_turnover_tax_account_and_threshold(client, owner):
    p = f"{date.today():%Y-%m}"
    r = await client.post("/api/taxes/accrue", json={"period": p, "taxType": "turnover"}, headers=owner)
    assert r.status_code == 200, r.text
    th = r.json()["threshold"]
    assert th["limit"] == 12000 * 412000 and th["level"] == "ok"
    pnl = (
        await client.get(
            "/api/accounting/pnl", params={"from": f"{p}-01", "to": date.today().isoformat()}, headers=owner
        )
    ).json()
    assert "otherTaxes" in pnl and "profitTax" in pnl


async def test_tax_rules_follow_period(client, owner):
    p = f"{date.today():%Y-%m}"
    before = (await client.get("/api/taxes", params={"period": p}, headers=owner)).json()
    assert before["regime"] == "turnover"
    r = await client.patch("/api/settings/tax", json={"regime": "vat"}, headers=owner)
    assert r.status_code == 200, r.text
    # Joriy oy — yangi rejim, o'tgan yilning oyi — eski rejim bilan hisoblanadi
    assert (await client.get("/api/taxes", params={"period": p}, headers=owner)).json()["regime"] == "vat"
    old = f"{date.today().year - 1}-06"
    assert (await client.get("/api/taxes", params={"period": old}, headers=owner)).json()["regime"] == "turnover"


async def test_closed_month_is_locked(client, owner):
    from conftest import fund as _fund
    from test_bookkeeping import last_month

    await _fund(client, owner)
    prev = last_month()
    r = await client.post("/api/accounting/close", json={"period": prev}, headers=owner)
    assert r.status_code == 200, r.text
    # Qo'lda yopilgan oyga soliq yozib bo'lmaydi
    r = await client.post("/api/taxes/accrue", json={"period": prev, "taxType": "turnover"}, headers=owner)
    assert r.status_code == 409 and "yopilgan" in r.json()["detail"]
    # Qayta ochilgach — mumkin
    assert (await client.post("/api/accounting/reopen", json={"period": prev}, headers=owner)).status_code == 200
    r = await client.post("/api/taxes/accrue", json={"period": prev, "taxType": "turnover"}, headers=owner)
    assert r.status_code == 200, r.text


async def test_prescription_and_non_returnable(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner, name="Rx preparat", prescription=True, nonReturnable=True, withdrawalMeat=28)
    assert p["withdrawalMeat"] == 28 and p["nonReturnable"] is True
    await receive(client, owner, p, 5, 30000)
    assert (await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)).status_code == 201
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    body = {"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}], "payments": {"cash": 42000}}
    r = await client.post("/api/pos/sales", json=body, headers=owner)
    assert r.status_code == 422 and "Retsept" in r.json()["detail"]
    rx = {"vet": "Dr. Karimov", "number": "R-15", "owner": "Aliyev", "animal": "sigir"}
    r = await client.post("/api/pos/sales", json={**body, "prescription": rx}, headers=owner)
    assert r.status_code == 201, r.text
    sale = r.json()
    assert sale["prescription"]["vet"] == "Dr. Karimov" and sale["prescription"]["products"] == ["Rx preparat"]
    journal = (await client.get("/api/sales", params={"rx": True}, headers=owner)).json()
    assert [s["number"] for s in journal["items"]] == [sale["number"]]
    x = await client.get("/api/sales", params={"rx": True, "format": "xlsx"}, headers=owner)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    # Qaytarilmaydigan tovar sababsiz qaytarilmaydi
    r = await client.post(f"/api/pos/sales/{sale['id']}/return", json={"reason": ""}, headers=owner)
    assert r.status_code == 422
    r = await client.post(f"/api/pos/sales/{sale['id']}/return", json={"reason": "qadoq buzilgan"}, headers=owner)
    assert r.status_code == 200, r.text


async def test_salary_overpay_blocked(client, owner, payroll_enabled):
    await fund(client, owner)
    emp = (
        await client.post("/api/payroll/employees", json={"fullName": "Ali", "salary": 1_000_000}, headers=owner)
    ).json()
    r = await client.post(
        "/api/cash/operations", json={"kind": "salary", "amount": 100_000, "employeeId": emp["id"]}, headers=owner
    )
    assert r.status_code == 422 and "Avans" in r.json()["detail"]


async def test_supplier_search(client, owner):
    await client.post("/api/suppliers", json={"name": "VetFarm"}, headers=owner)
    await client.post("/api/suppliers", json={"name": "AgroMed"}, headers=owner)
    names = [s["name"] for s in (await client.get("/api/suppliers", params={"q": "vetf"}, headers=owner)).json()]
    assert names == ["VetFarm"]


async def test_owner_deposit_is_capital(client, owner):
    from test_bookkeeping import balance, integrity_ok

    r = await client.post(
        "/api/cash/operations", json={"kind": "deposit", "amount": 500_000, "method": "cash"}, headers=owner
    )
    assert r.status_code in (200, 201), r.text
    assert await balance(client, owner, "8330") == -500_000
    bs = (await client.get("/api/accounting/balance-sheet", headers=owner)).json()
    assert bs["balanced"]
    assert any(x["code"] == "8330" and x["amount"] == 500_000 for x in bs["equity"])
    await integrity_ok(client, owner)


async def test_sessions_list_and_revoke(client, owner):
    login = {"username": "admin", "password": "apteka-admin"}
    a = (await client.post("/api/auth/login", json=login, headers={"User-Agent": "Mozilla Chrome Windows"})).json()
    b = (await client.post("/api/auth/login", json=login, headers={"User-Agent": "Mozilla Firefox Android"})).json()
    ha = {"Authorization": f"Bearer {a['accessToken']}"}
    hb = {"Authorization": f"Bearer {b['accessToken']}"}
    listed = (await client.get("/api/auth/sessions", headers=ha)).json()
    assert {s["device"] for s in listed} >= {"Chrome · Windows", "Firefox · Android"}
    assert sum(s["current"] for s in listed) == 1
    other = next(s for s in listed if s["device"] == "Firefox · Android")
    assert (await client.delete(f"/api/auth/sessions/{other['id']}", headers=ha)).status_code == 204
    assert (await client.get("/api/auth/me", headers=hb)).status_code == 401
    # Shu qurilmadan chiqish — token serverda ham bekor bo'ladi
    assert (await client.post("/api/auth/logout", headers=ha)).status_code == 204
    assert (await client.get("/api/auth/me", headers=ha)).status_code == 401


async def test_documents_on_disk_and_backup(client, owner):
    from app import docstore

    pdf = b"%PDF-1.4 sinov hujjati " + bytes(range(50))
    r = await client.post(
        "/api/documents",
        headers=owner,
        files={"file": ("ustav.pdf", pdf, "application/pdf")},
        data={"category": "charter", "title": "Ustav"},
    )
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]
    sha = docstore.digest(pdf)
    assert docstore.path_of(sha) is not None  # fayl diskda, bazada emas
    got = await client.get(f"/api/documents/{doc_id}/file", headers=owner)
    assert got.status_code == 200 and got.content == pdf
    # Zaxira: fayl zaxira papkasiga ham ko'chadi; asosiy joydan yo'qolsa — zaxiradan qaytadi
    from app import backup

    if backup.supported():
        await backup.make("sinov")
        (docstore.root() / sha[:2] / sha).unlink()
        again = await client.get(f"/api/documents/{doc_id}/file", headers=owner)
        assert again.content == pdf
    assert (await client.delete(f"/api/documents/{doc_id}", headers=owner)).status_code == 204
    assert not (docstore.root() / sha[:2] / sha).exists()


async def test_documents_blob_migration(client, owner):
    from app import docstore
    from app.db import SessionLocal
    from app.models import Document, DocumentFile

    data = b"%PDF-1.4 eski versiya " + b"x" * 100
    async with SessionLocal() as s:
        d = Document(category="other", title="Eski", file_name="eski.pdf", mime="application/pdf", size=0, sha256="")
        s.add(d)
        await s.flush()
        s.add(DocumentFile(document_id=d.id, data=data))
        await s.commit()
        doc_id = d.id
    async with SessionLocal() as s:
        assert await docstore.migrate(s) >= 1
    async with SessionLocal() as s:
        assert await s.get(DocumentFile, doc_id) is None
        assert (await s.get(Document, doc_id)).sha256 == docstore.digest(data)
    got = await client.get(f"/api/documents/{doc_id}/file", headers=owner)
    assert got.content == data


async def test_shift_close_requires_fiscal_ack(client, owner):
    # Sukut bo'yicha fiskal chek ixtiyoriy (ERA keyin API orqali ulanadi): smena cheklovsiz yopiladi
    settings = (await client.get("/api/settings", headers=owner)).json()
    assert settings["fiscal"]["requireScan"] is False
    await fund(client, owner)
    p0 = await make_product(client, owner, name="Fiskalsiz", barcode="4780000000444")
    await receive(client, owner, p0, 5, 30000)
    assert (await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)).status_code == 201
    u0 = next(u for u in p0["units"] if u["name"] == "flakon")
    sale0 = {"lines": [{"productId": p0["id"], "unitId": u0["id"], "qty": 1}], "payments": {"cash": 42000}}
    assert (await client.post("/api/pos/sales", json=sale0, headers=owner)).status_code in (200, 201)
    cur = (await client.get("/api/shifts/current", headers=owner)).json()
    assert cur["report"]["fiscalPending"]["required"] is False
    r = await client.post("/api/shifts/close", json={"countedCash": 42000}, headers=owner)
    assert r.status_code == 200, r.text
    # Skanerlash majburiy yoqilsa — urilmagan chek bilan yopish tasdiq talab qiladi
    await client.patch("/api/settings/fiscal", json={"requireScan": True}, headers=owner)
    p = await make_product(client, owner, name="Fiskal sinov")
    await receive(client, owner, p, 5, 30000)
    assert (await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)).status_code == 201
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    body = {"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}], "payments": {"cash": 42000}}
    assert (await client.post("/api/pos/sales", json=body, headers=owner)).status_code in (200, 201)
    r = await client.post("/api/shifts/close", json={"countedCash": 42000}, headers=owner)
    assert r.status_code == 409 and "urilmagan" in r.json()["detail"]
    r = await client.post("/api/shifts/close", json={"countedCash": 42000, "fiscalAck": True}, headers=owner)
    assert r.status_code == 200, r.text
