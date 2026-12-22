"""Backend bilan aloqa (xizmat tokeni orqali)."""

from datetime import date

import httpx

from aptekabot.config import get_settings

REPORT_TIMEOUT = 180  # yillik PDF uzoqroq tayyorlanishi mumkin


class ApiError(Exception):
    pass


class Api:
    def __init__(self, client: httpx.AsyncClient | None = None):
        s = get_settings()
        self.client = client or httpx.AsyncClient(
            base_url=s.api_url.rstrip("/"), timeout=30, headers={"X-Service-Token": s.service_token}
        )

    async def _get(self, path: str, *, timeout: float = 30, **params) -> httpx.Response:
        try:
            res = await self.client.get(
                path, params={k: v for k, v in params.items() if v is not None}, timeout=timeout
            )
        except httpx.TimeoutException as e:
            raise ApiError("Server javob bermadi (juda uzoq kutildi). Qisqaroq davr tanlab ko'ring") from e
        except httpx.HTTPError as e:
            raise ApiError("Server bilan aloqa yo'q. Aptekadagi kompyuter yoqilganini tekshiring") from e
        if res.status_code == 422:
            try:
                detail = res.json().get("detail")
            except ValueError:
                detail = None
            raise ApiError(detail if isinstance(detail, str) else "So'rov noto'g'ri")
        if res.status_code == 401:
            raise ApiError("SERVICE_TOKEN mos emas (bot/.env va backend/.env bir xil bo'lsin)")
        if res.status_code >= 400 and res.status_code != 404:
            raise ApiError(f"Server xatosi ({res.status_code})")
        return res

    async def _json(self, path: str, **params):
        res = await self._get(path, **params)
        if res.status_code == 404 and path.startswith("/service/whois/"):
            return None
        if res.status_code != 200:
            raise ApiError("Bu bo‘lim serverda mavjud emas. Ubox POS versiyasini tekshiring.")
        try:
            data = res.json()
            if not isinstance(data, list if path == "/service/stock" else dict):
                raise ApiError("Serverdan to‘liq ma’lumot olinmadi. Qayta urinib ko‘ring.")
            return data
        except ValueError as e:  # server o'rnida boshqa dastur javob bergan bo'lsa
            raise ApiError("Server noto'g'ri javob berdi (API_URL ni tekshiring)") from e

    async def whois(self, telegram_id: int) -> dict | None:
        return await self._json(f"/service/whois/{telegram_id}")

    async def recipients(self) -> list[int]:
        return ((await self._json("/service/recipients")) or {}).get("ids") or []

    async def summary(self, day: str | None = None) -> dict:
        return await self._json("/service/summary", day=day)

    async def alerts(self) -> dict:
        return await self._json("/service/alerts")

    async def integrity(self) -> dict:
        data = await self._json("/service/integrity")
        if not isinstance(data.get("ok"), bool):
            raise ApiError("Hisobni tekshirish natijasi olinmadi")
        return data

    async def brief(self, view: str, days: int, page: int) -> dict:
        return await self._json(f"/service/brief/{view}", days=days, page=page)

    async def stock(self, q: str) -> list[dict]:
        """Tovar qidirish: nom, modda, kod yoki shtrix-kod."""
        return (await self._json("/service/stock", q=q)) or []

    async def debts(self) -> dict:
        return (await self._json("/service/debts")) or {"total": 0, "items": []}

    async def report(self, section: str, d1: date, d2: date) -> dict:
        """Hisobot matni: {"title", "icon", "period", "text"}."""
        res = await self._report(section, d1, d2, "text")
        try:
            return res.json()
        except ValueError as e:
            raise ApiError("Server noto'g'ri javob berdi") from e

    async def report_file(self, section: str, d1: date, d2: date, fmt: str) -> bytes:
        """Xuddi shu hisobot fayl ko'rinishida (fmt: pdf | xlsx)."""
        res = await self._report(section, d1, d2, fmt)
        if not res.content.startswith(b"%PDF-" if fmt == "pdf" else b"PK"):
            raise ApiError("Fayl tayyorlanmadi")
        return res.content

    async def _report(self, section: str, d1: date, d2: date, fmt: str) -> httpx.Response:
        params = {"section": section, "from": d1.isoformat(), "to": d2.isoformat(), "format": fmt}
        res = await self._get("/service/report", timeout=REPORT_TIMEOUT, **params)
        if res.status_code != 200:
            raise ApiError("Server eskirgan — Ubox POS'ni yangilang")
        return res

    async def close(self) -> None:
        await self.client.aclose()
