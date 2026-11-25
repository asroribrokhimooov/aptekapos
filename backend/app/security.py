import asyncio
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings

ALGORITHM = "HS256"
ITERATIONS = 600_000  # PBKDF2-HMAC-SHA256 uchun tavsiya etilgan daraja
_LEGACY_ITERATIONS = 390_000  # eski ko'rinish: pbkdf2$tuz$digest (takrorlar soni yozilmagan)
_dummy: str | None = None


def _digest(password: str, salt: str, iterations: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    return f"pbkdf2${ITERATIONS}${salt}${_digest(password, salt, ITERATIONS)}"


def _parse(stored: str) -> tuple[int, str, str] | None:
    parts = stored.split("$")
    if len(parts) == 3 and parts[0] == "pbkdf2":
        return _LEGACY_ITERATIONS, parts[1], parts[2]
    if len(parts) == 4 and parts[0] == "pbkdf2" and parts[1].isdigit():
        return int(parts[1]), parts[2], parts[3]
    return None


def is_hash(stored: str) -> bool:
    return _parse(stored) is not None


def verify_password(password: str, stored: str | None) -> bool:
    parsed = _parse(stored) if stored else None
    if not parsed:
        return False
    iterations, salt, digest = parsed
    return hmac.compare_digest(_digest(password, salt, iterations), digest)


def needs_rehash(stored: str) -> bool:
    parsed = _parse(stored)
    return parsed is None or parsed[0] < ITERATIONS


def dummy_hash() -> str:
    """Mavjud bo'lmagan login uchun ham xuddi shuncha vaqt sarflash (login borligini vaqtdan bilib bo'lmasin)."""
    global _dummy
    if _dummy is None:
        _dummy = hash_password(secrets.token_urlsafe(12))
    return _dummy


# Xeshlash ~0.2-0.3 s protsessor vaqti oladi. Alohida oqimda bajariladi: shu payt kassa boshqa so'rovlarga javob beradi.


async def hash_async(password: str) -> str:
    return await asyncio.to_thread(hash_password, password)


async def verify_async(password: str, stored: str | None) -> bool:
    return await asyncio.to_thread(verify_password, password, stored)


async def matching(password: str, stored: list[str | None]) -> list[bool]:
    """Bir nechta xeshni parallel tekshiradi (PIN qaysi xodimniki ekanini topish uchun)."""
    return list(await asyncio.gather(*(verify_async(password, s) for s in stored)))


def create_token(subject: str, ttl: timedelta, **claims) -> str:
    payload = {"sub": subject, "exp": datetime.now(UTC) + ttl, **claims}
    return jwt.encode(payload, get_settings().secret_key, algorithm=ALGORITHM)


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        return None
