"""kerakli.md dagi USERNAME / PASSWORD dan default-owner.json yasaydi: parolning o'zi emas, xeshi yoziladi.

build.ps1 chaqiradi. kerakli.md yoki parol bo'lmasa — fayl o'chiriladi (ilova tasodifiy parol yaratadi).
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config import WEAK_PASSWORDS  # noqa: E402
from app.security import hash_password  # noqa: E402

src, out = ROOT / "kerakli.md", ROOT / "desktop" / "default-owner.json"
out.unlink(missing_ok=True)
values = {}
if src.exists():
    for line in src.read_text("utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key.strip().upper()] = value.strip().strip("\"'").strip()
username, password = values.get("USERNAME", ""), values.get("PASSWORD", "")
if not username or not password:
    print("kerakli.md da USERNAME/PASSWORD yo'q: ilova tasodifiy parol yaratadi")
    sys.exit(0)
if not re.fullmatch(r"[A-Za-z0-9_.-]{3,60}", username):
    sys.exit("XATO: USERNAME 3-60 ta lotin harf, raqam yoki . _ - bo'lsin")
if len(password) < 8 or password.lower() in WEAK_PASSWORDS:
    sys.exit("XATO: PASSWORD kamida 8 belgi va oddiy bo'lmasin")
out.write_text(json.dumps({"username": username, "passwordHash": hash_password(password)}), "utf-8")
print("Standart ega tayyor (faqat parol xeshi yozildi)")
