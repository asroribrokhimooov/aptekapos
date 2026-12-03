"""Parol va PIN tanlashga qarshi: kalit bo'yicha (login, xodim, IP, umumiy) xato urinishlarni sanaydi.

Kalit ko'rinishi — "tur:qiymat". Har bir tur uchun o'z chegarasi bor (LIMITS). Ketma-ket bloklarda muddat ikki
baravar oshib boradi (15 daqiqa → 30 → … → 4 soat). To'g'ri kirilganda hisob nolga tushadi.
Jarayon ichidagi oddiy hisoblagich — bitta server uchun yetarli.
"""

import time

from fastapi import HTTPException

WINDOW = 15 * 60
LOCK = 15 * 60
MAX_LOCK = 4 * 3600
MAX_KEYS = 5_000

MAX_FAILS = 5
LIMITS = {
    "ui": 5,  # bitta login + bitta kompyuter
    "ip": 20,  # bitta kompyuterdan istalgan login
    "u": 30,  # bitta login — istalgan joydan (begona odam egani tez bloklab qo'ymasligi uchun kattaroq)
    "pin-ui": 5,  # tezkor PIN: bitta login + bitta kompyuter
    "pin-ip": 15,  # tezkor PIN: bitta kompyuterdan istalgan login
    "pin-u": 15,  # tezkor PIN: bitta login — istalgan joydan
    "ok": 5,  # tasdiqlash PIN kodi — bitta kassir
    "ok-all": 20,  # tasdiqlash PIN kodi — hammasi birga
    "pw": 5,  # profilda joriy parolni tekshirish
    "reset-ip": 10,  # parolni tiklash: yangi havola yoki noto'g'ri kod — bitta kompyuterdan
    "reset-start": 10,  # parolni tiklash: yangi havola — bitta kompyuterdan, har so'rov sanaladi
    "tg-start": 20,  # Telegram orqali kirish: yangi so'rov — bitta kompyuterdan, har so'rov sanaladi
}

_fails: dict[str, list[float]] = {}
_locked: dict[str, float] = {}
_strikes: dict[str, tuple[int, float]] = {}  # ketma-ket bloklar soni va oxirgisining vaqti


def _limit(key: str) -> int:
    return LIMITS.get(key.split(":", 1)[0], MAX_FAILS)


def locked_for(*keys: str) -> int:
    """Bloklangan bo'lsa, qolgan soniyalar; aks holda 0."""
    now = time.monotonic()
    left = 0
    for key in keys:
        until = _locked.get(key, 0)
        if until > now:
            left = max(left, int(until - now) + 1)
        elif key in _locked:
            del _locked[key]
    return left


def fail(*keys: str) -> int:
    """Xato urinishni yozadi; qolgan urinishlar sonini qaytaradi (0 — bloklandi)."""
    now = time.monotonic()
    _prune(now)
    remaining: int | None = None
    for key in keys:
        limit = _limit(key)
        hits = [t for t in _fails.get(key, []) if now - t < WINDOW] + [now]
        _fails[key] = hits
        if len(hits) >= limit:
            count, last = _strikes.get(key, (0, 0.0))
            count = count + 1 if now - last < 24 * 3600 else 1
            _strikes[key] = (count, now)
            _locked[key] = now + min(LOCK * 2 ** (count - 1), MAX_LOCK)
            _fails.pop(key, None)
        left = max(0, limit - len(hits))
        remaining = left if remaining is None else min(remaining, left)
    return remaining or 0


def success(*keys: str) -> None:
    for key in keys:
        _fails.pop(key, None)
        _locked.pop(key, None)
        _strikes.pop(key, None)


def reset() -> None:
    _fails.clear()
    _locked.clear()
    _strikes.clear()


def _prune(now: float) -> None:
    """Xotira cheksiz o'smasin: tasodifiy loginlar bilan ko'p urinilsa, eskirgan yozuvlar tashlanadi."""
    if len(_fails) + len(_locked) + len(_strikes) < MAX_KEYS:
        return
    for k in [k for k, hits in _fails.items() if not hits or now - hits[-1] >= WINDOW]:
        del _fails[k]
    for k in [k for k, until in _locked.items() if until <= now]:
        del _locked[k]
    for k in [k for k, (_, at) in _strikes.items() if now - at >= 24 * 3600]:
        del _strikes[k]
    while len(_fails) > MAX_KEYS:  # hammasi yangi bo'lsa — eng eskisi
        _fails.pop(next(iter(_fails)))


def message(seconds: int) -> str:
    return f"Juda ko'p xato urinish. {max(1, (seconds + 59) // 60)} daqiqadan keyin urinib ko'ring"


def check(*keys: str) -> None:
    if wait := locked_for(*keys):
        raise HTTPException(429, message(wait), headers={"Retry-After": str(wait)})


def hit(key: str) -> None:
    """Har bir chaqiruvni sanaydi (xato bo'lmasa ham): bazaga yozuv yaratadigan ochiq so'rovlar uchun."""
    check(key)
    fail(key)
