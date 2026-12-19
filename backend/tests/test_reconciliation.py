"""Sotuv → smena → hisobot → buxgalteriya bo‘yicha nazorat misollari."""

import asyncio
import io

import pytest
from conftest import fund, make_product, make_user, receive
from openpyxl import load_workbook

from app import fiscal
from app.db import SessionLocal
from app.models import Sale, SaleReturn
from app.money import gross_dividend, percent, share


async def get(client, owner, url):
    r = await client.get(url, headers=owner)
    assert r.status_code == 200, r.text
    return r.json()


async def prepare(client, owner, **kwargs):
    await fund(client, owner)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    return await make_product(client, owner, base="dona", base_price=11200, pack=None, **kwargs)


def body(p, qty=1, **payments):
    return {
        "lines": [{"productId": p["id"], "unitId": p["units"][0]["id"], "qty": qty}],
        "payments": payments or {"cash": 11200 * qty},
    }


async def test_vat_partial_refund_reconciles_every_report(client, owner):
    await client.patch("/api/settings/tax", json={"regime": "vat"}, headers=owner)
    p = await prepare(client, owner, vatRate=12)
    await receive(client, owner, p, 5, 5600, vat_rate=12)
    r = await client.post("/api/pos/sales", json=body(p, 3, cash=13600, card=20000), headers=owner)
    assert r.status_code == 201, r.text
    sale = r.json()
    assert sale["profit"] == 15000
    url = f"/api/pos/sales/{sale['id']}/return"
    for lines in ([], [{"lineId": sale["lines"][0]["id"], "qty": 1}] * 2):
        assert (await client.post(url, json={"lines": lines}, headers=owner)).status_code == 422
    r = await client.post(url, json={"lines": lines[:1]}, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["return"]["vatTotal"] == 1200
    pnl = await get(client, owner, "/api/accounting/pnl")
    assert pnl["grossProfit"] == 10000
    dash = await get(client, owner, "/api/dashboard")
    assert dash["today"]["grossProfit"] == dash["series"][-1]["profit"] == 10000
    assert sum(h["today"] for h in dash["hours"]) == 22400
    assert dash["today"]["avgCheck"] == 22400
    shift = dash["shift"]["report"]
    assert shift["vat"] == 2400
    assert shift["grossProfit"] == shift["products"][0]["profit"] == 10000
    for key in ["day", "product", "category", "payment", "cashier", "hour", "customer", "weekday"]:
        totals = (await get(client, owner, f"/api/reports/sales?group={key}"))["totals"]
        assert (totals["net"], totals["vat"], totals["cost"], totals["profit"]) == (22400, 2400, 10000, 10000)
        assert (totals["margin"], totals["count"]) == (50, 1)
    for key in ["abc", "products"]:
        rows = await get(client, owner, f"/api/reports/{key}")
        assert rows["items"][0]["profit"] == 10000
    detail = await get(client, owner, f"/api/sales/{sale['id']}")
    assert detail["profit"] == 10000
    assert (await get(client, owner, f"/api/sales/by-number/{sale['number']}")) == detail


async def test_idempotency_and_stock(client, owner):
    p = await prepare(client, owner)
    await receive(client, owner, p, 2, 5000)
    data = dict(body(p), clientRef="retry-same")
    a, b = await asyncio.gather(*(client.post("/api/pos/sales", json=data, headers=owner) for _ in range(2)))
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    data["payments"]["cash"] = 12000
    assert (await client.post("/api/pos/sales", json=data, headers=owner)).status_code == 409
    assert (await get(client, owner, f"/api/products/{p['id']}"))["stock"]["sellable"] == 1


async def test_zero_value_return_prevents_void_and_double_refund(client, owner):
    p = await prepare(client, owner)
    await receive(client, owner, p, 2, 1000)
    data = body(p, cash=11200)
    data["lines"].append({**data["lines"][0], "discount": 11200})
    sale = (await client.post("/api/pos/sales", json=data, headers=owner)).json()
    url = f"/api/pos/sales/{sale['id']}"
    line = next(x for x in sale["lines"] if not x["total"])
    r = await client.post(url + "/return", json={"lines": [{"lineId": line["id"], "qty": 1}]}, headers=owner)
    assert r.status_code == 200
    assert (await client.post(url + "/void", json={}, headers=owner)).status_code == 409


@pytest.mark.parametrize("paid", [0, 12])
async def test_purchase_and_split_input_vat(client, owner, paid):
    await client.patch("/api/settings/tax", json={"regime": "vat"}, headers=owner)
    p = await prepare(client, owner, vatRate=12)
    s1, s2 = [
        (await client.post("/api/suppliers", json={"name": name}, headers=owner)).json()["id"]
        for name in ("Agro", "Farm")
    ]
    data = {"supplierId": s1, "lines": [{**body(p, 3)["lines"][0], "cost": 4, "vatRate": 12}]}
    d = (await client.post("/api/purchases", json=data, headers=owner)).json()
    url = f"/api/purchases/{d['id']}/post"
    assert (await client.post(url, json={"paidNow": 13}, headers=owner)).status_code == 422
    assert (await client.post(url, json={"paidNow": paid}, headers=owner)).json()["vatTotal"] == 1
    batch = (await get(client, owner, "/api/batches"))[0]
    w = {"reason": "supplier_return", "supplierId": s2, "lines": [{"batchId": batch["id"], "qty": 1}]}
    assert (await client.post("/api/writeoffs", json=w, headers=owner)).status_code == 422
    w["supplierId"] = s1
    for _ in range(3):
        assert (await client.post("/api/writeoffs", json=w, headers=owner)).status_code == 201
    supplier = await get(client, owner, f"/api/suppliers/{s1}")
    assert supplier["debt"] == -paid
    assert sum(x["amount"] for x in supplier["history"] if x["type"] == "return") == -12


async def test_resold_mark_not_released_by_previous_receipt(client, owner):
    p = await prepare(client, owner, marked=True)
    await receive(client, owner, p, 2, 5000)
    data = body(p, 2, cash=12400, card=10000)
    data["lines"][0]["markingCodes"] = ["mark-a", "mark-b"]
    sale = (await client.post("/api/pos/sales", json=data, headers=owner)).json()
    url = f"/api/pos/sales/{sale['id']}/return"
    req = {"lines": [{"lineId": sale["lines"][0]["id"], "qty": 1}]}
    assert (await client.post(url, json=req, headers=owner)).status_code == 200
    new = body(p)
    new["lines"][0]["markingCodes"] = ["mark-a"]
    assert (await client.post("/api/pos/sales", json=new, headers=owner)).status_code == 201
    r = (await client.post(url, json=req, headers=owner)).json()["return"]
    async with SessionLocal() as session:
        ret = await session.get(SaleReturn, r["id"])
        payload = fiscal.return_payload(ret, ret.sale, {})
        assert "mark-b" in str(payload) and "mark-a" not in str(payload)
    assert (await client.post("/api/pos/sales", json=new, headers=owner)).status_code == 409


async def test_permissions_change_invalidates_session(client, owner):
    h = await make_user(client, owner, "kassir1", "cashier")
    uid = (await get(client, h, "/api/auth/me"))["id"]
    assert (
        await client.post("/api/auth/setup", json={"username": "changed", "password": "passcode-test"}, headers=h)
    ).status_code == 409
    assert (await client.patch(f"/api/staff/{uid}", json={"role": "manager"}, headers=owner)).status_code == 200
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401


def test_fractional_rates_and_large_amounts():
    assert percent(100_000, 1.235) == 1235
    assert percent(5, 10) == 1
    assert gross_dividend(100, 20) == 125
    with pytest.raises(ValueError):
        gross_dividend(100, 100)
    for total in (0, 1, 97, 1000000000000):
        assert sum(share(total, i + 1, 17) - share(total, i, 17) for i in range(17)) == total


async def test_shift_refund_and_integrity(client, owner):
    p = await prepare(client, owner)
    await receive(client, owner, p, 3, 5000)
    data = body(p, card=11200)
    data["lines"][0]["expectedPrice"] = 12500
    assert (await client.post("/api/pos/sales", json=data, headers=owner)).status_code == 409
    data["lines"][0]["expectedPrice"] = 11200
    sale = (await client.post("/api/pos/sales", json=data, headers=owner)).json()
    r = await client.post("/api/shifts/close", json={"countedCash": 0, "fiscalAck": True}, headers=owner)
    assert r.status_code == 200, r.text
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    r = await client.post(f"/api/pos/sales/{sale['id']}/return", json={"method": "card"}, headers=owner)
    assert r.status_code == 200, r.text
    assert [s["salesNet"] for s in (await get(client, owner, "/api/shifts"))["items"]] == [-11200, 11200]
    url = "/api/accounting/integrity"
    assert (await get(client, owner, url))["ok"]
    async with SessionLocal() as session:
        row = await session.get(Sale, sale["id"])
        row.paid_card += 1
        await session.commit()
    audit = await get(client, owner, url)
    assert not audit["ok"] and next(i for i in audit["items"] if i["key"] == "sales")["system"] == 1


async def test_filtered_catalog_excel_and_integer_settings(client, owner):
    p = await prepare(client, owner)
    await receive(client, owner, p, 3, 5000)
    await make_product(client, owner, name="Vitamin B", barcode="4780000000024")
    for query, expected in [("filter=out", "Vitamin B"), ("q=iver", p["name"])]:
        r = await client.get("/api/products-export.xlsx?" + query, headers=owner)
        assert r.status_code == 200
        book = load_workbook(io.BytesIO(r.content))
        names = [row[0] for row in book.active.values if row[0] in ("Vitamin B", p["name"])]
        assert names == [expected]
    r = await client.patch("/api/settings/tax", json={"vatRate": 11.5}, headers=owner)
    assert r.status_code == 422
    r = await client.patch("/api/settings/tax", json={"pitRate": 11.5}, headers=owner)
    assert r.status_code == 200
