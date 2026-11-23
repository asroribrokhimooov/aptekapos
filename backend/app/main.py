import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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
    return {"ok": True}
