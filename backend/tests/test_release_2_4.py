"""Kassa saralashi, fayllarni ko‘rish va zaxiradan tiklashdagi nosozliklar."""

import io
import json
import zipfile

from conftest import fund, make_product, make_user, receive
from openpyxl import Workbook

from app import docstore
from app.config import get_settings
from app.routers import backup as backup_api


async def test_quick_grid(client, owner):
    await fund(client, owner)
    a = await make_product(client, owner)
    b = await make_product(client, owner, name="Beta", pack=None, base_price=25000, barcode=None)
    await receive(client, owner, a, 1, 25000)
    await receive(client, owner, b, 2, 10000)
    prefs = {"productColumns": 2, "productSort": "cheap", "productImages": False, "productPageSize": 12}
    change = await client.patch("/api/settings/pos", headers=owner, json=prefs)
    assert change.is_success, change.text
    prefs2 = (await client.get("/api/settings", headers=owner)).json()["pos"]
    assert prefs.items() <= prefs2.items()
    assert (await client.patch("/api/settings/pos", headers=owner, json={"productColumns": 10})).status_code == 422
    for order, first in [("cheap", b), ("stock", a), ("new", b), ("expensive", a)]:
        res = await client.get("/api/products", params={"filter": "quick", "images": "none", "sort": order, "size": 1}, headers=owner)
        assert res.status_code == 200, res.text
        assert res.json()["total"] == 2 and res.json()["items"][0]["id"] == first["id"]


async def _doc(client, owner, filename, data):
    r = await client.post("/api/documents", headers=owner, data={"category": "charter", "title": "Hisob"},
                          files={"file": (filename, data)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_preview(client, owner):
    wb = Workbook()
    wb.active.append(["Nomi", "Summa"])
    wb.active.append(["Vitamin", 23000])
    buf = io.BytesIO()
    wb.save(buf)
    x = await _doc(client, owner, "doc.xlsx", buf.getvalue())
    p = await client.get(f"/api/documents/{x}/preview", headers=owner)
    assert p.json()["sheets"][0]["rows"][1] == ["Vitamin", "23000"]
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("word/document.xml", '<w:doc xmlns:w="urn:w"><w:p><w:t>Hujjat</w:t></w:p></w:doc>')
    x = await _doc(client, owner, "doc.docx", f.getvalue())
    assert (await client.get(f"/api/documents/{x}/preview", headers=owner)).json()["text"] == "Hujjat"
    x = await _doc(client, owner, "doc.zip", f.getvalue())
    assert (await client.get(f"/api/documents/{x}/preview", headers=owner)).json()["rows"][0][0] == "word/document.xml"
    x = await _doc(client, owner, "doc.txt", b"Sotuv")
    assert (await client.get(f"/api/documents/{x}/preview", headers=owner)).json()["text"] == "Sotuv"
    assert (await client.get(f"/api/documents/{x}/preview")).status_code == 401


async def test_backup_verification_and_recovery(client, owner, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(get_settings(), "backup_dir", "./backups")
    cashier = await make_user(client, owner, "cash24", "cashier", "9371")
    assert (await client.get("/api/backup/meta", headers=cashier)).status_code == 403
    assert (await client.post("/api/backup/snapshot", headers=cashier)).status_code == 403
    x = await _doc(client, owner, "doc.txt", b"Ubox")
    first = await client.post("/api/backup/snapshot", headers=owner)
    assert first.is_success, first.text
    name = first.json()["name"]
    history = (await client.get("/api/backup/meta", headers=owner)).json()["history"]
    assert history[0]["name"] == name
    assert (await client.get("/api/backup/archive", params={"name": "else.db"}, headers=owner)).status_code == 404
    blob = await client.get("/api/backup/archive", params={"name": name}, headers=owner)
    assert blob.status_code == 200, blob.text
    path = docstore.path_of(docstore.digest(b"Ubox"))
    path.write_bytes(b"xxxx")
    assert (await client.get(f"/api/documents/{x}/file", headers=owner)).content == b"Ubox"
    assert path.read_bytes() == b"Ubox"
    check = "/api/backup/restore/check"
    payload = {"file": ("z.zip", blob.content)}
    assert (await client.post(check, files=payload, headers=owner)).status_code == 200
    for key in ("doc", "db"):
        invalid = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(blob.content)) as src, zipfile.ZipFile(invalid, "w") as dst:
            for member in src.namelist():
                content = src.read(member)
                if key == "doc" and "/hujjatlar/" in member:
                    content = b"xxxx"
                if key == "db" and member == "manifest.json":
                    manifest = json.loads(content)
                    manifest["db"]["sha256"] = "0" * 64
                    content = json.dumps(manifest).encode()
                dst.writestr(member, content)
        response = await client.post(check, files={"file": ("bad.zip", invalid.getvalue())}, headers=owner)
        assert response.status_code == 422 and "nazorat" in response.json()["detail"], response.text

    async def fail():
        raise RuntimeError("migration")

    await make_product(client, owner)
    monkeypatch.setattr(backup_api, "create_schema", fail)
    r = await client.post("/api/backup/restore", files=payload, headers=owner)
    assert r.status_code == 500 and "qaytarildi" in r.json()["detail"]
    assert (await client.get("/api/products", headers=owner)).json()["total"] == 1
