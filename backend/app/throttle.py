"""Parol tanlashga qarshi: kalit bo'yicha (login, Telegram ID, IP) xato urinishlarni sanaydi.

Jarayon ichidagi oddiy hisoblagich. Bir nechta worker bo'lsa har biri alohida sanaydi — baribir
qo'pol kuch hujumini keskin sekinlashtiradi; keyinchalik Redis'ga ko'chirish oson.
"""

import time

MAX_FAILS = 5
WINDOW = 15 * 60
LOCK = 15 * 60

_fails: dict[str, list[float]] = {}
_locked: dict[str, float] = {}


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
    remaining = MAX_FAILS
    for key in keys:
        hits = [t for t in _fails.get(key, []) if now - t < WINDOW] + [now]
        _fails[key] = hits
        if len(hits) >= MAX_FAILS:
            _locked[key] = now + LOCK
            _fails.pop(key, None)
        remaining = min(remaining, max(0, MAX_FAILS - len(hits)))
    return remaining


def success(*keys: str) -> None:
    for key in keys:
        _fails.pop(key, None)
        _locked.pop(key, None)


def reset() -> None:
    _fails.clear()
    _locked.clear()
