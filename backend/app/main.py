import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import backup, notify
from app.config import get_settings
from app.routers import (
    accounting,
    admin,
    auth,
    cash,
    catalog,
    dashboard,
    download,
    inventory,
    partners,
    payroll,
    pos,
    purchases,
    reports,
    service_reports,
    shifts,
    taxes,
)
from app.seed import bootstrap

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    if not s.debug and ("dev-" in s.secret_key or s.admin_password == "apteka-admin" or "dev-" in s.service_token):
        raise RuntimeError("Production rejimida SECRET_KEY, ADMIN_PASSWORD va SERVICE_TOKEN almashtirilishi shart")
    await bootstrap()
    task = asyncio.create_task(backup.loop())
    yield
    task.cancel()
    await notify.close()


settings = get_settings()
app = FastAPI(title="AptekaPOS API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

for r in (
    auth.router,
    admin.router,
    catalog.router,
    partners.router,
    purchases.router,
    inventory.router,
    pos.router,
    pos.sales_router,
    shifts.router,
    cash.router,
    payroll.router,
    reports.router,
    accounting.router,
    taxes.router,
    dashboard.router,
    dashboard.service,
    service_reports.router,
    download.router,
):
    app.include_router(r)


@app.get("/health", tags=["system"])
async def health():
    return {"ok": True, "app": "aptekapos"}


# Panel (statik) — hech bir API marshruti mos kelmaganda ishlaydigan "zaxira" ishlovchi sifatida ulanadi.
# Shunday qilib /api/... hech qachon to'silmaydi: noto'g'ri metod — 405, noma'lum /api manzil — JSON 404.
if settings.web_dir and Path(settings.web_dir).is_dir():
    _web = StaticFiles(directory=settings.web_dir, html=True)

    async def _web_fallback(scope, receive, send):
        path = scope["path"]
        if scope["type"] == "http" and (path == "/api" or path.startswith("/api/")):
            await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
            return
        await _web(scope, receive, send)

    app.router.default = _web_fallback
