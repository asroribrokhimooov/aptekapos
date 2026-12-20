"""To'liq ish kuni: kirim -> smena -> sotuv -> qaytarish -> pul -> smena yopish -> buxgalteriya va soliq."""

import io

from conftest import fund, make_product, make_user, receive
from openpyxl import load_workbook


async def trial_ok(client, h):
    res = await client.get("/api/accounting/trial-balance", headers=h)
    assert res.status_code == 200, res.text
    t = res.json()["totals"]
    assert t["debit"] == t["credit"]
    assert t["closingDebit"] == t["closingCredit"]
    bs = (await client.get("/api/accounting/balance-sheet", headers=h)).json()
    assert bs["balanced"], bs
    return res.json()


async def test_full_day(client, owner):
    # Yetkazib beruvchi va tovar
    sup = (await client.post("/api/suppliers", json={"name": "VetFarm MChJ"}, headers=owner)).json()
    p = await make_product(client, owner)
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    ml = next(u for u in p["units"] if u["name"] == "ml")
    # 20 flakon x 32 000 = 640 000 (1 ml = 640)
    await receive(client, owner, p, 20, 32000, supplier_id=sup["id"])
    sup = (await client.get(f"/api/suppliers/{sup['id']}", headers=owner)).json()
    assert sup["debt"] == 640_000
    prod = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()
    assert prod["stock"]["sellable"] == 1000

    # Sotuvdan oldin smena ochilishi shart
    res = await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}], "payments": {"cash": 42000}},
        headers=owner,
    )
    assert res.status_code == 409

    cashier = await make_user(client, owner, "kassir", "cashier", pin="1234")
    res = await client.post("/api/shifts/open", json={"openingCash": 100_000}, headers=cashier)
    assert res.status_code == 201, res.text

    # Skaner: qadoq shtrix-kodi flakonni qaytaradi
    scan = (await client.get("/api/pos/scan/4780000000017", headers=cashier)).json()
    assert scan["unitId"] == flakon["id"]

    # 1) 2 flakon + 10 ml, naqd 100 000 (qaytim 6 000)
    sale = await client.post(
        "/api/pos/sales",
        json={
            "lines": [
                {"productId": p["id"], "unitId": flakon["id"], "qty": 2},
                {"productId": p["id"], "unitId": ml["id"], "qty": 10},
            ],
            "payments": {"cash": 100_000},
        },
        headers=cashier,
    )
    assert sale.status_code == 201, sale.text
    sale = sale.json()
    assert sale["total"] == 2 * 42000 + 10 * 900 == 93_000
    assert sale["change"] == 7_000
    # Kassir tannarx va foydani ko'rmaydi; ega — ko'radi
    assert sale["costTotal"] is None and sale["profit"] is None
    assert all(line["cost"] is None for line in sale["lines"])
    full = (await client.get(f"/api/sales/{sale['id']}", headers=owner)).json()
    assert full["costTotal"] == 110 * 640
    assert full["profit"] == 93_000 - 110 * 640

    # Kassir narxni o'zgartira olmaydi, katta chegirma bera olmaydi
    res = await client.post(
        "/api/pos/sales",
        json={
            "lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1, "price": 30000}],
            "payments": {"cash": 30000},
        },
        headers=cashier,
    )
    assert res.status_code == 403
    res = await client.post(
        "/api/pos/sales",
        json={
            "lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}],
            "discountPct": 20,
            "payments": {"cash": 42000},
        },
        headers=cashier,
    )
    assert res.status_code == 403
    # Egasining PIN kodi bilan — mumkin
    await client.post("/api/auth/me/pin", json={"password": "apteka-admin", "pin": "7391"}, headers=owner)
    res = await client.post(
        "/api/pos/sales",
        json={
            "lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}],
            "discountPct": 10,
            "approvePin": "7391",
            "payments": {"card": 37800},
        },
        headers=cashier,
    )
    assert res.status_code == 201, res.text
    assert res.json()["total"] == 37_800

    # 2) Nasiya: mijoz kerak
    res = await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}], "payments": {"credit": 42000}},
        headers=cashier,
    )
    assert res.status_code == 422
    cust = (
        await client.post("/api/customers", json={"name": "Fermer Akmal", "phone": "+998901112233"}, headers=cashier)
    ).json()
    credit_sale = await client.post(
        "/api/pos/sales",
        json={
            "lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 3}],
            "customerId": cust["id"],
            "payments": {"cash": 26000, "credit": 100_000},
        },
        headers=cashier,
    )
    assert credit_sale.status_code == 201, credit_sale.text
    cust = (await client.get(f"/api/customers/{cust['id']}", headers=owner)).json()
    assert cust["debt"] == 100_000

    # Qarz to'lovi (kassir mumkin)
    res = await client.post(
        "/api/cash/operations",
        json={"kind": "customer_payment", "amount": 40_000, "customerId": cust["id"]},
        headers=cashier,
    )
    assert res.status_code == 201, res.text
    # Kassir egasi pul olishini kirita olmaydi
    res = await client.post("/api/cash/operations", json={"kind": "withdrawal", "amount": 1000}, headers=cashier)
    assert res.status_code == 403

    # Xarajat
    cats = (await client.get("/api/cash/categories", headers=owner)).json()
    rent = next(c for c in cats if c["name"] == "Ijara")
    res = await client.post(
        "/api/cash/operations",
        json={"kind": "expense", "amount": 50_000, "categoryId": rent["id"], "note": "Noyabr"},
        headers=owner,
    )
    assert res.status_code == 201, res.text

    # 3) Qaytarish: 1-chekdan 1 flakon, PIN bilan
    res = await client.post(
        f"/api/pos/sales/{sale['id']}/return",
        json={"lines": [{"lineId": sale["lines"][0]["id"], "qty": 1}], "method": "cash"},
        headers=cashier,
    )
    assert res.status_code == 403  # PIN kerak
    res = await client.post(
        f"/api/pos/sales/{sale['id']}/return",
        json={
            "lines": [{"lineId": sale["lines"][0]["id"], "qty": 1}],
            "method": "cash",
            "approvePin": "7391",
            "reason": "Mijoz fikrini o'zgartirdi",
        },
        headers=cashier,
    )
    assert res.status_code == 200, res.text
    assert res.json()["return"]["total"] == 42_000
    assert res.json()["sale"]["status"] == "partial_return"

    # Qoldiq: 1000 - 110 - 50 - 150 + 50 = 740
    prod = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()
    assert prod["stock"]["sellable"] == 740

    # Smena: kutilgan naqd = 100 000 + 93 000 + 26 000 + 40 000 - 50 000 - 42 000 = 167 000
    cur = (await client.get("/api/shifts/current", headers=cashier)).json()
    assert cur["report"]["expectedCash"] == 167_000
    closed = await client.post("/api/shifts/close", json={"countedCash": 166_000, "fiscalAck": True}, headers=cashier)
    assert closed.status_code == 200, closed.text
    assert closed.json()["difference"] == -1000

    # Buxgalteriya muvozanatda
    await trial_ok(client, owner)
    pnl = (await client.get("/api/accounting/pnl", headers=owner)).json()
    revenue = 93_000 + 37_800 + 126_000
    assert pnl["revenue"] == revenue
    assert pnl["returns"] == 42_000
    assert pnl["adminExpenses"] == 50_000
    assert pnl["cogs"] == (110 + 50 + 150 - 50) * 640

    # Soliq (aylanma 4%)
    tax = (await client.get("/api/taxes", headers=owner)).json()
    turnover = next(i for i in tax["items"] if i["type"] == "turnover")
    assert turnover["base"] == revenue - 42_000
    assert turnover["amount"] == round((revenue - 42_000) * 0.04)
    res = await client.post("/api/taxes/accrue", json={"period": tax["period"], "taxType": "turnover"}, headers=owner)
    assert res.status_code == 200, res.text
    # Qayta hisoblash eski yozuvni almashtiradi
    res = await client.post("/api/taxes/accrue", json={"period": tax["period"], "taxType": "turnover"}, headers=owner)
    assert res.json()["budgetDebt"] == turnover["amount"]
    pnl = (await client.get("/api/accounting/pnl", headers=owner)).json()
    assert pnl["tax"] == turnover["amount"]
    await trial_ok(client, owner)

    # Kassir hisobotlarni ko'ra olmaydi
    assert (await client.get("/api/accounting/pnl", headers=cashier)).status_code == 403
    assert (await client.get("/api/reports/sales", headers=cashier)).status_code == 403

    # Hisobotlar ishlaydi (json va xlsx)
    for path in (
        "/api/reports/sales?group=product",
        "/api/reports/sales?group=day",
        "/api/reports/sales?group=payment",
        "/api/reports/stock-turnover",
        "/api/reports/cashbook",
        "/api/reports/debts",
        "/api/reports/abc",
        "/api/reports/expenses",
        "/api/reports/dead-stock",
        "/api/reports/batches-value",
    ):
        assert (await client.get(path, headers=owner)).status_code == 200, path
        sep = "&" if "?" in path else "?"
        x = await client.get(f"{path}{sep}format=xlsx", headers=owner)
        assert x.status_code == 200 and x.content[:2] == b"PK", path
    turnover_report = (await client.get("/api/reports/stock-turnover", headers=owner)).json()
    row = turnover_report["items"][0]
    assert row["closingQty"] == 740
    assert (await client.get("/api/dashboard", headers=owner)).status_code == 200


async def test_void_and_fefo(client, owner):
    await fund(client, owner)
    p = await make_product(
        client,
        owner,
        name="Albendazol",
        base="tabletka",
        base_price=1200,
        pack="quti",
        factor=50,
        pack_price=55000,
        barcode="111",
    )
    # Ikki partiya: kech muddatli birinchi kiritiladi, ammo sotuv erta muddatlidan boshlanadi
    await receive(client, owner, p, 2, 40000, expiry="2031-01-01")
    await receive(client, owner, p, 2, 50000, expiry="2029-06-01")
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    tab = next(u for u in p["units"] if u["factor"] == 1)
    sale = (
        await client.post(
            "/api/pos/sales",
            json={"lines": [{"productId": p["id"], "unitId": tab["id"], "qty": 120}], "payments": {"cash": 144000}},
            headers=owner,
        )
    ).json()
    # 120 tabletka: 100 tasi 2029 partiyadan (1000/tab), 20 tasi 2031 partiyadan (800/tab)
    assert sale["costTotal"] == 100 * 1000 + 20 * 800
    batches = (await client.get(f"/api/batches?productId={p['id']}", headers=owner)).json()
    assert [(b["expiry"], b["qtyLeft"]) for b in batches] == [("2031-01-01", 80)]
    # Bekor qilish — hammasi joyiga qaytadi
    res = await client.post(f"/api/pos/sales/{sale['id']}/void", json={"reason": "xato"}, headers=owner)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "void"
    batches = (await client.get(f"/api/batches?productId={p['id']}", headers=owner)).json()
    assert [b["qtyLeft"] for b in batches] == [100, 100]
    # Muddati o'tgan tovar yetkazib beruvchidan kirim qilinmaydi
    res = await client.post(
        "/api/purchases",
        json={"lines": [{"productId": p["id"], "unitId": tab["id"], "qty": 1, "cost": 400, "expiry": "2020-01-01"}]},
        headers=owner,
    )
    res = await client.post(f"/api/purchases/{res.json()['id']}/post", json={}, headers=owner)
    assert res.status_code == 422 and "Muddati o'tgan" in res.json()["detail"]
    # Boshlang'ich qoldiqdagi muddati o'tgan partiya hisobda turadi, lekin sotilmaydi
    await receive(client, owner, p, 1, 40000, expiry="2020-01-01", kind="opening")
    prod = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()
    assert prod["stock"]["expired"] == 50 and prod["stock"]["sellable"] == 200
    res = await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": tab["id"], "qty": 201}], "payments": {"cash": 241200}},
        headers=owner,
    )
    assert res.status_code == 409
    await trial_ok(client, owner)


async def test_writeoff_count_supplier_return(client, owner):
    await fund(client, owner)
    sup = (await client.post("/api/suppliers", json={"name": "Agro"}, headers=owner)).json()
    p = await make_product(client, owner, name="Tetravit", barcode="222")
    await receive(client, owner, p, 10, 30000, supplier_id=sup["id"])  # 500 ml, 600/ml
    batch = (await client.get(f"/api/batches?productId={p['id']}", headers=owner)).json()[0]
    w = await client.post(
        "/api/writeoffs", json={"reason": "damaged", "lines": [{"batchId": batch["id"], "qty": 50}]}, headers=owner
    )
    assert w.status_code == 201, w.text
    assert w.json()["totalCost"] == 30000
    r = await client.post(
        "/api/writeoffs",
        json={"reason": "supplier_return", "supplierId": sup["id"], "lines": [{"batchId": batch["id"], "qty": 100}]},
        headers=owner,
    )
    assert r.status_code == 201, r.text
    sup = (await client.get(f"/api/suppliers/{sup['id']}", headers=owner)).json()
    assert sup["debt"] == 300_000 - 60_000
    # Inventarizatsiya: 350 bo'lishi kerak, 340 sanaldi
    c = (await client.post("/api/counts", json={}, headers=owner)).json()
    line = c["lines"][0]
    assert line["expected"] == 350
    await client.patch(f"/api/counts/{c['id']}", json={"lines": [{"id": line["id"], "counted": 340}]}, headers=owner)
    closed = (await client.post(f"/api/counts/{c['id']}/close", headers=owner)).json()
    assert closed["shortageCost"] == 6000
    prod = (await client.get(f"/api/products/{p['id']}", headers=owner)).json()
    assert prod["stock"]["sellable"] == 340
    # Yetkazib beruvchiga to'lov
    res = await client.post(
        "/api/cash/operations",
        json={"kind": "supplier_payment", "amount": 100_000, "supplierId": sup["id"], "method": "transfer"},
        headers=owner,
    )
    assert res.status_code == 201
    await trial_ok(client, owner)


async def test_payroll_and_vat_regime(client, owner, payroll_enabled):
    await fund(client, owner)
    await client.patch("/api/settings/tax", json={"regime": "vat"}, headers=owner)
    p = await make_product(
        client, owner, name="Vaksina", base="doza", base_price=11200, pack=None, barcode="333", vatRate=12
    )
    await receive(client, owner, p, 100, 5600, unit="doza", vat_rate=12)  # kirim QQS: 600 per doza
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    sale = (
        await client.post(
            "/api/pos/sales",
            json={
                "lines": [{"productId": p["id"], "unitId": p["units"][0]["id"], "qty": 10}],
                "payments": {"cash": 112000},
            },
            headers=owner,
        )
    ).json()
    assert sale["vatTotal"] == 12000
    emp = (
        await client.post(
            "/api/payroll/employees",
            json={"fullName": "Dilnoza", "position": "Farmatsevt", "salary": 3_000_000},
            headers=owner,
        )
    ).json()
    assert "id" in emp, emp
    run = (await client.post("/api/payroll/runs", json={"period": sale["createdAt"][:7]}, headers=owner)).json()
    assert run["lines"][0]["pit"] == 360_000 and run["lines"][0]["net"] == 2_640_000
    assert (await client.post(f"/api/payroll/runs/{run['id']}/post", headers=owner)).status_code == 200
    await client.post("/api/cash/operations", json={"kind": "deposit", "amount": 3_000_000}, headers=owner)
    await client.post(
        "/api/cash/operations", json={"kind": "salary", "amount": 2_640_000, "employeeId": emp["id"]}, headers=owner
    )
    tax = (await client.get("/api/taxes", headers=owner)).json()
    vat = next(i for i in tax["items"] if i["type"] == "vat")
    assert vat["outputVat"] == 12000 and vat["inputVat"] == 60000 and vat["amount"] == 0
    pit = next(i for i in tax["items"] if i["type"] == "pit")
    inps = next(i for i in tax["items"] if i["type"] == "inps")
    assert pit["amount"] + inps["amount"] == pit["withheldTotal"] == 360_000
    assert (pit["amount"], inps["amount"]) == (357_000, 3_000)
    for kind, amount in (("inps", 3000), ("property", 250)):
        result = await client.post(
            "/api/cash/operations", json={"kind": "tax", "amount": amount, "taxType": kind}, headers=owner
        )
        assert result.is_success, result.text
    paid = (await client.get("/api/taxes", headers=owner)).json()
    assert paid["paidTotal"] == tax["paidTotal"] + 3250
    assert next(i for i in paid["items"] if i["type"] == "inps")["paid"] == 3000
    assert paid["total"] == tax["total"]
    await client.post("/api/taxes/accrue", json={"period": tax["period"], "taxType": "vat"}, headers=owner)
    await trial_ok(client, owner)


async def test_import_and_service(client, owner):
    tpl = await client.get("/api/products-template.xlsx", headers=owner)
    assert tpl.status_code == 200
    # Shablonda namunaviy tovar yo'q: to'ldirilmagan holda yuklansa, bazaga hech narsa qo'shilmaydi
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    await client.post("/api/products/import", files={"file": ("t.xlsx", tpl.content, mime)}, headers=owner)
    assert (await client.get("/api/products", headers=owner)).json()["total"] == 0
    wb = load_workbook(io.BytesIO(tpl.content))
    wb.active.append(
        ["Ivermek 1% 50 ml", "IV-50", "4780000000017", "Parazitga qarshi", "Nita-Farm", "Ivermektin", "qoramol, qo'y"]
        + ["ml", 900, "flakon", 50, 42000, "03004001001000000", "1503", 0, 5, 500, 650, "31.12.2030", "A-123"]
    )
    buf = io.BytesIO()
    wb.save(buf)
    res = await client.post("/api/products/import", files={"file": ("t.xlsx", buf.getvalue(), mime)}, headers=owner)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["created"] == 1 and body["openingPurchase"]
    prods = (await client.get("/api/products?q=Ivermek", headers=owner)).json()
    assert prods["items"][0]["stock"]["sellable"] == 500
    assert len(prods["items"][0]["units"]) == 2
    # Bot xizmati
    assert (await client.get("/service/summary")).status_code == 401
    svc = {"X-Service-Token": "svc"}
    assert (await client.get("/service/summary", headers=svc)).status_code == 200
    assert (await client.get("/service/whois/111", headers=svc)).json()["role"] == "owner"
    assert (await client.get("/service/whois/222", headers=svc)).status_code == 404
    assert len((await client.get("/service/stock?q=iverm", headers=svc)).json()) == 1
    await trial_ok(client, owner)
