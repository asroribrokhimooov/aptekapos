"""Ta’sischi rejimida hisobotlar, ichki o‘tkazmalar va sotuv raqamlari."""

from datetime import timedelta

from conftest import fund, make_product, receive
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal, today
from app.models import Batch, CashMovement


async def data(client, headers, path, **params):
    r = await client.get(path, headers=headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def kpis(section):
    return {k["key"]: k["value"] for k in section["kpis"]}


async def test_founder_only_no_new_payroll_or_salary_documents(client, owner):
    assert not get_settings().payroll_enabled
    await fund(client, owner)
    p = today().strftime("%Y-%m")
    assert (await client.get("/api/payroll/employees", headers=owner)).status_code == 404
    assert (await client.post("/api/payroll/runs", headers=owner, json={"period": p})).status_code == 404
    for kind in ("salary", "advance", "employee_loan", "employee_repay"):
        r = await client.post("/api/cash/operations", headers=owner, json={"kind": kind, "amount": 10})
        assert r.status_code == 422 and "moduli" in r.text
    for tax in ("pit", "social", "inps"):
        r = await client.post("/api/cash/operations", headers=owner, json={"kind": "tax", "taxType": tax, "amount": 1})
        assert r.status_code == 422 and "moduli" in r.text
    cat = await data(client, owner, "/api/accounting/statutory", year=today().year)
    assert all("jshds" not in r["key"] for r in cat["items"])
    assert (await client.get(f"/api/accounting/statutory/jshds?period={p}", headers=owner)).status_code == 422
    summary = await data(client, owner, "/api/taxes", period=p)
    assert not ({"pit", "inps", "social"} & {item["type"] for item in summary["items"]})
    assert "salary" not in kpis(await data(client, owner, "/api/reports/section/money"))
    q = {"section": "xarajat", "from": today().isoformat(), "to": today().isoformat()}
    report = await data(client, {"X-Service-Token": "svc"}, "/service/report", **q)
    assert "ish haqi" not in report["text"].lower()
    assert (await data(client, owner, "/api/accounting/integrity"))["ok"]


async def test_cashflows_no_internal_revenue_and_fee_once(client, owner):
    async with SessionLocal() as s:
        def move(kind, account, amount, group):
            method = "card" if account == "transit" else account
            s.add(CashMovement(kind=kind, account=account, amount=amount, method=method, group_id=group))

        move("deposit", "cash", 100, "opening")
        move("sale", "transit", 2200, "card")
        move("encashment", "cash", -100, "to_bank")
        move("encashment", "bank", 100, "to_bank")
        move("bank_cash", "cash", 50, "to_cash")
        move("bank_cash", "bank", -50, "to_cash")
        move("settle", "transit", -1000, "old")
        move("settle", "bank", 975, "old")
        move("settle", "transit", -975, "new")
        move("settle", "bank", 975, "new")
        move("expense", "transit", -25, "new")
        await s.commit()
    m = await data(client, owner, "/api/reports/section/money")
    k = kpis(m)
    assert (k["in"], k["out"], k["flow"], k["expense"]) == (2300, 50, 2250, 50)
    assert (k["cash"], k["bank"], k["transit"], k["closing"]) == (50, 2000, 200, 2250)
    assert m["tables"][0]["totals"][2:] == [2300, 50]
    assert m["series"][-1]["points"][-1]["value"] == 2250
    assert (await data(client, owner, "/api/reports/cashbook", account="transit"))["closing"] == 200
    assert (await data(client, owner, "/api/reports/expenses"))["total"] == 50
    assert (await data(client, owner, "/api/dashboard"))["today"]["expenses"] == 50
    q = {"section": "xarajat", "from": today().isoformat(), "to": today().isoformat()}
    doc = await data(client, {"X-Service-Token": "svc"}, "/service/report", **q)
    assert "50" in doc["text"]


async def test_discrete_rounding_split_and_expired_stock(client, owner):
    await fund(client, owner)
    product = await make_product(client, owner, base="dona", pack=None, base_price=1001)
    await receive(client, owner, product, 102, 400)
    await receive(client, owner, product, 10, 400)
    async with SessionLocal() as s:
        batch = await s.scalar(select(Batch).where(Batch.qty_left == 10))
        batch.expiry = today() - timedelta(days=1)
        await s.commit()
    await client.post("/api/shifts/open", headers=owner, json={"openingCash": 0})
    for discount in (0, 1):
        line = {"productId": product["id"], "unitId": product["units"][0]["id"], "qty": 1, "discount": discount}
        sale = {"lines": [line], "payments": {"cash": 1001 - discount}}
        r = await client.post("/api/pos/sales", json=sale, headers=owner)
        assert r.status_code == 201, r.text
    dashboard = await data(client, owner, "/api/dashboard")
    assert dashboard["today"]["avgCheck"] == 1001
    for key in ("sales", "receipts"):
        assert kpis(await data(client, owner, f"/api/reports/section/{key}"))["avg"] == 1001
    stock = kpis(await data(client, owner, "/api/reports/section/stock"))
    assert stock["low"] == 0 and stock["expired"] == 4000 and stock["value"] == 44000
    assert (await data(client, owner, "/api/accounting/integrity"))["ok"]
