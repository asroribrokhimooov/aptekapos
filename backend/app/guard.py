"""Serverning tashqi himoyasi: so'rov manzili (Host) va manbasi (Origin), hajm chegarasi, xavfsizlik sarlavhalari."""

import base64
import hashlib
import re
from pathlib import Path
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.staticfiles import StaticFiles

MAX_BODY = 12 * 1024 * 1024  # Excel import 10 MB
# Kattaroq so'rov faqat shu manzillarga: hujjat fayli (25 MB) va zaxiradan tiklash (butun baza)
BIG_BODY = {"/api/documents": 26 * 1024 * 1024, "/api/backup/restore": 512 * 1024 * 1024}


def body_limit(path: str) -> int:
    for prefix, limit in BIG_BODY.items():
        if path == prefix or path.startswith(prefix + "/"):
            return limit
    return MAX_BODY


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _hostname(host: str) -> str:
    host = host.strip().lower()
    if host.startswith("["):  # IPv6: [::1]:8000
        return host.split("]", 1)[0] + "]"
    return host.split(":", 1)[0]


class Guard:
    """ASGI: begona Host (DNS rebinding), begona saytdan yozish so'rovi va juda katta so'rovlarni rad etadi."""

    def __init__(self, app, allowed_hosts: list[str], origins: list[str]):
        self.app = app
        self.hosts = {h.lower() for h in allowed_hosts}
        self.origins = {o.rstrip("/").lower() for o in origins}

    def _refuse(self, scope, headers: Headers) -> JSONResponse | None:
        host = headers.get("host", "")
        if "*" not in self.hosts and _hostname(host) not in self.hosts:
            return JSONResponse({"detail": "Noma'lum manzil (Host). Serverda ALLOWED_HOSTS ni tekshiring"}, 400)
        origin = headers.get("origin")
        if origin and scope["method"] not in SAFE_METHODS:
            same = urlsplit(origin).netloc.lower() == host.lower()
            if not same and origin.rstrip("/").lower() not in self.origins:
                return JSONResponse({"detail": "Boshqa saytdan yuborilgan so'rov rad etildi"}, 403)
        length = headers.get("content-length", "")
        if length.isdigit() and int(length) > body_limit(scope["path"]):
            return JSONResponse({"detail": "So'rov hajmi juda katta"}, 413)
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            if scope["type"] == "lifespan":
                await self.app(scope, receive, send)
            return  # websocket ishlatilmaydi

        path: str = scope["path"]
        limit = body_limit(path)
        received = 0

        async def limited():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:  # Content-Length siz (bo'lak-bo'lak) yuborilgan katta so'rov
                    raise ValueError("So'rov hajmi juda katta")
            return message

        async def protected(message):
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                for k, v in HEADERS.items():
                    h.setdefault(k, v)
                if path.startswith(("/api/", "/service/")) or path in ("/api", "/health"):
                    h.setdefault("Cache-Control", "no-store")
                elif path.startswith("/_next/static/") and message["status"] in (200, 206, 304):
                    h["Cache-Control"] = "public, max-age=31536000, immutable"  # nomida xesh bor — o'zgarmaydi
                else:
                    h.setdefault("Cache-Control", "no-cache")
            await send(message)

        refused = self._refuse(scope, Headers(scope=scope))
        state = scope["app"].state if scope.get("app") and path.startswith(("/api/", "/service/")) else None
        if state is None or refused:
            await (refused or self.app)(scope, limited, protected)
            return
        if getattr(state, "restoring", False):
            await JSONResponse({"detail": "Baza tiklanmoqda. Birozdan keyin qayta urinib ko‘ring"}, 503)(scope, limited, protected)
            return
        state.active_api = getattr(state, "active_api", 0) + 1
        try:
            await self.app(scope, limited, protected)
        finally:
            state.active_api -= 1


_INLINE = re.compile(rb"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)


class Panel:
    """Yig'ilgan panel (statik). HTML sahifalar qat'iy CSP bilan beriladi: faqat shu serverdagi va sahifaning o'zida
    bor (xeshi ma'lum) skriptlar ishlaydi — sahifaga begona kod kirib qolsa ham brauzer uni bajarmaydi."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.files = StaticFiles(directory=root, html=True)
        self._csp: dict[tuple[str, float], str] = {}

    def _page(self, path: str) -> Path | None:
        target = (self.root / path.lstrip("/")).resolve()
        if self.root != target and self.root not in target.parents:
            return None
        if target.is_dir():
            target /= "index.html"
        if not target.is_file():
            target = self.root / "404.html"
        return target if target.suffix == ".html" and target.is_file() else None

    def csp(self, path: str) -> str:
        page = self._page(path)
        key = (str(page), page.stat().st_mtime) if page else ("", 0.0)
        if key not in self._csp:
            found = _INLINE.findall(page.read_bytes()) if page else []
            hashes = dict.fromkeys(
                f"'sha256-{base64.b64encode(hashlib.sha256(code).digest()).decode()}'" for code in found
            )
            self._csp[key] = "; ".join(
                (
                    "default-src 'self'",
                    " ".join(("script-src 'self'", *hashes)),
                    "style-src 'self' 'unsafe-inline'",
                    "img-src 'self' data: blob:",
                    "frame-src 'self' blob:",
                    "font-src 'self' data:",
                    "connect-src 'self'",
                    "object-src 'none'",
                    "base-uri 'self'",
                    "form-action 'self'",
                    "frame-ancestors 'none'",
                )
            )
        return self._csp[key]

    async def __call__(self, scope, receive, send):
        path: str = scope["path"]
        if scope["type"] != "http":
            return
        if path in ("/api", "/service") or path.startswith(("/api/", "/service/")):
            await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
            return

        async def with_csp(message):
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                if h.get("content-type", "").startswith("text/html"):
                    h["Content-Security-Policy"] = self.csp(path)
            await send(message)

        await self.files(scope, receive, with_csp)
