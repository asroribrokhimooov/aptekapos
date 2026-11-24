"""Egaga Telegram xabarlari (bekor qilingan chek, katta qaytarish, smena kamomadi...).

Xabar fon vazifasida yuboriladi: Telegram javob bermasa ham kassa to'xtab qolmaydi.
"""

import asyncio
import logging
from html import escape

import httpx
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import User

log = logging.getLogger("notify")
_client: httpx.AsyncClient | None = None
_tasks: set[asyncio.Task] = set()


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=10)
    return _client


async def recipients() -> list[int]:
    s = get_settings()
    ids = set(s.admin_chat_ids)
    if s.owner_telegram_id:
        ids.add(s.owner_telegram_id)
    async with SessionLocal() as session:
        rows = await session.scalars(
            select(User.telegram_id).where(
                User.is_active.is_(True),
                User.notify.is_(True),
                User.telegram_id.is_not(None),
                User.role.in_(("owner", "manager")),
            )
        )
        ids.update(int(r) for r in rows if r)
    return sorted(ids)


async def _send(text: str) -> None:
    token = get_settings().bot_token
    if not token:
        return
    for chat_id in await recipients():
        try:
            res = await client().post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            )
            if res.status_code != 200:
                log.warning("Telegram xabarni qabul qilmadi: %s", res.status_code)
        except httpx.HTTPError as e:  # pragma: no cover - tarmoq
            # Faqat xato turi: xato matnida so'rov manzili (bot tokeni bilan) bo'lishi mumkin
            log.warning("Telegram xabari yuborilmadi: %s", type(e).__name__)


def esc(text: object) -> str:
    """Xabarga qo'yiladigan begona matn (ism, izoh, tovar nomi): HTML teglari xabarni buzmasin."""
    return escape(str(text or ""), quote=False)


def send(text: str) -> None:
    """Fon vazifasi sifatida yuboradi (javobni kutmaydi)."""
    if not get_settings().bot_token:
        return
    task = asyncio.get_running_loop().create_task(_send(text[:4000]))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def close() -> None:
    global _client
    if _tasks:
        await asyncio.gather(*_tasks, return_exceptions=True)
    if _client is not None:
        await _client.aclose()
        _client = None


def money(v: int) -> str:
    return f"{v:,}".replace(",", " ") + " so'm"
