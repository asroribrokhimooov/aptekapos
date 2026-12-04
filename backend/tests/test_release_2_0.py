"""2.0.0: istalgan fayldan import, tovar rasmi, PDF chiqarish, yopilgan smenada sanalganni tuzatish, pul amali tafsiloti."""

import base64
import io
import json

import openpyxl
from conftest import fund, make_product, make_user, receive

from app import tabular
from app.routers.catalog import read_import

# 1×1 PNG
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
PNG_URL = "data:image/png;base64," + base64.b64encode(PNG).decode()


def _xlsx(rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- import


def test_tabular_formats():
    csv_rows = tabular.read(b"Nomi;Narx\nAmoksitsillin;12000\n", "a.csv")[0]
    assert csv_rows[1] == ["Amoksitsillin", "12000"]
    html = b"<table><tr><th>Name</th><th>Price</th></tr><tr><td>Ivermek</td><td>42000</td></tr></table>"
    assert tabular.read(html, "list.html")[0][1] == ["Ivermek", "42000"]
    js = json.dumps([{"name": "Biovit", "price": 5000}]).encode()
    sheet = tabular.read(js, "x.json")[0]
    assert sheet[0] == ["name", "price"] and sheet[1][0] == "Biovit"
    assert tabular.read(_xlsx([["a", 1], ["b", 2]]), "x.xlsx")[0][1][0] == "b"


def test_read_import_russian_headers_and_total_row():
    data = _xlsx(
        [
            ["Прайс-лист"],
            [],
            ["№", "Наименование", "Производитель", "Цена", "Количество", "Срок годности"],
            [1, "Ивермек 1%", "Nita-Farm", 42000, 5, "2027-01-01"],
            [2, "Биовит-80", "Ветзвероцентр", 18000, 10, None],
            [None, "Итого", None, None, 15, None],
        ]
    )
    rows, mapping, ignored = read_import(data, "price.xlsx")
    assert [r["nomi"] for r in rows] == ["Ивермек 1%", "Биовит-80"]
    assert rows[0]["narx (asosiy birlik)"] == 42000 and rows[0]["qoldiq"] == 5
    assert rows[0]["ishlab chiqaruvchi"] == "Nita-Farm"
    assert mapping["Nomi"] == "Наименование" and "№" in ignored


def test_read_import_headerless_list():
    rows, mapping, _ = read_import(b"Amoksitsillin 15%,12000\nTetratsiklin,8000\nNitoks 200,25000\n", "l.csv")
    assert len(rows) == 3 and rows[0]["nomi"] == "Amoksitsillin 15%"
    assert rows[2]["narx (asosiy birlik)"] == "25000"
    assert set(mapping) == {"Nomi", "Narx (asosiy birlik)"}


async def test_import_any_file_endpoint(client, owner):
    data = _xlsx([["Product name", "Retail price", "Barcode"], ["Kanamitsin", 9000, "4780000000901"]])
    res = await client.post(
        "/api/products/import",
        files={"file": ("any.xlsx", data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=owner,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["columns"]["Nomi"] == "Product name"
    found = (await client.get("/api/products", params={"q": "Kanamitsin"}, headers=owner)).json()
    assert found["items"][0]["name"] == "Kanamitsin"
    bad = await client.post("/api/products/import", files={"file": ("e.csv", b"1;2\n3;4\n", "text/csv")}, headers=owner)
    assert bad.status_code == 422


# ---------------------------------------------------------------- rasm


async def test_product_image(client, owner):
    p = await make_product(client, owner, name="Rasmli", pack=None, barcode="555")
    res = await client.put(f"/api/products/{p['id']}/image", json={"thumb": PNG_URL, "full": PNG_URL}, headers=owner)
    assert res.status_code == 200, res.text
    assert res.json()["image"] == PNG_URL
    items = (await client.get("/api/products", params={"q": "Rasmli"}, headers=owner)).json()["items"]
    assert items[0]["thumb"] == PNG_URL
    # SVG va soxta tur qabul qilinmaydi
    svg = "data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode()
    assert (
        await client.put(f"/api/products/{p['id']}/image", json={"thumb": svg, "full": svg}, headers=owner)
    ).status_code == 422
    fake = "data:image/png;base64," + base64.b64encode(b"<html>").decode()
    assert (
        await client.put(f"/api/products/{p['id']}/image", json={"thumb": fake, "full": fake}, headers=owner)
    ).status_code == 422
    res = await client.delete(f"/api/products/{p['id']}/image", headers=owner)
    assert res.status_code == 200 and res.json()["image"] is None


# ---------------------------------------------------------------- PDF


async def test_print_pdf(client, owner):
    doc = {
        "title": "Yetkazib beruvchilar",
        "filename": "yetkazib beruvchilar",
        "stats": [{"label": "Jami qarz", "value": "1 250 000", "kind": "money"}],
        "tables": [
            {
                "title": "Roʻyxat",
                "columns": [{"name": "Nomi"}, {"name": "Qarz", "kind": "money"}],
                "rows": [["Nita-Farm", 1_000_000], ["Vet Servis", "250 000"]],
                "totals": ["Jami", 1_250_000],
            }
        ],
    }
    res = await client.post("/api/print/pdf", json=doc, headers=owner)
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/pdf" and res.content.startswith(b"%PDF")
    assert (await client.post("/api/print/pdf", json=doc)).status_code == 401


# ---------------------------------------------------------------- smena


async def test_shift_recount(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner, name="Sanoq", base="dona", base_price=1000, pack=None, barcode="777")
    await receive(client, owner, p, 10, 600)
    cashier = await make_user(client, owner, "kassir2", "cashier")
    await client.post("/api/shifts/open", json={"openingCash": 0}, headers=cashier)
    sale = await client.post(
        "/api/pos/sales",
        json={"lines": [{"productId": p["id"], "unitId": p["units"][0]["id"], "qty": 2}], "payments": {"cash": 2000}},
        headers=cashier,
    )
    assert sale.status_code == 201, sale.text
    closed = (
        await client.post("/api/shifts/close", json={"countedCash": 0, "fiscalAck": True}, headers=cashier)
    ).json()
    assert closed["difference"] == -2000
    sid = closed["id"]
    assert (
        await client.post(f"/api/shifts/{sid}/recount", json={"countedCash": 2000}, headers=cashier)
    ).status_code == 403
    res = await client.post(
        f"/api/shifts/{sid}/recount", json={"countedCash": 2000, "note": "sanoq tuzatildi"}, headers=owner
    )
    assert res.status_code == 200, res.text
    assert res.json()["countedCash"] == 2000 and res.json()["difference"] == 0


# ---------------------------------------------------------------- pul amali


async def test_cash_operation_detail(client, owner):
    await fund(client, owner)
    ops = (await client.get("/api/cash/operations", headers=owner)).json()["items"]
    oid = ops[0]["id"]
    d = (await client.get(f"/api/cash/operations/{oid}", headers=owner)).json()
    assert d["id"] == oid and d["accountLabel"] and d["balanceAfter"] is not None
    assert (await client.get("/api/cash/operations/999999", headers=owner)).status_code == 404
