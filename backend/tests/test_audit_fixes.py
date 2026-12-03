"""Audit tuzatishlari: qaytarishda pul taqsimoti, smena farqi, rollar bo'yicha ma'lumot yashirish, xavfsizlik."""

import random

from conftest import fund, make_product, make_user, receive
from test_integrity import integrity_ok

from app import deps
from app.ledger import split_vat
from app.ops import percent


async def _setup(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 20, 32000)
    cashier = await make_user(client, owner, "kassir", "cashier", pin="2580")
    assert (await client.post("/api/shifts/open", json={"openingCash": 0}, headers=cashier)).status_code == 201
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    return p, flakon, cashier


async def test_credit_return_reduces_debt_first(client, owner):
    p, flakon, cashier = await _setup(client, owner)
    cust = (
        await client.post("/api/customers", json={"name": "Fermer", "creditLimit": 1_000_000}, headers=owner)
    ).json()
    # 2 flakon: 42 000 naqd + 42 000 nasiya
    sale = (
        await client.post(
            "/api/pos/sales",
            json={
                "lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 2}],
                "payments": {"cash": 42000, "credit": 42000},
                "customerId": cust["id"],
            },
            headers=cashier,
        )
    ).json()
    assert sale["paidCredit"] == 42000
    # 1 flakon qaytdi, kassir "naqd" tanladi — lekin olinmagan pul qo'lga berilmaydi: avval qarz kamayadi
    res = await client.post(
        f"/api/pos/sales/{sale['id']}/return",
        json={"lines": [{"lineId": sale["lines"][0]["id"], "qty": 1}], "method": "cash"},
        headers=owner,
    )
    assert res.status_code == 200, res.text
    ret = res.json()["return"]
    assert ret["paidCredit"] == 42000 and ret["paidCash"] == 0 and ret["method"] == "credit"
    assert (await client.get(f"/api/customers/{cust['id']}", headers=owner)).json()["debt"] == 0
    # Qolgan flakon — endi qarz yo'q, pul naqd qaytadi
    res = await client.post(
        f"/api/pos/sales/{sale['id']}/return",
        json={"lines": [{"lineId": sale["lines"][0]["id"], "qty": 1}], "method": "credit"},
        headers=owner,
    )
    assert res.status_code == 422  # qarz yo'q — nasiyadan ayirib bo'lmaydi
    res = await client.post(
        f"/api/pos/sales/{sale['id']}/return",
        json={"lines": [{"lineId": sale["lines"][0]["id"], "qty": 1}], "method": "cash"},
        headers=owner,
    )
    assert res.status_code == 200, res.text
    assert res.json()["return"]["paidCash"] == 42000
    shift = (await client.get("/api/shifts/current", headers=owner)).json()
    assert shift["report"]["returns"]["credit"]["total"] == 42000
    assert shift["report"]["returns"]["cash"]["total"] == 42000
    await integrity_ok(client, owner)


async def test_void_returns_money_the_way_it_was_paid(client, owner):
    p, flakon, cashier = await _setup(client, owner)
    sale = (
        await client.post(
            "/api/pos/sales",
            json={
                "lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 2}],
                "payments": {"cash": 50000, "card": 34000},
            },
            headers=cashier,
        )
    ).json()
    res = await client.post(f"/api/pos/sales/{sale['id']}/void", json={"reason": "Xato"}, headers=owner)
    assert res.status_code == 200, res.text
    full = (await client.get(f"/api/sales/{sale['id']}", headers=owner)).json()
    ret = full["returns"][0]
    assert (ret["paidCash"], ret["paidCard"], ret["method"]) == (50000, 34000, "mixed")
    await integrity_ok(client, owner)


async def test_shift_difference_posting(client, owner):
    p, flakon, cashier = await _setup(client, owner)
    await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}], "payments": {"cash": 42000}},
        headers=cashier,
    )
    closed = (
        await client.post("/api/shifts/close", json={"countedCash": 40000, "fiscalAck": True}, headers=cashier)
    ).json()
    assert closed["difference"] == -2000 and not closed["differencePosted"]
    # Kassir o'zi farqni hisobdan chiqara olmaydi
    res = await client.post(f"/api/shifts/{closed['id']}/post-difference", headers=cashier)
    assert res.status_code == 403
    res = await client.post(f"/api/shifts/{closed['id']}/post-difference", headers=owner)
    assert res.status_code == 200, res.text
    assert res.json()["differencePosted"]
    assert (await client.post(f"/api/shifts/{closed['id']}/post-difference", headers=owner)).status_code == 409
    await integrity_ok(client, owner)


async def test_cashier_does_not_see_costs(client, owner):
    p, flakon, cashier = await _setup(client, owner)
    prod = (await client.get(f"/api/products/{p['id']}", headers=cashier)).json()
    assert prod["lastCost"] is None and "value" not in prod["stock"]
    batches = (await client.get(f"/api/batches?productId={p['id']}", headers=cashier)).json()
    assert batches and batches[0]["unitCost"] is None
    summary = (await client.get("/api/stock/summary", headers=cashier)).json()
    assert summary["value"] is None
    dash = (await client.get("/api/dashboard", headers=cashier)).json()
    assert "grossProfit" not in dash["today"] and dash["balances"] is None
    assert dash["shift"]["report"]["grossProfit"] is None
    # Kassir mijozga chegirma/limit bera olmaydi
    res = await client.post("/api/customers", json={"name": "A", "discountPct": 10}, headers=cashier)
    assert res.status_code == 403
    # Kassir hisobotlar va buxgalteriyaga kira olmaydi
    for url in ("/api/reports/sales", "/api/accounting/journal", "/api/audit", "/api/staff"):
        assert (await client.get(url, headers=cashier)).status_code == 403, url


async def test_every_route_has_a_role_rule():
    """Yangi endpoint qo'shilsa-yu, ROLE_RULES ga yozilmasa — u hammaga yopiq bo'ladi (standart: rad etish)."""
    from app.main import app

    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path.startswith(("/api/auth", "/api/meta")):
            continue
        for method in getattr(route, "methods", set()) - {"HEAD", "OPTIONS"}:
            assert deps.allowed("owner", method, path), f"{method} {path}: ega uchun ham yopiq"
    assert not deps.allowed("cashier", "GET", "/api/yangi-endpoint")


async def test_token_only_in_header(client, owner):
    token = owner["Authorization"].split()[1]
    assert (await client.get(f"/api/auth/me?token={token}")).status_code == 401


async def test_trivial_owner_pin_rejected(client, owner):
    for pin in ("1111", "1234", "9876"):
        res = await client.post("/api/auth/me/pin", json={"password": "apteka-admin", "pin": pin}, headers=owner)
        assert res.status_code == 422, pin
    res = await client.post("/api/auth/me/pin", json={"password": "apteka-admin", "pin": "7391"}, headers=owner)
    assert res.status_code == 200, res.text


async def test_login_throttle(client):
    for _ in range(5):
        res = await client.post("/api/auth/login", json={"username": "admin", "password": "xato-parol"})
        assert res.status_code == 401
    res = await client.post("/api/auth/login", json={"username": "admin", "password": "apteka-admin"})
    assert res.status_code == 429 and res.headers.get("retry-after")


async def test_security_headers_and_hosts(client):
    res = await client.get("/health")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert (await client.get("/docs")).status_code == 404
    assert (await client.get("/openapi.json")).status_code == 404
    res = await client.get("/health", headers={"Host": "evil.example"})
    assert res.status_code == 400


def test_rounding_half_up():
    assert percent(1050, 10) == 105
    assert percent(5, 10) == 1  # 0.5 → 1 (Python round() 0 qilar edi)
    assert percent(25, 10) == 3  # 2.5 → 3
    assert split_vat(112, 12) == 12
    rng = random.Random(7)
    for _ in range(2000):
        amount, rate = rng.randint(1, 10**9), rng.choice((0, 12, 15, 20))
        exact = amount * rate / (100 + rate)
        assert abs(split_vat(amount, rate) - exact) <= 0.5


async def test_random_day_keeps_books_balanced(client, owner):
    """Tasodifiy sotuv/qaytarish/bekor qilish/to'lovlar ketma-ketligidan keyin ham hisob tiyinigacha to'g'ri."""
    p, flakon, cashier = await _setup(client, owner)
    ml = next(u for u in p["units"] if u["name"] == "ml")
    cust = (
        await client.post("/api/customers", json={"name": "Doimiy", "creditLimit": 10_000_000}, headers=owner)
    ).json()
    rng = random.Random(42)
    sales = []
    for _ in range(25):
        lines = [{"productId": p["id"], "unitId": rng.choice((flakon, ml))["id"], "qty": rng.randint(1, 3)}]
        preview_total = sum((42000 if x["unitId"] == flakon["id"] else 900) * x["qty"] for x in lines)
        pct = rng.choice((0, 0, 3, 5))
        total = preview_total - percent(preview_total, pct)
        credit = rng.choice((0, total // 3))
        res = await client.post(
            "/api/pos/sales",
            json={
                "lines": lines,
                "discountPct": pct,
                "customerId": cust["id"] if credit else None,
                "payments": {"cash": total - credit + rng.choice((0, 500)), "credit": credit},
            },
            headers=owner,
        )
        if res.status_code == 201:
            sales.append(res.json())
    assert len(sales) > 10
    for s in rng.sample(sales, 8):
        line = s["lines"][0]
        res = await client.post(
            f"/api/pos/sales/{s['id']}/return",
            json={"lines": [{"lineId": line["id"], "qty": 1}], "method": rng.choice(("cash", "card"))},
            headers=owner,
        )
        assert res.status_code in (200, 409, 422), res.text
    debt = (await client.get(f"/api/customers/{cust['id']}", headers=owner)).json()["debt"]
    if debt > 0:
        r = await client.post(
            "/api/cash/operations",
            json={"kind": "customer_payment", "amount": max(1, debt // 2), "customerId": cust["id"]},
            headers=owner,
        )
        assert r.status_code == 201, r.text
    assert (await client.get(f"/api/customers/{cust['id']}", headers=owner)).json()["debt"] >= 0
    await integrity_ok(client, owner)


async def test_client_ip_header(client, monkeypatch):
    """Proksi ortida manzil faqat sozlangan sarlavhadan olinadi; sozlanmagan bo'lsa sarlavhaga ishonilmaydi."""
    from starlette.requests import Request

    from app import audit

    def ip(value: str) -> str:
        scope = {"type": "http", "headers": [(b"x-real-ip", value.encode())], "client": ("10.0.0.1", 1)}
        return audit.client_ip(Request(scope))

    assert ip("203.0.113.7") == "10.0.0.1"
    monkeypatch.setattr(audit.get_settings(), "client_ip_header", "x-real-ip")
    assert ip("203.0.113.7") == "203.0.113.7"
    assert ip("2001:db8::1") == "2001:db8::1"
    assert ip("<soxta>") == "10.0.0.1" and ip("") == "10.0.0.1"


def test_cors_origins_formats(monkeypatch):
    """CORS_ORIGINS qanday yozilsa ham server ishga tushadi; [] va bo'sh qiymat hech kimga ruxsat bermaydi."""
    from app.config import Settings

    one = ["https://a.workers.dev"]
    for raw, want in {
        "https://a.workers.dev": one,
        '"https://a.workers.dev"': one,
        "https://A.workers.dev/": one,
        '["https://a.workers.dev"]': one,
        '"["https://a.workers.dev/"]"': one,
        "https://a.workers.dev, https://b.uz": [*one, "https://b.uz"],
        '["https://a.workers.dev", "https://b.uz"]': [*one, "https://b.uz"],
        "[]": [],
        "": [],
    }.items():
        monkeypatch.setenv("CORS_ORIGINS", raw)
        assert Settings(_env_file=None).cors_origins == want, raw
    monkeypatch.delenv("CORS_ORIGINS")
    assert Settings(_env_file=None).cors_origins == ["http://localhost:3001", "http://127.0.0.1:3001"]


async def test_admin_reset(client, owner, monkeypatch):
    """ADMIN_RESET ega parolini bir marta tiklaydi; xodim hisobini egallamaydi, baza joyida qoladi."""
    from app import throttle
    from app.config import get_settings
    from app.seed import bootstrap

    async def status(name: str, password: str) -> int:
        throttle.reset()
        return (await client.post("/api/auth/login", json={"username": name, "password": password})).status_code

    async def reset(**kw) -> None:
        for k, v in kw.items():
            monkeypatch.setattr(get_settings(), k, v)
        await bootstrap()

    await make_user(client, owner, "kassir", "cashier")
    await reset(admin_username="Boshliq", admin_password="yangi-parol-1")
    assert await status("boshliq", "yangi-parol-1") == 401  # ADMIN_RESET yo'q — Variables o'qilmaydi
    await reset(admin_reset="1", admin_password="qisqa")
    assert await status("admin", "apteka-admin") == 200
    await reset(admin_username="kassir", admin_password="yangi-parol-1")
    assert await status("kassir", "secret123") == 200 and await status("admin", "apteka-admin") == 200
    await reset(admin_username="Boshliq")
    assert await status("boshliq", "yangi-parol-1") == 200 and await status("admin", "apteka-admin") == 401
    assert (await client.get("/api/auth/me", headers=owner)).status_code == 401  # eski sessiyalar yopildi
    await reset(admin_password="boshqa-parol-2")
    assert await status("boshliq", "yangi-parol-1") == 200  # bir xil qiymat qayta ishlamaydi
    await reset(admin_reset="2")
    assert await status("boshliq", "boshqa-parol-2") == 200


async def test_default_owner_hash(client, owner, monkeypatch):
    """Windows ilovasi: standart ega xesh bilan; eski bazada bir marta tiklanadi, keyin almashtirilgan parol qolaveradi."""
    from app import throttle
    from app.config import get_settings
    from app.db import Base, engine
    from app.security import hash_password
    from app.seed import bootstrap

    async def login(name: str, password: str):
        throttle.reset()
        return await client.post("/api/auth/login", json={"username": name, "password": password})

    s = get_settings()
    for key, value in {
        "admin_password": "",
        "admin_username": "boshliq",
        "admin_reset": "desktop-default-1",
        "admin_password_hash": "buzuq",
    }.items():
        monkeypatch.setattr(s, key, value)
    await bootstrap()
    assert (await login("admin", "apteka-admin")).status_code == 200  # buzuq xesh — hech narsa o'zgarmaydi

    for fresh in (False, True):  # eski baza, keyin yangi baza
        if fresh:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
        monkeypatch.setattr(s, "admin_password_hash", hash_password("standart-1"))
        await bootstrap()
        res = await login("boshliq", "standart-1")
        assert res.status_code == 200
        me = {"Authorization": f"Bearer {res.json()['accessToken']}"}
        body = {"currentPassword": "standart-1", "newPassword": "ozimniki-2"}
        assert (await client.post("/api/auth/me/password", json=body, headers=me)).status_code == 200
        monkeypatch.setattr(s, "admin_password_hash", hash_password("standart-1"))  # yangi versiyada tuz boshqa
        await bootstrap()
        assert (await login("boshliq", "ozimniki-2")).status_code == 200
        assert (await login("boshliq", "standart-1")).status_code == 401


async def test_change_username(client, owner):
    await make_user(client, owner, "kassir", "cashier")
    url = "/api/auth/me/username"

    async def change(username: str, password: str = "apteka-admin") -> int:
        res = await client.post(url, json={"username": username, "password": password}, headers=owner)
        return res.status_code

    assert await change("boshliq", "xato-parol") == 400
    assert await change("KASSIR") == 409
    assert await change("a b") == 422 and await change("ab") == 422
    assert await change("Boshliq") == 200
    assert (await client.get("/api/auth/me", headers=owner)).json()["username"] == "Boshliq"
    ok = await client.post("/api/auth/login", json={"username": "boshliq", "password": "apteka-admin"})
    old = await client.post("/api/auth/login", json={"username": "admin", "password": "apteka-admin"})
    assert ok.status_code == 200 and old.status_code == 401
    assert (await client.post(url, json={"username": "yangi", "password": "x"})).status_code == 401
