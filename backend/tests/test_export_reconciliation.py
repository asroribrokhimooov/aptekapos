"""Eksport, mijozning butun tarixi va hisobotlar bir xil qiymat berishi kerak."""

import io
import json
import zipfile

from conftest import fund, make_product, receive

from app.db import SessionLocal
from app.models import CashMovement, Sale


async def exports(client, owner):
    r = await client.get(
        "/api/backup/export", params={"sections": "kassa,klientlar,ombor", "formats": "json"}, headers=owner
    )
    assert r.status_code == 200, r.text
    tables = {}
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        for name in ("Kassa/kassa.json", "Klientlar/klientlar.json", "Ombor/ombor.json"):
            tables.update(json.loads(z.read(name))["tables"])
    return tables


async def post(client, owner, path, data):
    r = await client.post("/api/" + path, headers=owner, json=data)
    assert r.status_code in (200, 201), r.text
    return r.json()


async def test_export_inventory_and_suppliers(client, owner):
    await fund(client, owner)
    product = await make_product(client, owner, factor=2)
    for _ in range(2):
        await receive(client, owner, product, 1, 5)
    count = await post(client, owner, "counts", {})
    url = f"counts/{count['id']}"
    body = {"revision": count["revision"], "lines": [{"id": line["id"], "counted": 1} for line in count["lines"]]}
    r = await client.patch("/api/" + url, headers=owner, json=body)
    assert r.status_code == 200
    await post(client, owner, url + "/close?revision=" + str(r.json()["revision"]), {})
    await post(client, owner, "suppliers", {"name": "A", "openingDebt": 230})
    vendor = await post(client, owner, "suppliers", {"name": "B"})
    payment = {"kind": "supplier_payment", "amount": 70, "supplierId": vendor["id"], "evidence": "PK-10"}
    await post(client, owner, "cash/operations", payment)
    t = await exports(client, owner)
    batches = t["Partiyalar (qoldiq va muddat)"]
    assert [row["Qoldiq tannarxi"] for row in batches] == [2, 2]
    assert t["Tovarlar"][0]["Qoldiq tannarxi"] == 4
    assert (await client.get("/api/dashboard", headers=owner)).json()["stock"]["value"] == 4
    debts = (await client.get("/api/reports/debts", headers=owner)).json()
    vendors = t["Yetkazib beruvchilar"]
    assert sum(s["Bizning qarzimiz"] for s in vendors) == debts["payable"] == 230
    assert sum(s["Berilgan bo‘nak"] for s in vendors) == debts["supplierPrepaid"] == 70
    assert t["Pul harakatlari"][-1]["Asos hujjati"] == "PK-10"
    assert (await client.get("/api/accounting/integrity", headers=owner)).json()["ok"]


async def test_customer_debt_return_writeoff_and_mixed_units(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 5, 30000)
    await post(client, owner, "shifts/open", {"openingCash": 0})
    cid = (await post(client, owner, "customers", {"name": "Ferma", "openingDebt": 2000}))["id"]
    lines = [{"productId": p["id"], "unitId": u["id"], "qty": 2} for u in p["units"]]
    body = {"customerId": cid, "lines": lines, "payments": {"card": 1800, "credit": 84000}}
    sale = await post(client, owner, "pos/sales", body)
    line = next(x for x in sale["lines"] if x["price"] == 42000)
    await post(client, owner, f"pos/sales/{sale['id']}/return", {"method": "credit", "lines": [{"lineId": line["id"], "qty": 1}]})
    customer = (await client.get(f"/api/customers/{cid}", headers=owner)).json()
    assert customer["purchasesTotal"] == customer["sales"][0]["netTotal"] == 43800
    assert customer["sales"][0]["netCredit"] == 42000
    assert customer["debt"] == 44000
    assert [(f["unit"], f["qty"], f["total"]) for f in customer["favorites"]] == [
        ("flakon", 1, 42000), ("ml", 2, 1800),
    ]
    await post(client, owner, f"accounting/doubtful/{cid}/write-off", {})
    customer = (await client.get(f"/api/customers/{cid}", headers=owner)).json()
    assert sum(x["amount"] for x in customer["debtHistory"]) == customer["debt"] == 0
    t = await exports(client, owner)
    assert any(m["Hisob"] == "Yo‘ldagi pul (5710)" and m["Summa"] == 1800 for m in t["Pul harakatlari"])
    history = t["Nasiya va to'lovlar"]
    assert len(history) == 4
    assert sum((x["Qarzga yozildi"] or 0) - (x["Qarz kamaydi"] or 0) for x in history) == 0
    assert (await client.get("/api/accounting/integrity", headers=owner)).json()["ok"]


async def test_customer_history_beyond_200(client, owner):
    cid = (await post(client, owner, "customers", {"name": "Ferma"}))["id"]
    async with SessionLocal() as session:
        for i in range(201):
            amount = 10 + i
            session.add(Sale(number=f"S-{i}", customer_id=cid, total=amount, paid_credit=amount))
            session.add(CashMovement(kind="customer_payment", account="cash", method="cash", customer_id=cid, amount=amount))
        await session.commit()
    detail = (await client.get(f"/api/customers/{cid}", headers=owner)).json()
    assert detail["purchasesCount"] == len(detail["sales"]) == 201
    assert detail["purchasesTotal"] == sum(range(10, 211))
    assert len(detail["debtHistory"]) == 402
    assert sum(d["amount"] for d in detail["debtHistory"]) == 0
