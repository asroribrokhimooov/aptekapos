"""Jurnal (audit). `record()` faqat sessiyaga qo'shadi — endpoint o'z commit'i bilan birga saqlaydi."""

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, User

SECRET_KEYS = {"password", "newPassword", "currentPassword", "pin", "approvePin", "apiKey"}

ACTION_LABELS = {
    "auth.login": "Tizimga kirdi",
    "auth.pin": "PIN bilan kirdi",
    "sale.create": "Sotuv",
    "sale.return": "Qaytarish",
    "sale.void": "Chekni bekor qildi",
    "sale.price_override": "Narxni o'zgartirib sotdi",
    "sale.fiscal": "Fiskal chekni biriktirdi",
    "return.fiscal": "Qaytarish fiskal chekini biriktirdi",
    "shift.open": "Smena ochdi",
    "shift.close": "Smena yopdi",
    "product.create": "Tovar qo'shdi",
    "product.update": "Tovarni o'zgartirdi",
    "product.import": "Tovarlarni import qildi",
    "product.delete": "Tovarni o'chirdi",
    "stock.receive": "Omborga tovar qo'shdi",
    "stock.adjust": "Qoldiqni o'zgartirdi",
    "purchase.create": "Kirim hujjati yaratdi",
    "purchase.delete": "Kirim hujjatini o'chirdi",
    "count.create": "Inventarizatsiya boshladi",
    "customer.create": "Mijoz qo'shdi",
    "customer.update": "Mijozni o'zgartirdi",
    "supplier.create": "Yetkazib beruvchi qo'shdi",
    "supplier.update": "Yetkazib beruvchini o'zgartirdi",
    "payroll.create": "Ish haqi vedomosti yaratdi",
    "purchase.post": "Kirimni o'tkazdi",
    "purchase.cancel": "Kirimni bekor qildi",
    "writeoff.create": "Hisobdan chiqardi",
    "count.close": "Inventarizatsiyani yopdi",
    "cash.operation": "Pul operatsiyasi",
    "payroll.post": "Ish haqini hisobladi",
    "tax.accrue": "Soliqni hisobladi",
    "staff.create": "Xodim qo'shdi",
    "staff.update": "Xodimni o'zgartirdi",
    "settings.update": "Sozlamalarni o'zgartirdi",
}


def _clean(details: dict | None) -> dict | None:
    if not details:
        return None
    return {k: v for k, v in details.items() if k not in SECRET_KEYS}


def client_ip(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host


def record(
    session: AsyncSession,
    request: Request | None,
    action: str,
    target: str | None = None,
    details: dict | None = None,
    *,
    user: User | None = None,
) -> None:
    state = getattr(request, "state", None)
    user = user or getattr(state, "user", None)
    session.add(
        AuditLog(
            user_id=user.id if user else None,
            actor=(user.full_name or user.username) if user else "tizim",
            action=action,
            target=str(target)[:120] if target is not None else None,
            details=_clean(details),
            ip=client_ip(request),
        )
    )
