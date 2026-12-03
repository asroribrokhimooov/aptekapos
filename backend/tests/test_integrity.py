"""Hisob-kitob hech qachon "uzilmasligi" kerak: noqulay (bo'linmaydigan) narxlar, tez kirim, qoldiq tuzatish,
qaytarish, hisobdan chiqarish va inventarizatsiyadan keyin ham kassa, ombor va qarzlar jurnal bilan tiyinigacha teng."""

from conftest import fund, make_user


async def integrity_ok(client, h):
    res = await client.get("/api/accounting/integrity", headers=h)
    assert res.status_code == 200, res.text
    body = res.json()
    bad = [i for i in body["items"] if not i["ok"]]
    assert body["ok"], bad
    return body


async def test_ledger_always_matches(client, owner):
    await fund(client, owner, cash=100_000, bank=0)
    sup = (await client.post("/api/suppliers", json={"name": "VetFarm"}, headers=owner)).json()
    # 3 ml lik "noqulay" qadoq: 1 ml tannarxi = 10 000 / 3 = 3333.33...
    res = await client.post(
        "/api/products",
        json={
            "name": "Tilozin 3 ml",
            "baseUnit": "ml",
            "units": [{"name": "ml", "factor": 1, "price": 4500}, {"name": "ampula", "factor": 3, "price": 13000, "isDefault": True}],
            "receive": {"qty": 7, "cost": 10000, "expiry": "2030-01-01", "source": "supplier", "supplierId": sup["id"], "paid": 30000},
        },
        headers=owner,
    )  # fmt: skip
    assert res.status_code == 201, res.text
    p = res.json()
    assert p["stock"]["sellable"] == 21
    assert (await client.get(f"/api/suppliers/{sup['id']}", headers=owner)).json()["debt"] == 40000
    await integrity_ok(client, owner)

    ml = next(u for u in p["units"] if u["name"] == "ml")
    amp = next(u for u in p["units"] if u["name"] == "ampula")

    # Naqd sotib olingan tez kirim, boshqa tan narx bilan va yangi sotuv narxi bilan
    res = await client.post(
        f"/api/products/{p['id']}/receive",
        json={"qty": 2, "cost": 10001, "source": "cash", "salePrice": 14000},
        headers=owner,
    )
    assert res.status_code == 200, res.text
    assert next(u for u in res.json()["units"] if u["name"] == "ampula")["price"] == 14000

    cashier = await make_user(client, owner, "kassir", "cashier", pin="1234")
    assert (await client.post("/api/shifts/open", json={"openingCash": 50_000}, headers=cashier)).status_code == 201
    # 1 ml lab sotish — har biri kasr tannarx
    for _ in range(5):
        r = await client.post(
            "/api/pos/sales",
            json={"lines": [{"productId": p["id"], "unitId": ml["id"], "qty": 1}], "payments": {"cash": 4500}},
            headers=cashier,
        )
        assert r.status_code == 201, r.text
    sale = (
        await client.post(
            "/api/pos/sales",
            json={"lines": [{"productId": p["id"], "unitId": amp["id"], "qty": 2}], "payments": {"card": 28000}},
            headers=cashier,
        )
    ).json()
    await integrity_ok(client, owner)

    # Qisman qaytarish
    r = await client.post(
        f"/api/pos/sales/{sale['id']}/return",
        json={"lines": [{"lineId": sale["lines"][0]["id"], "qty": 1}], "method": "card", "reason": "Ortiqcha"},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    await integrity_ok(client, owner)

    # Qoldiqni qo'lda kamaytirish va ko'paytirish — sabab majburiy
    stock = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()["stock"]["total"]
    r = await client.post(f"/api/products/{p['id']}/adjust", json={"qty": stock - 4, "reason": ""}, headers=owner)
    assert r.status_code == 422
    r = await client.post(
        f"/api/products/{p['id']}/adjust", json={"qty": stock - 4, "reason": "Singan ampulalar"}, headers=owner
    )
    assert r.status_code == 200, r.text
    assert r.json()["stock"]["total"] == stock - 4
    await integrity_ok(client, owner)
    r = await client.post(
        f"/api/products/{p['id']}/adjust", json={"qty": stock + 1, "reason": "Qayta sanaldi"}, headers=owner
    )
    assert r.status_code == 200, r.text
    await integrity_ok(client, owner)

    # Kassir qoldiqni o'zgartira olmaydi
    r = await client.post(f"/api/products/{p['id']}/adjust", json={"qty": 0, "reason": "test qilish"}, headers=cashier)
    assert r.status_code == 403

    # Narx o'zgarishi jurnalga «eski → yangi» bo'lib tushadi
    full = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()
    units = [{**u, "price": 4700 if u["name"] == "ml" else u["price"]} for u in full["units"]]
    r = await client.put(
        f"/api/products/{p['id']}", json={**full, "units": units, "receive": None, "minStock": 6}, headers=owner
    )
    assert r.status_code == 200, r.text

    hist = (await client.get(f"/api/products/{p['id']}/history", headers=owner)).json()
    actions = [h["action"] for h in hist["log"]]
    assert {"product.create", "stock.receive", "stock.adjust", "product.update"} <= set(actions)
    upd = next(h for h in hist["log"] if h["action"] == "product.update")
    fields = {c["field"]: (c["from"], c["to"]) for c in upd["details"]["changes"]}
    assert fields["Sotuv narxi (ml)"] == (4500, 4700)
    assert fields["Minimal qoldiq"] == (0, 6)
    adj = [h for h in hist["log"] if h["action"] == "stock.adjust"]
    assert adj[-1]["details"]["before"] == stock and adj[-1]["details"]["after"] == stock - 4
    assert any(m["kind"] == "adjust" for m in hist["moves"])

    # Umumiy jurnalda ham ko'rinadi
    audit = (await client.get("/api/audit?action=stock", headers=owner)).json()
    assert audit["total"] >= 3

    # Inventarizatsiya va hisobdan chiqarishdan keyin ham mos
    batches = (await client.get(f"/api/batches?productId={p['id']}", headers=owner)).json()
    items = batches["items"] if isinstance(batches, dict) else batches
    b = next(x for x in items if x["qtyLeft"] > 0)
    r = await client.post(
        "/api/writeoffs", json={"reason": "damaged", "lines": [{"batchId": b["id"], "qty": 1}]}, headers=owner
    )
    assert r.status_code in (200, 201), r.text
    await integrity_ok(client, owner)

    # Smena yopish
    r = await client.post(
        "/api/shifts/close", json={"countedCash": 50_000 + 5 * 4500, "fiscalAck": True}, headers=cashier
    )
    assert r.status_code in (200, 201), r.text
    await integrity_ok(client, owner)

    # Analitika
    an = (await client.get("/api/reports/products", headers=owner)).json()
    row = next(i for i in an["items"] if i["productId"] == p["id"])
    assert row["qty"] == 5 + 2 * 3 - 3
    assert row["receipts"] == 6
    assert row["trend"] == "new"
    assert an["summary"]["productsSold"] >= 1
    assert sum(sum(r) for r in an["heatmap"]) == 6
    x = await client.get("/api/reports/products?format=xlsx", headers=owner)
    assert x.status_code == 200 and x.content[:2] == b"PK"


async def test_cannot_spend_missing_money(client, owner):
    cats = (await client.get("/api/cash/categories", headers=owner)).json()
    cat = cats[0]["id"]
    # Kassa bo'sh — xarajat qilib bo'lmaydi, kassa minusga tushmaydi
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "expense", "amount": 5_000_000, "method": "cash", "categoryId": cat},
        headers=owner,
    )
    assert r.status_code == 409, r.text
    assert "yetarli emas" in r.json()["detail"]
    r = await client.post(
        "/api/cash/operations", json={"kind": "deposit", "amount": 300_000, "method": "cash"}, headers=owner
    )
    assert r.status_code in (200, 201), r.text
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "expense", "amount": 300_001, "method": "cash", "categoryId": cat},
        headers=owner,
    )
    assert r.status_code == 409
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "expense", "amount": 300_000, "method": "cash", "categoryId": cat},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    bal = (await client.get("/api/cash/balances", headers=owner)).json()
    assert bal["cash"] == 0, bal
    await integrity_ok(client, owner)
