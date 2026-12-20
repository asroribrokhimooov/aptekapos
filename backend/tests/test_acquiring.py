"""Chek komissiyasi, qoldiq va bank ko‘chirmasi bo‘yicha mustaqil solishtirish."""

from conftest import fund, make_product, make_user, receive
from test_bookkeeping import balance
from test_integrity import integrity_ok

from app import acquiring, fiscal


async def prepare(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 10, 30000)
    unit_id = next(u["id"] for u in p["units"] if u["name"] == "flakon")
    assert (await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)).status_code == 201
    return {"productId": p["id"], "unitId": unit_id, "qty": 1}


async def test_receipt_fee_rates_remain_immutable(client, owner):
    line = await prepare(client, owner)
    rates = {"cardFee": 1.25, "transferFee": 2.5}
    await client.patch("/api/settings/acquiring", json={**rates, "autoSettle": False}, headers=owner)
    assert (await client.get("/api/pos/acquiring", headers=owner)).json() == {**rates, "feePayer": "pharmacy"}
    body = {"lines": [line], "payments": {"card": 20000, "transfer": 21900, "cash": 200},
            "clientRef": "fee-test", "expectedAcquiring": rates}
    r = await client.post("/api/pos/sales", json=body, headers=owner)
    assert r.status_code == 201, r.text
    s = r.json()
    assert (s["total"], s["change"], s["paidCash"]) == (42000, 100, 100)
    assert s["acquiring"] == [
        {"method": "card", "amount": 20000, "rate": 1.25, "fee": 250},
        {"method": "transfer", "amount": 21900, "rate": 2.5, "fee": 548},
    ]
    await client.patch("/api/settings/acquiring", json={"cardFee": 9, "transferFee": 0}, headers=owner)
    repeat = (await client.post("/api/pos/sales", json=body, headers=owner)).json()
    assert repeat["id"] == s["id"] and repeat["acquiring"] == s["acquiring"]
    stale = await client.post("/api/pos/sales", json={**body, "clientRef": "stale"}, headers=owner)
    assert stale.status_code == 409, stale.text
    receipt = (await client.get(f"/api/sales/{s['id']}", headers=owner)).json()
    assert receipt["acquiring"] == s["acquiring"]
    b = (await client.get("/api/cash/balances", headers=owner)).json()
    assert (b["transit"], b["cardFee"], b["transferFee"]) == (41900, 250, 548)
    stale = await client.post(
        "/api/cash/settle", json={"method": "card", "expectedAmount": 19900, "received": 19000}, headers=owner
    )
    assert stale.status_code == 409
    assert await balance(client, owner, "9410") == 0
    bank = await balance(client, owner, "5110")
    for method, received, fee in (("card", 19751, 249), ("transfer", None, 548)):
        r = await client.post("/api/cash/settle", json={"method": method, "received": received}, headers=owner)
        assert r.status_code == 200 and r.json()["fee"] == fee, r.text
    assert await balance(client, owner, "5710") == 0
    assert await balance(client, owner, "9410") == 797
    assert await balance(client, owner, "5110") == bank + 41900 - 797
    expenses = (await client.get("/api/reports/expenses", headers=owner)).json()
    assert expenses["total"] == 797, expenses
    await integrity_ok(client, owner)


async def test_auto_fee_per_receipt_after_partial_return(client, owner):
    line = await prepare(client, owner)
    await client.patch("/api/settings/acquiring", json={"cardFee": 1.125, "autoSettle": True}, headers=owner)
    first = await client.post("/api/pos/sales", headers=owner, json={
        "lines": [{**line, "qty": 2}], "payments": {"card": 84000},
    })
    s = first.json()
    assert s["acquiring"][0]["fee"] == 945
    for _ in range(2):
        v = (await client.post("/api/pos/sales", headers=owner, json={
            "lines": [line], "payments": {"card": 42000},
        })).json()
        assert v["acquiring"][0]["fee"] == 473
    await client.patch("/api/settings/acquiring", json={"cardFee": 2}, headers=owner)
    extra = await client.post("/api/pos/sales", headers=owner, json={
        "lines": [line], "payments": {"card": 42000},
    })
    assert extra.json()["acquiring"][0]["fee"] == 840
    r = await client.post(f"/api/pos/sales/{s['id']}/return", headers=owner, json={
        "method": "card", "lines": [{"lineId": s["lines"][0]["id"], "qty": 1}],
    })
    assert r.status_code == 200, r.text
    b = (await client.get("/api/cash/balances", headers=owner)).json()
    assert (b["transit"], b["cardFee"]) == (168000, 473 * 3 + 840), b
    r = await client.post("/api/shifts/close", json={"countedCash": 0, "fiscalAck": True}, headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "9410") == 2259
    assert await balance(client, owner, "5710") == 0
    await integrity_ok(client, owner)


async def test_fee_extremes_and_full_void(client, owner):
    line = await prepare(client, owner)
    paid = {"lines": [line], "payments": {"transfer": 42000}}
    await client.patch("/api/settings/acquiring", json={"transferFee": 3}, headers=owner)
    sale = (await client.post("/api/pos/sales", json=paid, headers=owner)).json()
    r = await client.post(f"/api/pos/sales/{sale['id']}/void", json={"reason": "xato"}, headers=owner)
    assert r.status_code == 200, r.text
    for rate in (100, 0):
        await client.patch("/api/settings/acquiring", json={"transferFee": rate}, headers=owner)
        await client.post("/api/pos/sales", json=paid, headers=owner)
        settled = await client.post("/api/cash/settle", json={"method": "transfer"}, headers=owner)
        assert settled.json()["fee"] == 420 * rate
        assert settled.json()["amount"] == 42000
        await integrity_ok(client, owner)
    assert await balance(client, owner, "9410") == 42000


async def test_only_owner_changes_payer_and_stale_checkout_is_blocked(client, owner):
    line = await prepare(client, owner)
    url = "/api/settings/acquiring"
    cfg = {"cardFee": 1.5, "transferFee": 2, "feePayer": "customer"}
    manager = await make_user(client, owner, "mgrfees", "manager")
    assert (await client.patch(url, json=cfg, headers=manager)).status_code == 403
    for invalid in ({"feePayer": "other"}, {**cfg, "cardFee": 100}):
        assert (await client.patch(url, json=invalid, headers=owner)).status_code == 422
    assert (await client.patch(url, json=cfg, headers=owner)).is_success
    assert (await client.patch(url, json={"transferFee": 100}, headers=owner)).status_code == 422
    assert (await client.get("/api/pos/acquiring", headers=owner)).json() == cfg
    body = {"lines": [line], "payments": {"card": 42000}}
    for stale in (None, {**cfg, "feePayer": "pharmacy"}, {**cfg, "cardFee": 0}):
        r = await client.post("/api/pos/sales", json={**body, "expectedAcquiring": stale}, headers=owner)
        assert r.status_code == 409, r.text
    cash = await client.post("/api/pos/sales", json={**body, "payments": {"cash": 43000}}, headers=owner)
    assert cash.json()["change"] == 1000 and not cash.json()["acquiring"]
    await integrity_ok(client, owner)


async def test_customer_mixed_discount_net_and_receipt_snapshot(client, owner):
    line = await prepare(client, owner)
    cfg = {"cardFee": 1.25, "transferFee": 2.5, "feePayer": "customer"}
    await client.patch("/api/settings/acquiring", json=cfg, headers=owner)
    body = {"lines": [line], "payments": {"cash": 200, "card": 20000, "transfer": 21900},
            "discount": 50, "expectedAcquiring": cfg, "clientRef": "customer-fees"}
    s = (await client.post("/api/pos/sales", json=body, headers=owner)).json()
    assert (s["paidCard"], s["paidTransfer"], s["paidCash"], s["change"]) == (20253, 22462, 50, 150)
    assert s["total"] == s["lines"][0]["total"] == 42765
    assert [x["fee"] for x in s["acquiring"]] == [253, 562]
    assert all(x["payer"] == "customer" and x["amount"] - x["fee"] == x["base"] for x in s["acquiring"])
    await client.patch("/api/settings/acquiring", json={"feePayer": "pharmacy", "cardFee": 0}, headers=owner)
    repeat = (await client.post("/api/pos/sales", json=body, headers=owner)).json()
    assert repeat["id"] == s["id"] and repeat["acquiring"] == s["acquiring"]
    bank = await balance(client, owner, "5110")
    for method in ("card", "transfer"):
        assert (await client.post("/api/cash/settle", json={"method": method}, headers=owner)).is_success
    assert await balance(client, owner, "5110") == bank + 41900
    assert await balance(client, owner, "9410") == 815
    assert await balance(client, owner, "5710") == 0
    await integrity_ok(client, owner)


async def test_customer_fee_partial_refunds_and_void(client, owner):
    line = await prepare(client, owner)
    cfg = {"cardFee": 1.5, "transferFee": 0, "feePayer": "customer"}
    await client.patch("/api/settings/acquiring", json=cfg, headers=owner)
    body = {"lines": [{**line, "qty": 2}], "payments": {"card": 84000}, "expectedAcquiring": cfg}
    sale = (await client.post("/api/pos/sales", json=body, headers=owner)).json()
    assert sale["total"] == sale["paidCard"] == 85279
    for amount in (42640, 42639):
        r = await client.post(f"/api/pos/sales/{sale['id']}/return", headers=owner, json={
            "method": "card", "lines": [{"lineId": sale["lines"][0]["id"], "qty": 1}],
        })
        assert r.is_success and r.json()["return"]["total"] == amount, r.text
    sale = (await client.post("/api/pos/sales", json=body, headers=owner)).json()
    r = await client.post(f"/api/pos/sales/{sale['id']}/void", headers=owner, json={"reason": "Xato"})
    assert r.is_success, r.text
    b = (await client.get("/api/cash/balances", headers=owner)).json()
    assert b["transit"] == b["cardFee"] == 0
    await integrity_ok(client, owner)


def test_customer_rate_rounding_and_fiscal_totals():
    for rate in (0, 0.001, 1.125, 1.5, 2.75, 50, 99.99):
        for amount in (1, 2, 3, 100, 25000, 9999999999):
            row, = acquiring.quote({"feePayer": "customer", "cardFee": rate}, amount, 0)
            assert row["amount"] - row["fee"] == amount
    item = fiscal._line("Tovar", "", "", "dona", 2, 42000, 0, 85279, 0, 0, [])
    assert item["price"] * item["qty"] - item["discount"] == item["total"] == 85279
