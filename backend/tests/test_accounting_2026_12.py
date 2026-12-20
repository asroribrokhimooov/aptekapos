"""2026-12 audit: 5710 yo'ldagi pul, 641x soliq subhisoblari, dividend, xarajat QQSi, soddalashtirilgan QQS,
asosiy vositani 9210/9310 orqali chiqarish."""

from datetime import date

from conftest import fund, make_product, receive
from test_bookkeeping import balance
from test_integrity import integrity_ok


async def _sell(client, h, p, payments: dict, qty: int = 1):
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    body = {"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": qty}], "payments": payments}
    r = await client.post("/api/pos/sales", json=body, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


async def test_card_sale_goes_through_transit(client, owner):
    await fund(client, owner)
    await client.patch("/api/settings/acquiring", json={"cardFee": 1.0, "autoSettle": False}, headers=owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 5, 30000)
    assert (await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)).status_code == 201
    await _sell(client, owner, p, {"card": 42000})
    bal = (await client.get("/api/cash/balances", headers=owner)).json()
    assert bal["transit"] == 42000 and bal["transitCard"] == 42000
    assert await balance(client, owner, "5710") == 42000
    await integrity_ok(client, owner)
    # Bank ko'chirmasi: 41 600 tushdi — 400 komissiya (9410)
    r = await client.post("/api/cash/settle", json={"method": "card", "received": 41600}, headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["fee"] == 400
    assert await balance(client, owner, "5710") == 0
    assert await balance(client, owner, "9410") == 400
    await integrity_ok(client, owner)
    # Avtomatik: smena yopilganda yo'ldagi pul komissiya foizi bilan bankka o'tadi
    await client.patch("/api/settings/acquiring", json={"autoSettle": True}, headers=owner)
    await _sell(client, owner, p, {"card": 42000})
    r = await client.post("/api/shifts/close", json={"countedCash": 0, "fiscalAck": True}, headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "5710") == 0
    assert await balance(client, owner, "9410") == 400 + 420
    await integrity_ok(client, owner)


async def test_card_refund_from_transit(client, owner):
    await fund(client, owner)
    await client.patch("/api/settings/acquiring", json={"autoSettle": False}, headers=owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 5, 30000)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    sale = await _sell(client, owner, p, {"card": 42000})
    r = await client.post(f"/api/pos/sales/{sale['id']}/void", json={"reason": "xato"}, headers=owner)
    assert r.status_code in (200, 201), r.text
    assert await balance(client, owner, "5710") == 0
    await integrity_ok(client, owner)


async def test_tax_subaccounts_and_payment(client, owner):
    await fund(client, owner)
    await client.patch("/api/settings/tax", json={"regime": "vat", "vatRate": 12}, headers=owner)
    p = await make_product(client, owner, vatRate=12)
    await receive(client, owner, p, 5, 30000, vat_rate=12)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    await _sell(client, owner, p, {"cash": 42000})
    vat = 42000 * 12 // 112
    assert await balance(client, owner, "6412") == -vat  # kredit qoldiq
    assert await balance(client, owner, "6410") == 0
    summary = (await client.get("/api/taxes", headers=owner)).json()
    assert summary["budgetDebt"] == vat
    assert any(d["account"] == "6412" and d["amount"] == vat for d in summary["debts"])
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "tax", "amount": vat, "method": "bank", "taxType": "vat"},
        headers=owner,
    )
    assert r.status_code == 201, r.text
    assert await balance(client, owner, "6412") == 0
    await integrity_ok(client, owner)


async def test_expense_input_vat(client, owner):
    await fund(client, owner)
    cats = (await client.get("/api/cash/categories", headers=owner)).json()
    cat = cats[0]["id"] if isinstance(cats, list) else cats["items"][0]["id"]
    body = {"kind": "expense", "amount": 1_120_000, "vat": 120_000, "method": "bank", "categoryId": cat}
    r = await client.post("/api/cash/operations", json=body, headers=owner)
    assert r.status_code == 422  # aylanma rejimida kirim QQS yo'q
    await client.patch("/api/settings/tax", json={"regime": "vat"}, headers=owner)
    r = await client.post("/api/cash/operations", json=body, headers=owner)
    assert r.status_code == 201, r.text
    assert await balance(client, owner, "4410") == 120_000
    await integrity_ok(client, owner)


async def test_llc_dividend_and_sole_drawings(client, owner):
    await fund(client, owner)
    r = await client.post(
        "/api/cash/operations", json={"kind": "withdrawal", "amount": 950_000, "method": "bank"}, headers=owner
    )
    assert r.status_code == 201, r.text
    # MChJ: qo'lga 950 000 — yalpi 1 000 000, dividend solig'i 5% = 50 000
    assert await balance(client, owner, "6416") == -50_000
    assert await balance(client, owner, "6610") == 0
    assert await balance(client, owner, "8710") == 1_000_000
    summary = (await client.get("/api/taxes", headers=owner)).json()
    div = next(i for i in summary["items"] if i["type"] == "dividend")
    assert div["amount"] == 50_000 and div["base"] == 1_000_000
    # YaTT: shaxsiy ehtiyojga — soliqsiz
    await client.patch("/api/settings/tax", json={"entity": "sole", "soleSocialMonthly": 375_000}, headers=owner)
    r = await client.post(
        "/api/cash/operations", json={"kind": "withdrawal", "amount": 100_000, "method": "cash"}, headers=owner
    )
    assert r.status_code == 201, r.text
    assert await balance(client, owner, "6416") == -50_000
    summary = (await client.get("/api/taxes", headers=owner)).json()
    social = next(i for i in summary["items"] if i["type"] == "sole_social")
    assert social["amount"] == 375_000
    r = await client.post(
        "/api/taxes/accrue", json={"period": f"{date.today():%Y-%m}", "taxType": "sole_social"}, headers=owner
    )
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "6520") == -375_000
    await integrity_ok(client, owner)


async def test_simplified_vat(client, owner):
    await fund(client, owner)
    await client.patch("/api/settings/tax", json={"regime": "vat_simple", "simpleVatRate": 6}, headers=owner)
    p = await make_product(client, owner, vatRate=12)
    await receive(client, owner, p, 5, 33600, vat_rate=12)
    assert await balance(client, owner, "4410") == 0  # kirim QQS tannarxda
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    sale = await _sell(client, owner, p, {"cash": 42000})
    expected = (2 * 42000 * 600 + 10_000 + 600) // (2 * 10_600)
    assert sale["vatTotal"] == expected
    summary = (await client.get("/api/taxes", headers=owner)).json()
    vat = next(i for i in summary["items"] if i["type"] == "vat")
    assert vat["amount"] == expected and vat["inputVat"] == 0
    assert any(i["type"] == "profit" for i in summary["items"])
    await integrity_ok(client, owner)


async def test_asset_disposal_via_9210(client, owner):
    await fund(client, owner)
    r = await client.post(
        "/api/accounting/assets",
        json={"name": "Kompyuter", "account": "0150", "cost": 3_000_000, "lifeMonths": 36},
        headers=owner,
    )
    assert r.status_code == 201, r.text
    asset = (await client.get("/api/accounting/assets", headers=owner)).json()["items"][0]
    r = await client.post(f"/api/accounting/assets/{asset['id']}/dispose", json={"price": 3_500_000}, headers=owner)
    assert r.status_code == 200, r.text
    assert await balance(client, owner, "9210") == 0
    assert await balance(client, owner, "9310") == -500_000  # foyda (kredit)
    assert await balance(client, owner, "0150") == 0
    await integrity_ok(client, owner)


async def test_split_tax_migration(client, owner):
    """Eski bazada 6410 ga yozilgan sotuv QQSi ishga tushishda 6412 ga ko'chadi."""
    from sqlalchemy import update

    from app.db import SessionLocal
    from app.models import JournalLine
    from app.seed import _split_tax_accounts

    await fund(client, owner)
    await client.patch("/api/settings/tax", json={"regime": "vat"}, headers=owner)
    p = await make_product(client, owner, vatRate=12)
    await receive(client, owner, p, 5, 30000, vat_rate=12)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    await _sell(client, owner, p, {"cash": 42000})
    async with SessionLocal() as s:
        await s.execute(update(JournalLine).where(JournalLine.account == "6412").values(account="6410"))
        await s.commit()
    assert await balance(client, owner, "6410") != 0
    async with SessionLocal() as s:
        await _split_tax_accounts(s)
        await s.commit()
    assert await balance(client, owner, "6410") == 0
    assert await balance(client, owner, "6412") == -(42000 * 12 // 112)


async def test_receivables_aging(client, owner):
    from datetime import timedelta

    from sqlalchemy import update

    from app.db import SessionLocal
    from app.models import Sale

    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 5, 30000)
    c = (await client.post("/api/customers", json={"name": "Fermer", "creditLimit": 0}, headers=owner)).json()
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    ids = []
    for _ in range(2):
        body = {
            "lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}],
            "payments": {"credit": 42000},
            "customerId": c["id"],
        }
        r = await client.post("/api/pos/sales", json=body, headers=owner)
        assert r.status_code in (200, 201), r.text
        ids.append(r.json()["id"])
    async with SessionLocal() as s:
        old = date.today() - timedelta(days=120)
        await s.execute(update(Sale).where(Sale.id == ids[0]).values(created_at=old))
        await s.commit()
    # 30 000 to'landi — eng eski chekka yoziladi (FIFO): 120 kunlikdan 12 000 qoladi
    r = await client.post(
        "/api/cash/operations",
        json={"kind": "customer_payment", "amount": 30000, "method": "cash", "customerId": c["id"]},
        headers=owner,
    )
    assert r.status_code == 201, r.text
    ag = (await client.get("/api/accounting/aging", headers=owner)).json()
    row = next(i for i in ag["items"] if i["id"] == c["id"])
    assert row["debt"] == 54000
    assert row["buckets"] == [42000, 0, 0, 12000]
    doubtful = (await client.get("/api/accounting/doubtful", headers=owner)).json()
    assert doubtful["total"] == 12000
    assert (await client.get("/api/accounting/aging", params={"format": "xlsx"}, headers=owner)).status_code == 200


async def test_payroll_timesheet_vacation_sick_inps(client, owner, payroll_enabled):
    await fund(client, owner)
    r = await client.post(
        "/api/payroll/employees",
        json={"fullName": "Sotuvchi", "salary": 4_400_000, "pinfl": "12345678901234"},
        headers=owner,
    )
    assert r.status_code == 201, r.text
    period = f"{date.today():%Y-%m}"
    run = (await client.post("/api/payroll/runs", json={"period": period}, headers=owner)).json()
    line = run["lines"][0]
    assert line["daysNorm"] > 0 and line["daysWorked"] == line["daysNorm"] and line["base"] == 4_400_000
    norm = line["daysNorm"]
    r = await client.patch(
        f"/api/payroll/runs/{run['id']}",
        json={"lines": [{"id": line["id"], "daysWorked": norm - 2, "vacation": 300_000, "sick": 200_000}]},
        headers=owner,
    )
    assert r.status_code == 200, r.text
    x = r.json()["lines"][0]
    base = (2 * 4_400_000 * (norm - 2) + norm) // (2 * norm)
    assert x["base"] == base
    gross = base + 300_000 + 200_000
    assert x["gross"] == gross
    assert x["pit"] == round(gross * 0.12)
    assert x["inps"] == round(gross * 0.001)
    assert x["social"] == round((gross - 200_000) * 0.12)  # kasallik nafaqasiga ijtimoiy soliq yo'q
    assert (await client.post(f"/api/payroll/runs/{run['id']}/post", headers=owner)).status_code == 200
    assert await balance(client, owner, "6521") == -x["inps"]
    assert await balance(client, owner, "6414") == -(x["pit"] - x["inps"])
    assert (await client.get(f"/api/payroll/runs/{run['id']}.xlsx", headers=owner)).status_code == 200
    await integrity_ok(client, owner)


async def test_official_forms(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 5, 30000)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    flakon = next(u for u in p["units"] if u["name"] == "flakon")
    r = await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": flakon["id"], "qty": 1}], "payments": {"cash": 42000}},
        headers=owner,
    )
    assert r.status_code in (200, 201), r.text
    y = date.today().year
    f1 = (await client.get("/api/accounting/forms/1", params={"year": y}, headers=owner)).json()
    v = {x["code"]: x["values"] for x in f1["rows"] if x["values"]}
    assert f1["ok"] and v["400"][1] == v["780"][1] > 0
    assert v["330"][1] + v["340"][1] + v["360"][1] == v["320"][1]
    f2 = (await client.get("/api/accounting/forms/2", params={"year": y}, headers=owner)).json()
    v2 = {x["code"]: x["values"][1] for x in f2["rows"]}
    assert v2["010"] == 42000 and v2["030"] == v2["010"] - v2["020"]
    assert v2["270"] == v2["240"] - v2["250"] - v2["260"]
    f4 = (await client.get("/api/accounting/forms/4", params={"year": y}, headers=owner)).json()
    assert f4["ok"]
    customers = next(x for x in f4["rows"] if x["name"].startswith("Xaridorlardan"))
    assert customers["values"][0] == 42000
    f5 = (await client.get("/api/accounting/forms/5", params={"year": y}, headers=owner)).json()
    assert f5["ok"] and f5["rows"][-1]["values"][2] == v["480"][1]
    for n in (1, 2, 4, 5):
        x = await client.get(f"/api/accounting/forms/{n}", params={"year": y, "format": "xlsx"}, headers=owner)
        assert x.status_code == 200
    assert (await client.get("/api/accounting/forms/3", headers=owner)).status_code == 404


async def test_tax_report_exports(client, owner, payroll_enabled):
    await fund(client, owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 5, 30000)
    period = f"{date.today():%Y-%m}"
    for key in ("aylanma", "qqs", "jshds"):
        r = await client.get(
            f"/api/accounting/statutory/{key}", params={"period": period, "format": "xlsx"}, headers=owner
        )
        assert r.status_code == 200, (key, r.text)


async def test_writeoff_restores_input_vat(client, owner):
    await fund(client, owner)
    await client.patch("/api/settings/tax", json={"regime": "vat"}, headers=owner)
    p = await make_product(client, owner)
    await receive(client, owner, p, 10, 33600, vat_rate=12)  # 10 flakon, QQS 12% ichida: 36 000
    assert await balance(client, owner, "4410") == 36_000
    batch = (await client.get(f"/api/batches?productId={p['id']}", headers=owner)).json()[0]
    whole = batch["qtyLeft"]
    w = await client.post(
        "/api/writeoffs",
        json={"reason": "expired", "lines": [{"batchId": batch["id"], "qty": whole // 2}]},
        headers=owner,
    )
    assert w.status_code == 201, w.text
    # Yarmi chiqarildi — kirim QQSning yarmi (18 000) tiklanadi: Dt 9430 — Kt 6412
    assert await balance(client, owner, "6412") == -18_000
    assert await balance(client, owner, "9430") == w.json()["totalCost"] + 18_000
    await integrity_ok(client, owner)


async def test_marking_codes_checked_and_exported(client, owner):
    await fund(client, owner)
    await client.patch("/api/settings/pos", json={"markingRequired": True}, headers=owner)
    p = await make_product(client, owner, barcode="04780000000123", marked=True)
    plain = await make_product(client, owner, name="Oddiy", barcode="4780000000999")
    await receive(client, owner, p, 5, 30000)
    await receive(client, owner, plain, 5, 30000)
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=owner)
    flakon = next(u for u in p["units"] if u["name"] == "flakon")

    def body(product, unit, codes):
        return {
            "lines": [{"productId": product["id"], "unitId": unit, "qty": 1, "markingCodes": codes}],
            "payments": {"cash": 42000},
        }

    r = await client.post("/api/pos/sales", json=body(p, flakon["id"], []), headers=owner)
    assert r.status_code == 422  # kodsiz sotib bo'lmaydi
    wrong = "0104780000000999215abc" + chr(29) + "91EE11"
    r = await client.post("/api/pos/sales", json=body(p, flakon["id"], [wrong]), headers=owner)
    assert r.status_code == 422 and "boshqa tovarga" in r.text
    good = "0104780000000123215abc" + chr(29) + "91EE11"
    r = await client.post("/api/pos/sales", json=body(p, flakon["id"], [good]), headers=owner)
    assert r.status_code == 201, r.text
    assert r.json()["lines"][0]["markingCodes"] == ["0104780000000123215abc91EE11"]
    r = await client.post("/api/pos/sales", json=body(p, flakon["id"], [good]), headers=owner)
    assert r.status_code == 409  # bir kod ikki marta sotilmaydi
    other_unit = next(u for u in plain["units"] if u["name"] == "flakon")
    r = await client.post("/api/pos/sales", json=body(plain, other_unit["id"], [good]), headers=owner)
    assert r.status_code == 422
    rep = (await client.get("/api/reports/marking", headers=owner)).json()
    assert rep["total"] == 1 and rep["items"][0]["gtin"] == "04780000000123"
    assert (await client.get("/api/reports/marking", params={"format": "xlsx"}, headers=owner)).status_code == 200


async def test_balance_snapshots(client, owner):
    from datetime import datetime, timedelta

    from sqlalchemy import select

    from app import ledger
    from app.db import SessionLocal
    from app.models import BalanceSnapshot, JournalEntry, JournalLine
    from app.routers.accounting import turnovers

    await fund(client, owner)
    first = date.today().replace(day=1)
    last = first - timedelta(days=1)
    period = f"{last:%Y-%m}"
    when = datetime.combine(last.replace(day=10), datetime.min.time())
    async with SessionLocal() as s:
        await ledger.post(s, "cash", None, "O'tgan oy xarajati", [("9420", 70_000, 0), ("8710", 0, 70_000)], date=when)
        await s.commit()

    async def raw(s, end):
        rows = await s.execute(
            select(JournalLine.account, JournalLine.debit, JournalLine.credit)
            .join(JournalEntry)
            .where(JournalEntry.date < end)
        )
        out: dict = {}
        for a, d, c in rows.all():
            od, oc = out.get(a, (0, 0))
            out[a] = (od + d, oc + c)
        return out

    r = await client.post("/api/accounting/close", json={"period": period}, headers=owner)
    assert r.status_code == 200, r.text
    end = datetime.now() + timedelta(days=1)
    async with SessionLocal() as s:
        snap = await s.get(BalanceSnapshot, period)
        assert snap is not None and snap.data["9420"] == [70_000, 0]
        assert await turnovers(s, None, end) == await raw(s, end)
        # Yopilgan oyga (oy yopish jarayonidagidek) yozuv qo'shilsa — snapshot eskiradi, natija baribir to'g'ri
        token = ledger.closing.set(True)
        try:
            await ledger.post(s, "cash", None, "Tuzatish", [("9420", 5_000, 0), ("8710", 0, 5_000)], date=when)
        finally:
            ledger.closing.reset(token)
        await s.commit()
        assert await s.get(BalanceSnapshot, period) is None
        assert (await turnovers(s, None, end))["9420"] == (75_000, 0)
    assert (await client.post("/api/accounting/close", json={"period": period}, headers=owner)).status_code == 200
    r = await client.post("/api/accounting/reopen", json={"period": period}, headers=owner)
    assert r.status_code == 200, r.text
    async with SessionLocal() as s:
        assert await s.get(BalanceSnapshot, period) is None
    await integrity_ok(client, owner)
