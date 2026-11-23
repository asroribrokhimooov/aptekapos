"""Windows ilovasi rejimi: server API bilan birga panelni (statik fayllarni) ham beradi."""


async def test_panel_served_and_api_wins(client, owner):
    res = await client.get("/health")
    assert res.json() == {"ok": True, "app": "aptekapos"}

    res = await client.get("/")
    assert res.status_code == 200 and "bosh" in res.text

    res = await client.get("/pos/")
    assert res.status_code == 200 and "kassa" in res.text

    res = await client.get("/pos")  # slashsiz manzil sahifaga yo'naltiriladi
    assert res.status_code in (301, 307, 308) and res.headers["location"].endswith("/pos/")

    res = await client.get("/yoq-sahifa/")
    assert res.status_code == 404 and "topilmadi" in res.text

    # API panel ostida qolib ketmaydi: token yo'q — 401 JSON, token bor — ma'lumot
    res = await client.get("/api/settings")
    assert res.status_code == 401 and res.headers["content-type"].startswith("application/json")
    res = await client.get("/api/settings", headers=owner)
    assert res.status_code == 200 and "pos" in res.json()
    res = await client.get("/api/yoq-endpoint", headers=owner)
    assert res.status_code == 404 and res.headers["content-type"].startswith("application/json")
