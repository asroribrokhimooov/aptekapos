"""Telegram orqali birinchi kirish → o'z login/parolini yaratish; parolni Telegram bot orqali tiklash."""

import time

import jwt as pyjwt
import pytest

from app.config import get_settings
from app.routers import password_reset, telegram_auth


async def _tg_login(client, monkeypatch, tid: int) -> dict:
    async def exchange(session, p, code):
        return {"id": tid, "name": "Ega"}

    monkeypatch.setattr(telegram_auth, "_exchange", exchange)
    start = (await client.post("/api/auth/telegram/start", json={})).json()
    r = await client.post("/api/auth/telegram/finish", json={"code": "c0de", "state": start["state"]})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
async def tg(client, owner):
    body = {"clientId": "9078925086", "clientSecret": "s"}
    assert (await client.patch("/api/settings/telegram", json=body, headers=owner)).status_code == 200


async def test_first_telegram_login_requires_own_credentials(client, owner, tg, monkeypatch):
    out = await _tg_login(client, monkeypatch, 111)  # conftest: OWNER_TELEGRAM_ID=111
    assert out["setupRequired"] is True and out["user"]["credentialsSet"] is False
    claims = pyjwt.decode(out["accessToken"], options={"verify_signature": False})
    assert claims["setup"] is True and claims["exp"] - claims["iat"] <= 31 * 60
    h = {"Authorization": f"Bearer {out['accessToken']}"}
    # Panel yopiq — faqat «men» va login/parol yaratish
    assert (await client.get("/api/auth/me", headers=h)).json()["setupRequired"] is True
    for path in ("/api/dashboard", "/api/settings", "/api/products"):
        r = await client.get(path, headers=h)
        assert r.status_code == 403 and "login va parol" in r.json()["detail"], path
    assert (await client.post("/api/auth/refresh", headers=h)).status_code == 403
    # Oddiy, login bilan bir xil, juda qisqa login — rad etiladi
    for body in (
        {"username": "boss", "password": "12345678"},
        {"username": "bossman1", "password": "bossman1"},
        {"username": "a", "password": "Yangi-parol-2026"},
    ):
        assert (await client.post("/api/auth/setup", json=body, headers=h)).status_code == 422, body
    r = await client.post("/api/auth/setup", json={"username": "Boss", "password": "Yangi-parol-2026"}, headers=h)
    assert r.status_code == 200, r.text
    full = r.json()
    assert full["setupRequired"] is False and full["user"]["username"] == "Boss" and full["user"]["credentialsSet"]
    # Eski cheklangan token endi ishlamaydi, yangisi to'liq
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401
    h2 = {"Authorization": f"Bearer {full['accessToken']}"}
    assert (await client.get("/api/settings", headers=h2)).status_code == 200
    again = {"username": "boss2", "password": "Boshqa-parol-1"}
    assert (await client.post("/api/auth/setup", json=again, headers=h2)).status_code == 409
    # Endi ikkala usulda: login/parol va Telegram (setup boshqa so'ralmaydi)
    r = await client.post("/api/auth/login", json={"username": "Boss", "password": "Yangi-parol-2026"})
    assert r.status_code == 200 and r.json()["setupRequired"] is False
    assert (await _tg_login(client, monkeypatch, 111))["setupRequired"] is False


async def test_setup_username_must_be_free(client, owner, tg, monkeypatch):
    body = {"username": "kassa", "password": "Kassa-parol-77", "fullName": "K", "role": "cashier"}
    assert (await client.post("/api/staff", json=body, headers=owner)).status_code == 201
    h = {"Authorization": f"Bearer {(await _tg_login(client, monkeypatch, 111))['accessToken']}"}
    r = await client.post("/api/auth/setup", json={"username": "KASSA", "password": "Yangi-parol-2026"}, headers=h)
    assert r.status_code == 409


async def test_password_change_keeps_remembered_session(client, owner):
    body = {"currentPassword": "apteka-admin", "newPassword": "Yangi-parol-2026"}
    r = await client.post("/api/auth/me/password", json=body, headers=owner)
    assert r.status_code == 200, r.text
    claims = pyjwt.decode(r.json()["accessToken"], options={"verify_signature": False})
    assert claims["rem"] is True and claims["exp"] - claims["iat"] >= 29 * 24 * 3600
    assert r.json()["user"]["credentialsSet"] is True


class FakeBot:
    """Telegram Bot API o'rnida: getUpdates navbati va yuborilgan xabarlar."""

    def __init__(self):
        self.updates: list[dict] = []
        self.sent: list[dict] = []

    def start(self, tid: int, text: str, age: int = 0):
        msg = {"text": text, "date": int(time.time()) - age, "chat": {"id": tid}, "from": {"id": tid}}
        self.updates.append({"update_id": len(self.updates) + 1, "message": msg})

    async def api(self, client, method, **payload):
        if method == "getUpdates":
            return {"ok": True, "result": [u for u in self.updates if u["update_id"] >= payload["offset"]]}
        self.sent.append(payload)
        return {"ok": True}


@pytest.fixture
def bot(monkeypatch):
    fake = FakeBot()
    monkeypatch.setattr(password_reset, "_api", fake.api)
    monkeypatch.setattr(password_reset, "_offset", 0)
    monkeypatch.setattr(password_reset, "POLL_EVERY", 0)
    s = get_settings()
    monkeypatch.setattr(s, "reset_bot_token", "123:abc")
    monkeypatch.setattr(s, "reset_bot_username", "t.me/verifiousbot")
    return fake


async def _status(client, token: str) -> dict:
    return (await client.post("/api/auth/reset/status", json={"token": token})).json()


async def test_reset_disabled_without_bot(client):
    assert (await client.get("/api/auth/reset/config")).json() == {"enabled": False, "bot": ""}
    assert (await client.post("/api/auth/reset/start")).status_code == 503


async def test_password_reset_via_bot(client, owner, tg, monkeypatch, bot):
    await _tg_login(client, monkeypatch, 111)  # ega hisobiga Telegram 111 bog'lanadi
    assert (await client.get("/api/auth/reset/config")).json() == {"enabled": True, "bot": "verifiousbot"}
    start = (await client.post("/api/auth/reset/start")).json()
    token = start["token"]
    assert start["link"] == f"https://t.me/verifiousbot?start={token}"
    assert (await _status(client, token))["state"] == "waiting"
    # Eski xabar va havolasiz /start e'tiborsiz (havolasizga yo'l-yo'riq javobi)
    bot.start(111, f"/start {token}", age=3600)
    bot.start(555, "/start")
    assert (await _status(client, token))["state"] == "waiting"
    assert "unutdingizmi" in bot.sent[-1]["text"]
    bot.start(111, f"/start {token}")
    assert (await _status(client, token))["state"] == "sent"
    msg = bot.sent[-1]
    assert msg["chat_id"] == 111 and "admin" in msg["text"]
    code = msg["text"].split("<b>")[1].split("</b>")[0]
    assert len(code) == 4 and code.isdigit()
    # Boshqa akkaunt o'sha havola bilan Start bossa — kod unga bormaydi
    sent = len(bot.sent)
    bot.start(555, f"/start {token}")
    await client.post("/api/auth/reset/start")  # sahifa yangilanmasa ham boshqa so'rov poll qiladi
    other = (await client.post("/api/auth/reset/start")).json()["token"]
    await _status(client, other)
    assert all(m["chat_id"] != 555 or code not in m["text"] for m in bot.sent[sent:])
    # Noto'g'ri kod — urinishlar sanaladi
    wrong = f"{(int(code) + 1) % 10000:04d}"
    body = {"token": token, "code": wrong, "password": "Tiklangan-parol-1"}
    r = await client.post("/api/auth/reset/finish", json=body)
    assert r.status_code == 400 and "4 ta" in r.json()["detail"]
    r = await client.post("/api/auth/reset/finish", json={**body, "code": code})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["username"] == "admin" and r.json()["setupRequired"] is False
    # Eski sessiyalar yopildi, yangi parol ishlaydi, havola bir martalik
    assert (await client.get("/api/auth/me", headers=owner)).status_code == 401
    login = {"username": "admin", "password": "Tiklangan-parol-1"}
    assert (await client.post("/api/auth/login", json=login)).status_code == 200
    assert (await client.post("/api/auth/reset/finish", json={**body, "code": code})).status_code == 410
    assert (await _status(client, token))["state"] == "expired"


async def test_reset_unlinked_and_attempt_limit(client, owner, tg, monkeypatch, bot):
    token = (await client.post("/api/auth/reset/start")).json()["token"]
    bot.start(777, f"/start {token}")
    assert await _status(client, token) == {"state": "unlinked", "telegramId": 777}
    assert "777" in bot.sent[-1]["text"]
    body = {"token": token, "code": "1234", "password": "Tiklangan-parol-1"}
    assert (await client.post("/api/auth/reset/finish", json=body)).status_code == 410
    # 5 ta noto'g'ri kod — havola yopiladi
    await _tg_login(client, monkeypatch, 111)
    token = (await client.post("/api/auth/reset/start")).json()["token"]
    bot.start(111, f"/start {token}")
    assert (await _status(client, token))["state"] == "sent"
    code = bot.sent[-1]["text"].split("<b>")[1].split("</b>")[0]
    wrong = f"{(int(code) + 1) % 10000:04d}"
    for _ in range(5):
        r = await client.post("/api/auth/reset/finish", json={**body, "token": token, "code": wrong})
        assert r.status_code == 400
    r = await client.post("/api/auth/reset/finish", json={**body, "token": token, "code": code})
    assert r.status_code == 410
