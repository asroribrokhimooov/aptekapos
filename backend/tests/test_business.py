from datetime import timedelta
from types import SimpleNamespace

from conftest import make_product, make_user, receive

from app import xlsx
from app.db import today
from app.routers.business import expiry_exposure

BASE = "/api/business"


def test_no_double_counting_expiry():
    d = today()

    def batch(i):
        return SimpleNamespace(id=i, qty_left=7, expiry=d + timedelta(days=4), unit_cost=100, batch_no=str(i))

    assert expiry_exposure([batch(1), batch(2)], 2, d) == [
        {"batch": "2", "qty": 4, "value": 400, "expiry": d + timedelta(days=4)}
    ]


async def test_business(client, owner):
    product = await make_product(client, owner)
    await receive(client, owner, product, 1, 1200, kind="opening")
    for path in ["intelligence", "notices", "inventory", "finance", "procurement"]:
        r = await client.get(f"{BASE}/{path}", headers=owner)
        assert r.status_code == 200, r.text
    cashier = await make_user(client, owner, "seller", "cashier")
    for path in ["intelligence", "inventory", "finance", "procurement"]:
        assert (await client.get(f"{BASE}/{path}", headers=cashier)).status_code == 403
    assert (
        await client.post(BASE + "/demand", headers=cashier, json={"name": "Test", "qty": 2, "price": 400})
    ).is_success
    r = (await client.get(BASE + "/inventory", headers=owner)).json()
    assert r["missed"][0]["amount"] == 800
    assert r["rows"][0]["have"] == 50
    assert r["rows"][0]["need"] == 50
    storekeeper = await make_user(client, owner, "keeper", "storekeeper")
    dashboard = (await client.get("/api/dashboard", headers=storekeeper)).json()
    assert not dashboard["alerts"]["overdueDebts"] and not dashboard["debts"]
    assert (await client.get(BASE + "/finance", headers=storekeeper)).status_code == 403
    assert (await client.get(BASE + "/inventory", headers=storekeeper)).is_success
    assert (
        await client.post(BASE + "/demand", headers=owner, json={"name": "X", "qty": 1000000, "price": 10000000})
    ).status_code == 422
    fp = BASE + "/finance"
    plan = await client.post(
        fp, headers=owner, json={"day": str(today()), "label": "Test", "amount": 123, "kind": "expense"}
    )
    assert plan.is_success, plan.text
    assert (await client.get(fp, headers=owner)).json()["cash"] == 0
    assert (await client.post(fp + f"/{plan.json()['id']}/close", headers=owner)).is_success
    assert not (await client.get(fp, headers=owner)).json()["plans"]


async def test_procurement(client, owner):
    root = BASE + "/procurement"
    product = await make_product(client, owner)
    vendor = (await client.post("/api/suppliers", headers=owner, json={"name": "Supplier"})).json()
    unit = product["units"][-1]
    data = xlsx.workbook("Test", ["Tovar", "Birlik", "Narx"], [[product["name"], unit["name"], 1200]])
    r = await client.post(root + f"/import/{vendor['id']}", headers=owner, files={"file": ("test.xlsx", data)})
    assert r.is_success, r.text
    offer = (await client.get(root, headers=owner)).json()["offers"][0]
    order = {"ref": "request-id-1234", "lines": [{**offer, "qty": 2, "offerId": offer["id"]}]}
    r = await client.post(root + "/order", headers=owner, json=order)
    assert r.is_success, r.text
    assert (await client.post(root + "/order", headers=owner, json=order)).json() == r.json()
    changed = {**order, "lines": [{**order["lines"][0], "qty": 3}]}
    assert (await client.post(root + "/order", headers=owner, json=changed)).status_code == 409
    oid = r.json()["id"]
    svc = {"X-Service-Token": "svc"}
    pending = (await client.get("/service/brief/orders", headers=svc)).json()
    assert pending["total"] == 2400 and pending["items"][0]["id"] == oid
    assert (await client.get(root + f"/order/{oid}/export", headers=owner)).is_success
    recv = root + f"/order/{oid}/receive"
    draft = await client.post(recv, headers=owner)
    assert draft.is_success, draft.text
    assert (await client.post(recv, headers=owner)).status_code == 409
    assert (await client.get(BASE + "/inventory", headers=owner)).json()["rows"][0]["have"] == 0
    pid = draft.json()["purchaseId"]
    line = {"productId": product["id"], "unitId": unit["id"], "qty": 1, "cost": 1200}
    body = {"supplierId": vendor["id"], "lines": [line]}
    path = f"/api/purchases/{pid}"
    assert (await client.put(path, headers=owner, json={**body, "supplierId": None})).status_code == 409
    assert (await client.put(path, headers=owner, json=body)).is_success
    row = (await client.get(BASE + "/inventory", headers=owner)).json()["rows"][0]
    assert row["incoming"] == unit["factor"] and row["need"] == 100 - unit["factor"]
    r = await client.post(f"/api/purchases/{pid}/post", headers=owner, json={"paidNow": 0})
    assert r.is_success, r.text
    result = (await client.get(root, headers=owner)).json()
    assert result["orders"][0]["status"] == "received"
    assert result["history"][0]["cost"] == 1200
    assert (await client.get("/service/brief/orders", headers=svc)).json()["count"] == 0
    assert (await client.get(BASE + "/inventory", headers=owner)).json()["rows"][0]["incoming"] == 0


async def test_telegram_briefs(client, owner):
    root = "/service/brief/"
    svc = {"X-Service-Token": "svc"}
    assert (await client.get(root + "cash", headers=owner)).status_code == 401
    assert (await client.get(root + "orders", headers={"X-Service-Token": "bad"})).status_code == 401
    for path in ["cash?page=0", "trend?days=0", "unknown"]:
        assert (await client.get(root + path, headers=svc)).status_code == 422
    product = await make_product(client, owner)
    for i in range(7):
        assert (
            await client.post(BASE + "/demand", headers=owner, json={"name": f"Product {i}", "qty": 2, "price": 100})
        ).is_success
    for kind, amount in [("expense", 400), ("receipt", 100), ("budget", 500)]:
        assert (
            await client.post(
                BASE + "/finance",
                headers=owner,
                json={"label": kind, "kind": kind, "amount": amount, "day": str(today())},
            )
        ).is_success
    for view in ["cash", "orders", "trend", "need", "risk", "demand"]:
        response = await client.get(root + view + "?page=2", headers=svc)
        assert response.is_success, response.text
        data = response.json()
        if view == "cash":
            assert data["budget"] == 500 and data["closing"] == -300 and data["firstShort"] == str(today())
        elif view == "demand":
            assert data["pages"] == 2 and len(data["items"]) == 1 and data["potential"] == 1400
        elif view == "trend":
            assert data["missed"] == 7 and data["potential"] == 1400
        elif view == "need":
            assert data["items"][0]["name"] == product["name"] and data["items"][0]["need"] == 100
        else:
            assert data["count"] == 0


async def test_expired_days_and_plan_dates(client, owner, monkeypatch):
    from app.routers import business

    d = today()
    product = await make_product(client, owner)
    await receive(client, owner, product, 2, 1200, expiry=str(d + timedelta(days=3)), kind="opening")
    monkeypatch.setattr(business, "today", lambda: d + timedelta(days=10))
    row = (await client.get(BASE + "/inventory", headers=owner)).json()["rows"][0]
    assert (row["available"], row["have"], row["need"]) == (4, 0, 100)
    old = {"day": str(d - timedelta(days=40)), "kind": "budget", "label": "Old", "amount": 500}
    assert (await client.post(BASE + "/finance", json=old, headers=owner)).status_code == 422
