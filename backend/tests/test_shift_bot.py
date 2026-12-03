"""Smena tarixi: smenada nima sotilgani tovarlar bo'yicha saqlanadi; bot uchun xizmat so'rovlari."""

from datetime import date

from conftest import fund, make_product, make_user, receive

SVC = {"X-Service-Token": "svc"}


async def test_shift_products_and_bot_service(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 10, 32000)
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    ml = next(u for u in p["units"] if u["name"] == "ml")
    cashier = await make_user(client, owner, "kassir", "cashier", pin="1234")

    # 1-smena: 2 flakon + 5 ml, keyin 1 flakon qaytariladi
    assert (await client.post("/api/shifts/open", json={"openingCash": 0}, headers=cashier)).status_code == 201
    s1 = (
        await client.post(
            "/api/pos/sales",
            json={"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 2}, {"productId": p["id"], "unitId": ml["id"], "qty": 5}], "payments": {"cash": 88500}},
            headers=cashier,
        )
    ).json()  # fmt: skip
    r = await client.post(
        f"/api/pos/sales/{s1['id']}/return",
        json={"lines": [{"lineId": s1["lines"][0]["id"], "qty": 1}], "method": "cash", "reason": "test"},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    closed = (
        await client.post("/api/shifts/close", json={"countedCash": 46500, "fiscalAck": True}, headers=cashier)
    ).json()
    first_id = closed["id"]

    # 2-smena: boshqa sotuv — 1-smena ma'lumoti o'zgarmasligi kerak
    assert (await client.post("/api/shifts/open", json={"openingCash": 46500}, headers=cashier)).status_code == 201
    await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 3}], "payments": {"card": 126000}},
        headers=cashier,
    )

    old = (await client.get(f"/api/shifts/{first_id}", headers=owner)).json()
    assert old["status"] == "closed"
    prods = {x["unit"]: x for x in old["report"]["products"]}
    assert prods["flakon"]["qty"] == 2 and prods["flakon"]["returnedQty"] == 1 and prods["flakon"]["netQty"] == 1
    assert prods["flakon"]["net"] == 42000
    assert prods["ml"]["netQty"] == 5 and prods["ml"]["net"] == 4500
    assert old["report"]["net"] == 46500
    sales = (await client.get(f"/api/sales?shiftId={first_id}&lines=true", headers=owner)).json()
    assert sales["total"] == 1 and sales["items"][0]["lines"]

    cur = (await client.get("/api/shifts/current", headers=owner)).json()
    assert [x["netQty"] for x in cur["report"]["products"]] == [3]

    # Bot xizmatlari
    shifts = (await client.get("/service/shifts", headers=SVC)).json()
    assert [s["status"] for s in shifts] == ["open", "closed"]
    assert shifts[1]["salesNet"] == 46500
    one = (await client.get(f"/service/shifts/{first_id}", headers=SVC)).json()
    assert one["report"]["products"]
    today = date.today().isoformat()
    per = (await client.get(f"/service/period?from={today}&to={today}", headers=SVC)).json()
    assert per["summary"]["count"] == 2 and per["previous"]["count"] == 0
    an = (await client.get("/service/analytics?days=30", headers=SVC)).json()
    assert an["topQty"][0]["product"] == p["name"]
    assert (await client.get("/service/integrity", headers=SVC)).json()["ok"]
    for kind in ("products", "days", "analytics", "stock", "debts", "cashbook"):
        x = await client.get(f"/service/xlsx?kind={kind}&from={today}&to={today}", headers=SVC)
        assert x.status_code == 200 and x.content[:2] == b"PK", kind
    assert (await client.get("/service/xlsx?kind=bad", headers=SVC)).status_code == 422
    assert (await client.get("/service/shifts")).status_code == 401
