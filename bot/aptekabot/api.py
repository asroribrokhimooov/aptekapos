"""Backend bilan aloqa (xizmat tokeni orqali)."""

import httpx

from aptekabot.config import get_settings


class ApiError(Exception):
    pass


class Api:
    def __init__(self, client: httpx.AsyncClient | None = None):
        s = get_settings()
        self.client = client or httpx.AsyncClient(
            base_url=s.api_url.rstrip("/"), timeout=15, headers={"X-Service-Token": s.service_token}
        )

    async def _get(self, path: str, **params):
        try:
            res = await self.client.get(path, params={k: v for k, v in params.items() if v is not None})
        except httpx.HTTPError as e:
            raise ApiError("Server bilan aloqa yo'q") from e
        if res.status_code == 404:
            return None
        if res.status_code >= 400:
            raise ApiError(f"Server xatosi ({res.status_code})")
        return res.json()

    async def whois(self, telegram_id: int) -> dict | None:
        return await self._get(f"/service/whois/{telegram_id}")

    async def summary(self, day: str | None = None) -> dict:
        return await self._get("/service/summary", day=day)

    async def alerts(self) -> dict:
        return await self._get("/service/alerts")

    async def stock(self, q: str) -> list[dict]:
        return await self._get("/service/stock", q=q) or []

    async def debts(self) -> dict:
        return await self._get("/service/debts")

    async def close(self) -> None:
        await self.client.aclose()
