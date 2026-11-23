import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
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
    inventory,
    partners,
    payroll,
    pos,
    purchases,
    reports,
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
):
    app.include_router(r)


@app.get("/health", tags=["system"])
async def health():
    return {"ok": True, "app": "aptekapos"}


# Panel (statik) — API marshrutlaridan keyin ulanadi, shuning uchun /api/... ni hech qachon to'sib qo'ymaydi
if settings.web_dir and Path(settings.web_dir).is_dir():

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    async def api_not_found(rest: str):
        raise HTTPException(404, "Not Found")

    app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
