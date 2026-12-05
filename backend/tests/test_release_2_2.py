"""2.2.0: inventarizatsiyaga tovar qo'shish, tovarlar setkasi uchun to'liq rasm, bot tovar qidiruvi."""

from conftest import fund, make_product, receive
from test_release_2_0 import PNG_URL

SVC = {"X-Service-Token": "svc"}


async def test_count_add_missing_product_and_close(client, owner):
    await fund(client, owner)
    a = await make_product(client, owner, name="Ivermek 50 ml")
    b = await make_product(client, owner, name="Biovit 80", barcode="4780000000024")
    await receive(client, owner, a, 2, 50_000)  # 100 ml
    await receive(client, owner, b, 1, 25_000)  # 50 ml
    # b ning hammasi sotilgandek: qoldiq 0 ga tushiriladi (hisobdan chiqarish)
    batch = (await client.get("/api/batches", params={"productId": b["id"]}, headers=owner)).json()[0]
    w = await client.post(
        "/api/writeoffs", json={"reason": "damaged", "lines": [{"batchId": batch["id"], "qty": 50}]}, headers=owner
    )
    assert w.status_code == 201, w.text

    c = (await client.post("/api/counts", json={}, headers=owner)).json()
    assert [line["product"] for line in c["lines"]] == ["Ivermek 50 ml"]  # qoldig'i 0 lar ro'yxatda yo'q
    assert c["lines"][0]["unitCost"] == 1000 and "4780000000017" in c["lines"][0]["barcodes"]

    # Javonda topildi — qo'shiladi (so'nggi partiya, tizimda 0)
    r = await client.post(f"/api/counts/{c['id']}/lines", json={"productId": b["id"]}, headers=owner)
    assert r.status_code == 201, r.text
    added = r.json()["lines"][-1]
    assert added["product"] == "Biovit 80" and added["expected"] == 0
    again = await client.post(f"/api/counts/{c['id']}/lines", json={"productId": b["id"]}, headers=owner)
    assert again.status_code == 409 and "bor" in again.json()["detail"]
    fresh = await make_product(client, owner, name="Hech kirim qilinmagan", barcode="4780000000031")
    none = await client.post(f"/api/counts/{c['id']}/lines", json={"productId": fresh["id"]}, headers=owner)
    assert none.status_code == 409 and "kirim" in none.json()["detail"]

    await client.patch(f"/api/counts/{c['id']}", json={"lines": [{"id": added["id"], "counted": 10}]}, headers=owner)
    closed = (await client.post(f"/api/counts/{c['id']}/close", headers=owner)).json()
    assert closed["status"] == "closed" and closed["surplusCost"] == 5_000 and closed["shortageCost"] == 0
    prod = (await client.get(f"/api/products/{b['id']}", headers=owner)).json()
    assert prod["stock"]["sellable"] == 10
    # Yopilgandan keyin qo'shib bo'lmaydi
    late = await client.post(f"/api/counts/{c['id']}/lines", json={"productId": a["id"]}, headers=owner)
    assert late.status_code == 409


async def test_product_list_full_images(client, owner):
    p = await make_product(client, owner)
    r = await client.put(f"/api/products/{p['id']}/image", json={"thumb": PNG_URL, "full": PNG_URL}, headers=owner)
    assert r.status_code == 200, r.text
    thumb = (await client.get("/api/products", headers=owner)).json()["items"][0]["thumb"]
    full = (await client.get("/api/products", params={"images": "full"}, headers=owner)).json()["items"][0]["thumb"]
    assert thumb.startswith("data:image/png") and full.startswith("data:image/png")
    bad = await client.get("/api/products", params={"images": "huge"}, headers=owner)
    assert bad.status_code == 422


async def test_service_stock_by_barcode(client, owner):
    await fund(client, owner)
    p = await make_product(client, owner, name="Ivermek 50 ml", code="IV-50")
    await receive(client, owner, p, 1, 50_000)
    by_name = (await client.get("/service/stock", params={"q": "iverm"}, headers=SVC)).json()
    assert by_name[0]["name"] == "Ivermek 50 ml" and by_name[0]["sellable"] == 50
    assert any(u["isDefault"] for u in by_name[0]["units"])
    by_code = (await client.get("/service/stock", params={"q": "4780000000017"}, headers=SVC)).json()
    assert [x["name"] for x in by_code] == ["Ivermek 50 ml"]
    assert (await client.get("/service/stock", params={"q": "IV-50"}, headers=SVC)).json()[0]["code"] == "IV-50"
