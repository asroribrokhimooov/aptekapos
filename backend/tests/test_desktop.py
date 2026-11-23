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
    res = await client.post("/api/yoq-endpoint", headers=owner, json={})
    assert res.status_code == 404 and res.headers["content-type"].startswith("application/json")
    # Mavjud manzil, noto'g'ri metod — 405 (404 emas)
    res = await client.delete("/api/settings", headers=owner)
    assert res.status_code == 405


def _put_installers(d):
    import os
    import time

    d.mkdir(parents=True, exist_ok=True)
    old, new = d / "AptekaPOS-Setup-1.0.0.exe", d / "AptekaPOS-Setup-1.0.1.exe"
    old.write_bytes(b"MZ-old")
    new.write_bytes(b"MZ-new-installer")
    (d / "boshqa-fayl.txt").write_text("x")
    now = time.time()
    os.utime(old, (now - 60, now - 60))
    os.utime(new, (now, now))


def _clear(d):
    if d.exists():
        for f in d.iterdir():
            f.unlink()


async def test_windows_installer_download(client, monkeypatch):
    import os
    from pathlib import Path

    from app.config import get_settings

    d = Path(os.environ["DOWNLOADS_DIR"])
    _clear(d)

    # Hali fayl yo'q — sahifa buni bilishi kerak, yuklab olish 404
    res = await client.get("/api/download/windows/info")
    assert res.status_code == 200 and res.json() == {"available": False}
    assert (await client.get("/api/download/windows")).status_code == 404

    # Tashqi havola (GitHub Releases) berilgan bo'lsa — unga yo'naltiriladi
    monkeypatch.setattr(get_settings(), "desktop_download_url", "https://example.com/AptekaPOS-Setup.exe")
    info = (await client.get("/api/download/windows/info")).json()
    assert info["available"] and info["external"] and info["url"].startswith("https://example.com/")
    res = await client.get("/api/download/windows")
    assert res.status_code == 307 and res.headers["location"] == "https://example.com/AptekaPOS-Setup.exe"

    # Serverdagi fayl ustun; bir nechta bo'lsa — eng yangisi. Kirish (token) talab qilinmaydi.
    _put_installers(d)
    info = (await client.get("/api/download/windows/info")).json()
    assert info["available"] and not info["external"]
    assert info["fileName"] == "AptekaPOS-Setup-1.0.1.exe" and info["version"] == "1.0.1" and info["size"] == 16
    res = await client.get("/api/download/windows")
    assert res.status_code == 200 and res.content == b"MZ-new-installer"
    assert "AptekaPOS-Setup-1.0.1.exe" in res.headers["content-disposition"]
    _clear(d)


def test_empty_env_values(tmp_path, monkeypatch):
    """.env dagi bo'sh qatorlar: ixtiyoriy maydonlar standartni oladi, maxfiy kalitlar esa bo'sh (o'chiq) qoladi."""
    from app.config import Settings

    for k in ("OWNER_TELEGRAM_ID", "BACKUP_DIR", "SERVICE_TOKEN", "ADMIN_CHAT_IDS", "BOT_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text("OWNER_TELEGRAM_ID=\nBACKUP_DIR=\nSERVICE_TOKEN=\nADMIN_CHAT_IDS=\nBOT_TOKEN=real-token\n", "utf-8")
    s = Settings(_env_file=env)
    assert s.owner_telegram_id is None and s.backup_dir == "./backups" and s.admin_chat_ids == []
    assert s.service_token == ""  # standart "dev-service-token" EMAS — /service o'chiq qoladi
    # Muhitdagi bo'sh qiymat .env dagini bosib o'tadi (testlar va ilova botni shunday o'chiradi)
    monkeypatch.setenv("BOT_TOKEN", "")
    monkeypatch.setenv("ADMIN_CHAT_IDS", "111, 222")
    s = Settings(_env_file=env)
    assert s.bot_token == "" and s.admin_chat_ids == [111, 222]
