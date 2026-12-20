import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp())
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["BOT_TOKEN"] = ""
os.environ["SERVICE_TOKEN"] = "svc"
os.environ["OWNER_TELEGRAM_ID"] = "111"
os.environ["BACKUP_DIR"] = str(_tmp / "backups")
os.environ["DEBUG"] = "true"
os.environ["ADMIN_PASSWORD"] = "apteka-admin"
os.environ["ALLOWED_HOSTS"] = "test,localhost,127.0.0.1"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789abcdef0123456789"
# Windows ilovasidagidek: panel statik fayllari ham ulangan (API marshrutlari ustun turishini tekshirish uchun)
_web = _tmp / "web"
(_web / "pos").mkdir(parents=True)
(_web / "index.html").write_text("<html>bosh</html>", "utf-8")
(_web / "pos" / "index.html").write_text("<html>kassa</html>", "utf-8")
(_web / "404.html").write_text("<html>topilmadi</html>", "utf-8")
os.environ["WEB_DIR"] = str(_web)
os.environ["DOWNLOADS_DIR"] = str(_tmp / "downloads")

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app import security, throttle  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import bootstrap  # noqa: E402

security.ITERATIONS = 1_000  # sinovlarni tezlatish (ish rejimida 600 000)


@pytest.fixture
def payroll_enabled(monkeypatch):
    """Avvalgi ish haqi yozuvlari uchun alohida rejim. Boshqa sinovlar ta’sischi rejimida."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "payroll_enabled", True)


@pytest.fixture
async def client():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    throttle.reset()
    await bootstrap()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def owner(client):
    res = await client.post("/api/auth/login", json={"username": "admin", "password": "apteka-admin"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['accessToken']}"}


async def make_user(client, owner, username: str, role: str, pin: str | None = None) -> dict:
    res = await client.post(
        "/api/staff",
        json={"username": username, "password": "secret123", "role": role, "fullName": username.title(), "pin": pin},
        headers=owner,
    )
    assert res.status_code == 201, res.text
    res = await client.post("/api/auth/login", json={"username": username, "password": "secret123"})
    return {"Authorization": f"Bearer {res.json()['accessToken']}"}


async def make_product(
    client,
    h,
    name="Ivermek 50 ml",
    base="ml",
    base_price=900,
    pack="flakon",
    factor=50,
    pack_price=42000,
    barcode="4780000000017",
    **extra,
) -> dict:
    units = [{"name": base, "factor": 1, "price": base_price}]
    if pack:
        units.append({"name": pack, "factor": factor, "price": pack_price, "isDefault": True})
    res = await client.post(
        "/api/products",
        json={
            "name": name,
            "baseUnit": base,
            "units": units,
            "barcodes": [{"code": barcode, "unit": pack or base}] if barcode else [],
            "minStock": 100,
            **extra,
        },
        headers=h,
    )
    assert res.status_code == 201, res.text
    return res.json()


async def receive(
    client,
    h,
    product: dict,
    qty: int,
    cost: int,
    *,
    unit: str | None = None,
    supplier_id=None,
    expiry="2030-01-01",
    paid_now=0,
    vat_rate=0,
    kind="purchase",
) -> dict:
    unit_obj = next(u for u in product["units"] if u["name"] == (unit or product["units"][-1]["name"]))
    res = await client.post(
        "/api/purchases",
        json={
            "kind": kind,
            "supplierId": supplier_id,
            "lines": [
                {
                    "productId": product["id"],
                    "unitId": unit_obj["id"],
                    "qty": qty,
                    "cost": cost,
                    "expiry": expiry,
                    "batchNo": "B1",
                    "vatRate": vat_rate,
                }
            ],
        },
        headers=h,
    )
    assert res.status_code == 201, res.text
    res = await client.post(f"/api/purchases/{res.json()['id']}/post", json={"paidNow": paid_now}, headers=h)
    assert res.status_code == 200, res.text
    return res.json()


async def fund(client, h, cash: int = 10_000_000, bank: int = 10_000_000) -> None:
    """Boshlang'ich pul qoldig'i — tizim yo'q pulni sarflashga yo'l qo'ymaydi."""
    for method, amount in (("cash", cash), ("bank", bank)):
        if amount:
            r = await client.post(
                "/api/cash/operations",
                json={"kind": "deposit", "amount": amount, "method": method, "note": "Boshlang'ich qoldiq"},
                headers=h,
            )
            assert r.status_code in (200, 201), r.text
