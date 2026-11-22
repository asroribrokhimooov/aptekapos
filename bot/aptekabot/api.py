"""Backend bilan aloqa (xizmat tokeni orqali)."""

import httpx

from aptekabot.config import get_settings


class ApiError(Exception):
    pass


class Api:
    def __init__(self, client: httpx.AsyncClient | None = None):
        s = get_settings()
        self.client = client or httpx.AsyncClient(
            base_url=s.api_url.rstrip("/"), timeout=30, headers={"X-Service-Token": s.service_token}
        )

    async def _raw(self, path: str, **params) -> httpx.Response:
        try:
            res = await self.client.get(path, params={k: v for k, v in params.items() if v is not None})
        except httpx.HTTPError as e:
            raise ApiError("Server bilan aloqa yo'q") from e
        if res.status_code >= 400 and res.status_code != 404:
            raise ApiError(f"Server xatosi ({res.status_code})")
        return res

    async def _get(self, path: str, **params):
        res = await self._raw(path, **params)
        return None if res.status_code == 404 else res.json()

    async def whois(self, telegram_id: int) -> dict | None:
        return await self._get(f"/service/whois/{telegram_id}")

    async def summary(self, day: str | None = None) -> dict:
        return await self._get("/service/summary", day=day)

    async def period(self, date_from: str, date_to: str) -> dict:
        return await self._get("/service/period", **{"from": date_from, "to": date_to})

    async def alerts(self) -> dict:
        return await self._get("/service/alerts")

    async def stock(self, q: str) -> list[dict]:
        return await self._get("/service/stock", q=q) or []

    async def debts(self) -> dict:
        return await self._get("/service/debts")

    async def shifts(self, limit: int = 8) -> list[dict]:
        return await self._get("/service/shifts", limit=limit) or []

    async def shift(self, sid: int) -> dict | None:
        return await self._get(f"/service/shifts/{sid}")

    async def analytics(self, days: int = 30) -> dict:
        return await self._get("/service/analytics", days=days)

    async def integrity(self) -> dict:
        return await self._get("/service/integrity")

    async def xlsx(self, kind: str, date_from: str | None = None, date_to: str | None = None) -> bytes:
        res = await self._raw("/service/xlsx", kind=kind, **{"from": date_from, "to": date_to})
        if res.status_code != 200:
            raise ApiError("Fayl tayyorlanmadi")
        return res.content

    async def close(self) -> None:
        await self.client.aclose()
