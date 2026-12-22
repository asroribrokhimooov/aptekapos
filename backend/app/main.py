import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, OperationalError

from app import backup, notify
from app import bookkeeping as books
from app.config import get_settings
from app.db import engine
from app.guard import Guard, Panel
from app.routers import (
    accounting,
    admin,
    auth,
    bookkeeping,
    business,
    business_brief,
    cash,
    catalog,
    dashboard,
    documents,
    download,
    inventory,
    partners,
    password_reset,
    payroll,
    pos,
    printdoc,
    procurement,
    purchases,
    reports,
    service_reports,
    shifts,
    statutory,
    taxes,
    telegram_auth,
)
from app.routers import (
    backup as backup_router,
)
from app.seed import bootstrap

logging.basicConfig(level=logging.INFO)
# httpx INFO darajasida har so'rov manzilini yozadi — Telegram manzilida bot tokeni bor
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)
log = logging.getLogger("aptekapos")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    fatal, weak = s.problems()
    if fatal and not s.debug:
        raise RuntimeError("Server xavfsiz sozlanmagan (.env): " + "; ".join(fatal))
    for problem in fatal + weak:
        log.warning("Xavfsizlik: %s", problem)
    await bootstrap()
    tasks = [asyncio.create_task(backup.loop()), asyncio.create_task(books.loop())]
    yield
    for task in tasks:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    await notify.close()
    await engine.dispose()


settings = get_settings()
app = FastAPI(
    title="Ubox POS API",
    version="2.4.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.api_docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.api_docs else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,  # kirish faqat sarlavhadagi token bilan — cookie ishlatilmaydi
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Content-Disposition", "Retry-After"],
    max_age=600,
)
app.add_middleware(Guard, allowed_hosts=settings.allowed_hosts, origins=settings.cors_origins)

for r in (
    auth.router,
    telegram_auth.router,
    password_reset.router,
    admin.router,
    backup_router.router,
    documents.router,
    catalog.router,
    partners.router,
    purchases.router,
    inventory.router,
    business.router,
    procurement.router,
    pos.router,
    pos.sales_router,
    shifts.router,
    cash.router,
    payroll.router,
    reports.router,
    statutory.router,
    accounting.router,
    bookkeeping.router,
    taxes.router,
    dashboard.router,
    dashboard.service,
    business_brief.router,
    service_reports.router,
    download.router,
    printdoc.router,
):
    app.include_router(r)


# ---------------------------------------------------------------- Xatolar: ichki tafsilotlar tashqariga chiqmaydi


@app.exception_handler(RequestValidationError)
async def _invalid(_: Request, e: RequestValidationError):
    # Standart javob kiritilgan qiymatni (masalan, parolni) qaytarib yuboradi — faqat joyi va sababi yetarli
    detail = [{"loc": x.get("loc"), "msg": x.get("msg"), "type": x.get("type")} for x in e.errors()]
    return JSONResponse({"detail": jsonable_encoder(detail)}, status_code=422)


@app.exception_handler(OverflowError)
async def _overflow(_: Request, __: OverflowError):
    return JSONResponse({"detail": "Son juda katta"}, status_code=422)


@app.exception_handler(IntegrityError)
async def _conflict(_: Request, e: IntegrityError):
    log.warning("Baza cheklovi: %s", e.orig)
    return JSONResponse(
        {"detail": "Bunday yozuv bor yoki u boshqa ma'lumotga bog'langan. Sahifani yangilab, qayta urinib ko'ring"},
        status_code=409,
    )


@app.exception_handler(OperationalError)
async def _busy(_: Request, e: OperationalError):
    text = str(e.orig).lower()
    if "locked" in text or "busy" in text:
        return JSONResponse(
            {"detail": "Baza band, bir necha soniyadan keyin qayta urinib ko'ring"}, 503, {"Retry-After": "2"}
        )
    log.error("Baza xatosi: %s", e.orig, exc_info=e)
    if "full" in text or "disk" in text:
        return JSONResponse({"detail": "Diskda joy yo'q yoki disk xatosi — ma'lumot saqlanmadi"}, 507)
    return JSONResponse({"detail": "Baza xatosi. Server logini tekshiring"}, 500)


@app.exception_handler(Exception)
async def _unexpected(_: Request, __: Exception):
    # Sababi (traceback) faqat server logida
    return JSONResponse({"detail": "Serverda ichki xatolik. Amal bajarilmadi"}, status_code=500)


@app.get("/health", tags=["system"])
async def health():
    return {"ok": True, "app": "aptekapos"}


# Panel (statik) — hech bir API marshruti mos kelmaganda ishlaydigan "zaxira" ishlovchi sifatida ulanadi.
# Shunday qilib /api/... hech qachon to'silmaydi: noto'g'ri metod — 405, noma'lum /api manzil — JSON 404.
if settings.web_dir and Path(settings.web_dir).is_dir():
    app.router.default = Panel(Path(settings.web_dir))
