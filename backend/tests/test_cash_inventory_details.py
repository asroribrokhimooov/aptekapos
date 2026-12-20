"""Ombor, yetkazib beruvchi hujjatlari va kassa aylanmasi."""

from uuid import uuid4

from conftest import fund, make_product, make_user, receive
from test_bookkeeping import balance


async def test_cash_receipt_retry_transfer_and_search(client, owner):
    await fund(client, owner, cash=1000, bank=300)
    url = "/api/cash/operations"
    data = {"kind": "bank_cash", "amount": 200, "method": "bank", "note": "Mayda pul",
            "evidence": "K-112", "requestId": str(uuid4())}
    r = await client.post(url, json=data, headers=owner)
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["balances"]["cash"] == 1200 and first["balances"]["bank"] == 100
    assert (await client.post(url, json=data, headers=owner)).json()["repeated"]
    assert (await client.post(url, json={**data, "amount": 100}, headers=owner)).status_code == 409
    assert (await client.post(url, json={**data, "requestId": str(uuid4())}, headers=owner)).status_code == 409
    ops = (await client.get(url, headers=owner)).json()
    assert (ops["income"], ops["expense"], ops["closing"], ops["internal"]) == (1500, 200, 1300, 200)
    assert (ops["externalIn"], ops["externalOut"]) == (1300, 0)
    filtered = (await client.get(url, headers=owner, params={"q": "K-112"})).json()
    assert filtered["total"] == 2 and filtered["opening"] is None
    row = (await client.get(f"{url}/{first['id']}", headers=owner)).json()
    assert row["balanceBefore"] == 300 and row["balanceAfter"] == 100 and row["pair"][0]["amount"] == 200
    assert row["note"] == "Mayda pul" and row["evidence"] == "K-112" and row["user"]
    assert (await client.get("/api/accounting/integrity", headers=owner)).json()["ok"]


async def test_cashier_gets_only_drawer_and_expenses_do_not_double_post(client, owner):
    await fund(client, owner, cash=5000)
    cashier = await make_user(client, owner, "kassa", "cashier")
    await client.post("/api/shifts/open", json={"openingCash": 1000}, headers=cashier)
    cat = (await client.get("/api/cash/categories", headers=owner)).json()[0]["id"]
    msg = {"kind": "expense", "amount": 541, "categoryId": cat, "note": "Sinov",
           "requestId": str(uuid4()), "evidence": "H-123"}
    for _ in range(2):
        r = await client.post("/api/cash/operations", json=msg, headers=cashier)
        assert r.status_code == 201 and r.json()["balances"] == {"drawer": 459}
    too_much = {**msg, "requestId": str(uuid4()), "amount": 460}
    assert (await client.post("/api/cash/operations", json=too_much, headers=cashier)).status_code == 409
    assert (await client.get("/api/cash/balances", headers=owner)).json()["cash"] == 4459


async def test_supplier_reconciliation_and_duplicate_post(client, owner):
    await fund(client, owner)
    api = "/api/suppliers"
    vendor = {"name": "Agro", "inn": "123 456", "openingDebt": 25}
    sid = (await client.post(api, json=vendor, headers=owner)).json()["id"]
    assert (await client.post(api, json={**vendor, "inn": "123456"}, headers=owner)).status_code == 409
    p = await make_product(client, owner, pack=None)
    body = {"supplierId": sid, "docNumber": "D-17",
            "lines": [{"productId": p["id"], "unitId": p["units"][0]["id"], "qty": 5, "cost": 11}]}
    for code in (200, 409):
        doc = (await client.post("/api/purchases", json=body, headers=owner)).json()
        result = await client.post(f"/api/purchases/{doc['id']}/post", json={"paidNow": 10}, headers=owner)
        assert result.status_code == code, result.text
    args = {"kind": "supplier_payment", "amount": 72, "supplierId": sid, "requestId": str(uuid4())}
    for _ in range(2):
        assert (await client.post("/api/cash/operations", json=args, headers=owner)).status_code == 201
    batch = (await client.get("/api/batches", headers=owner)).json()[0]
    data = {"supplierId": sid, "reason": "supplier_return", "amount": 16,
            "lines": [{"batchId": batch["id"], "qty": 1}]}
    report = (await client.post("/api/writeoffs", headers=owner, json=data)).json()
    assert report["supplierCredit"] == 16 and report["totalCost"] == 11
    entry = (await client.get(f"{api}/{sid}", headers=owner)).json()
    assert entry["debt"] == -18 and entry["difference"] == 0
    assert entry["totals"] == {"opening": 25, "purchase": 55, "cancel": 0, "payment": -82, "return": -16}
    assert entry["history"][0]["balance"] == -18
    assert (await client.get("/api/accounting/integrity", headers=owner)).json()["ok"]


async def test_stock_count_version_barcode_and_fractional_cost(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner, factor=2)
    await receive(client, owner, p, 1, 5)
    c = (await client.post("/api/counts", json={}, headers=owner)).json()
    url = f"/api/counts/{c['id']}"
    line = c["lines"][0]
    assert line["scanFactors"]["4780000000017"] == 2
    assert (await client.post(url + "/close", headers=owner)).status_code == 422
    edit = {"revision": c["revision"], "lines": [{"id": line["id"], "counted": 1}]}
    saved = (await client.patch(url, json=edit, headers=owner)).json()
    assert saved["lines"][0]["diffCost"] == -3
    assert (await client.patch(url, json=edit, headers=owner)).status_code == 409
    assert (await client.post(url + "/close?revision=0", headers=owner)).status_code == 409
    posted = (await client.post(url + "/close?revision=1", headers=owner)).json()
    assert posted["shortageCost"] == 3 and posted["surplusCost"] == 0
    assert (await client.get("/api/accounting/integrity", headers=owner)).json()["ok"]


async def test_stock_count_blocks_stale_snapshot_before_save_and_keeps_later_sales(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner, base="dona", pack=None, base_price=100)
    await receive(client, owner, p, 10, 50)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    count = (await client.post("/api/counts", json={}, headers=owner)).json()
    url = f"/api/counts/{count['id']}"
    line = count["lines"][0]
    assert line["current"] == 10
    sale = {"lines": [{"productId": p["id"], "unitId": p["units"][0]["id"], "qty": 1}], "payments": {"cash": 100}}

    async def save(**fields):
        return await client.patch(
            url, json={"revision": count["revision"], "lines": [{"id": line["id"], **fields}]}, headers=owner
        )

    assert (await client.post("/api/pos/sales", headers=owner, json=sale)).status_code == 201
    for value in (10, 8):
        assert (await save(current=10, counted=value)).status_code == 409
    assert (await save(counted=10)).status_code == 409
    for value in (True, "1.5", 1.5, -1, 1_000_000_001):
        assert (await save(current=9, counted=value)).status_code == 422
    fresh = (await client.get(url, headers=owner)).json()
    assert fresh["revision"] == count["revision"] and fresh["lines"][0]["counted"] is None
    assert fresh["lines"][0]["current"] == 9
    saved = (await save(current=9, counted=8)).json()
    assert saved["lines"][0]["diffCost"] == -50
    assert (await client.post("/api/pos/sales", headers=owner, json=sale)).status_code == 201
    closed = (await client.post(url + "/close?revision=1", headers=owner)).json()
    assert closed["shortageCost"] == 50 and closed["surplusCost"] == 0
    product = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()
    assert product["stock"]["sellable"] == 7
    assert (await client.get("/api/accounting/integrity", headers=owner)).json()["ok"]


async def test_cancelled_purchase_cannot_restore_stock_or_input_vat(client, owner):
    await fund(client, owner)
    await client.patch("/api/settings/tax", json={"regime": "vat"}, headers=owner)
    p = await make_product(client, owner, pack=None)
    purchase = await receive(client, owner, p, 2, 112, vat_rate=12)
    cancel_url = f"/api/purchases/{purchase['id']}/cancel"
    count = (await client.post("/api/counts", json={}, headers=owner)).json()
    original = count["lines"][0]["batchId"]
    assert (await client.post(cancel_url, headers=owner)).status_code == 409
    assert await balance(client, owner, "4410") == 24
    assert (await client.post(f"/api/counts/{count['id']}/cancel", headers=owner)).status_code == 200
    assert (await client.post(cancel_url, headers=owner)).status_code == 200
    assert await balance(client, owner, "4410") == 0

    count = (await client.post("/api/counts", json={}, headers=owner)).json()
    assert count["lines"] == []
    add = await client.post(f"/api/counts/{count['id']}/lines", json={"productId": p["id"]}, headers=owner)
    assert add.status_code == 409 and "kirim" in add.json()["detail"]
    assert (await client.post(f"/api/counts/{count['id']}/cancel", headers=owner)).status_code == 200

    # Javonda topilgan tovar uchun yangi, QQS hisobga olinmagan partiya kerak.
    added = await client.post(f"/api/products/{p['id']}/adjust", headers=owner,
                              json={"qty": 1, "reason": "Javonda topildi", "unitCost": 100})
    assert added.status_code == 200, added.text
    batch = (await client.get("/api/batches", params={"productId": p["id"]}, headers=owner)).json()[0]
    assert batch["id"] != original
    data = {"reason": "expired", "lines": [{"batchId": batch["id"], "qty": 1}]}
    assert (await client.post("/api/writeoffs", headers=owner, json=data)).status_code == 201
    assert await balance(client, owner, "6412") == 0
    assert await balance(client, owner, "9430") == 100
    assert (await client.get("/api/accounting/integrity", headers=owner)).json()["ok"]
