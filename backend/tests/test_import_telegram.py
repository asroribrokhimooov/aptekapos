"""Tovarlarni turli varaqlardan to‘liq qabul qilish va Telegram taklifi."""

import io

import jwt
import pytest
from openpyxl import Workbook, load_workbook

from app.routers import telegram_auth
from app.routers.catalog import IMPORT_COLUMNS, read_import


def file_bytes(wb):
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def upload(client, owner, data, preview=False, name="test.xlsx"):
    r = await client.post(
        "/api/products/import", params={"preview": preview}, headers=owner, files={"file": (name, data)}
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_sheets_fields_and_dry_run(client, owner):
    wb = Workbook()
    wb.active.append(["Izohlar"])
    s = wb.create_sheet()
    s.append(IMPORT_COLUMNS)
    s.append(["ABC", "01", 123, "Dori", "Zavod", "A", "ot;it", "dona", 500, "quti", 10, 4700,
              "01234567891234567", "101", 0.12, 2, 100, 420, "31.12.2030", "1001", "UZ", "tabletka",
              "A21", "Sovuq", -3, 5, 7, 10, "ha", "ha", "yo‘q", "Test", "ha", "quti",
              '[{"name":"blok","factor":100,"price":42000}]', '{"00123":"quti"}'])
    s["C2"].number_format = "00000"
    s["O2"].number_format = "0%"
    s = wb.create_sheet()
    s.append(["Product name", "Code", "Barcode", "Quantity", "Cost price", "Batch", "Retail price"])
    s.append(["ABC", "02", "456;789", 3, 20, "B", 30])
    s.append(["ABC", "02", "456", 6, 20, "C", 30])
    s.append(["Vitamin", "03", "", 1.7, 50, "", 75])
    data = file_bytes(wb)
    out = await upload(client, owner, data, True)
    assert (out["created"], out["updated"], out["stockRows"], out["errorsTotal"]) == (2, 1, 3, 1), out
    assert (await client.get("/api/products", headers=owner)).json()["total"] == 0
    out = await upload(client, owner, data)
    assert out["rows"] == 4 and "3-varaq" in out["errors"][0] and out["ignored"]
    items = (await client.get("/api/products", headers=owner)).json()["items"]
    assert len(items) == 2
    p = next(x for x in items if x["code"] == "01")
    assert p["stock"]["sellable"] == 100 and p["vatRate"] == 12
    assert p["country"] == "UZ" and p["storageMin"] == -3 and p["withdrawalMeat"] == 7
    assert p["prescription"] and p["marked"] and not p["nonReturnable"]
    assert len(p["units"]) == 3 and next(u for u in p["units"] if u["isDefault"])["name"] == "quti"
    assert next(x for x in items if x["code"] == "02")["stock"]["sellable"] == 9
    xl = (await client.get("/api/products-export.xlsx", headers=owner)).content
    wb = load_workbook(io.BytesIO(xl))
    assert set(wb.active.cell(i, 3).value for i in (5, 6)) == {"00123", "456; 789"}
    again = await upload(client, owner, xl)
    assert not again["errors"] and again["stockSkipped"] == 2 and not again["created"], again
    assert (await client.get("/api/accounting/integrity", headers=owner)).json()["ok"]


async def test_row_errors_are_actionable(client, owner):
    header = "Nomi;Kod;Shtrix-kod;Qoldiq;Kirim narxi;Narx"
    data = [header, "A;A;111;1;5;10", "B;B;222;2;5;11", "B;B;111;1;5;12", "A;A;111;1;5;10"]
    data.extend(["C;C;333;-2;1;5"] * 55)
    result = await upload(client, owner, chr(10).join(data).encode(), name="check.csv")
    assert result["created"] == 2 and result["stockRows"] == 2
    assert result["errorsTotal"] == len(result["errors"]) == 57


def test_excel_uncalculated_formula():
    from app.xlsx import BadFile

    wb = Workbook()
    wb.active.append(["Nomi", "Narx"])
    wb.active.append(["ABC", "=100+50"])
    with pytest.raises(BadFile, match="B2"):
        read_import(file_bytes(wb), "x.xlsx")


async def test_invite_then_change_password(client, owner, monkeypatch):
    invite = {"username": "vetlab", "telegramId": 444, "fullName": "Vet"}
    assert (await client.post("/api/staff", headers=owner, json=invite)).status_code == 409
    await client.patch("/api/settings/telegram", headers=owner, json={"clientId": "123456", "clientSecret": "fake"})
    assert (await client.post("/api/staff", headers=owner, json=invite)).status_code == 201

    async def exchange(*args):
        return {"id": 444}

    monkeypatch.setattr(telegram_auth, "_exchange", exchange)

    async def sign_in():
        state = (await client.post("/api/auth/telegram/start", json={})).json()["state"]
        r = await client.post("/api/auth/telegram/finish", json={"code": "test", "state": state, "remember": False})
        assert r.status_code == 200
        return r.json()

    first = await sign_in()
    assert first["setupRequired"]
    h = {"Authorization": "Bearer " + first["accessToken"]}
    body = {"username": "vetlab", "password": "First-Vet-2026"}
    full = (await client.post("/api/auth/setup", json=body, headers=h)).json()
    assert not jwt.decode(full["accessToken"], options={"verify_signature": False})["rem"]
    h = {"Authorization": "Bearer " + full["accessToken"]}
    change = {"currentPassword": body["password"], "newPassword": "Next-Vet-2026"}
    assert (await client.post("/api/auth/me/password", json=change, headers=h)).status_code == 200
    assert (await client.post("/api/auth/login", json=body)).status_code == 401
    body["password"] = change["newPassword"]
    assert (await client.post("/api/auth/login", json=body)).status_code == 200
    assert not (await sign_in())["setupRequired"]


async def test_import_price_formats_and_csv_lines(client, owner):
    data = ("sep=;\nNomi;Narx;Qoldiq;Kirim narxi\n\nA;12,000;1;7000\n"
            "B;12 000;3;7.000,00\nC;1,234,000;1;1,000.00\nD;2.50,00;1;5\n")
    result = await upload(client, owner, data.encode(), name="prices.csv")
    assert result["created"] == 2 and result["stockRows"] == 2
    assert len(result["errors"]) == 2 and "4-qator" in result["errors"][0]
    products = (await client.get("/api/products", headers=owner)).json()["items"]
    assert {p["name"]: p["units"][0]["price"] for p in products} == {"B": 12000, "C": 1234000}
