"""Jurnal (audit). `record()` faqat sessiyaga qo'shadi — endpoint o'z commit'i bilan birga saqlaydi."""

from ipaddress import ip_address

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import AuditLog, User

SECRET_KEYS = {"password", "newPassword", "currentPassword", "pin", "approvePin", "apiKey"}

ACTION_LABELS = {
    "plan.demand": "Qondirilmagan talab qayd etildi",
    "plan.cash": "Pul rejasi yangilandi",
    "plan.quote": "Yetkazib beruvchi taklifi yangilandi",
    "plan.order": "Xarid buyurtmasi yangilandi",
    "auth.login": "Tizimga kirdi",
    "auth.pin": "PIN bilan kirdi",
    "auth.telegram": "Telegram orqali kirdi",
    "profile.telegram": "Telegram akkauntini biriktirdi",
    "accounting.shortage": "Kamomad bo'yicha qaror qabul qildi",
    "accounting.asset": "Asosiy vositani qabul qildi",
    "accounting.asset_dispose": "Asosiy vositani hisobdan chiqardi",
    "accounting.material": "Material / inventar sarfini yozdi",
    "accounting.bad_debt": "Umidsiz qarzni hisobdan chiqardi",
    "accounting.close": "Oyni yopdi (buxgalteriya)",
    "profile.username": "O'z loginini almashtirdi",
    "profile.reset": "Ega parolini server sozlamasidan tikladi (ADMIN_RESET)",
    "sale.create": "Sotuv",
    "pos.held-delete": "Kechiktirilgan chekni o'chirdi",
    "accounting.reopen": "Yopilgan oyni qayta ochdi",
    "profile.logout-others": "Boshqa qurilmalardagi sessiyalarni yopdi",
    "sale.return": "Qaytarish",
    "sale.void": "Chekni bekor qildi",
    "sale.price_override": "Narxni o'zgartirib sotdi",
    "sale.fiscal": "Fiskal chekni biriktirdi",
    "return.fiscal": "Qaytarish fiskal chekini biriktirdi",
    "shift.open": "Smena ochdi",
    "shift.close": "Smena yopdi",
    "shift.difference": "Smena farqini hisobga o'tkazdi",
    "shift.recount": "Smenada sanalgan naqdni tuzatdi",
    "product.image": "Tovar rasmini oʻzgartirdi",
    "product.create": "Tovar qo'shdi",
    "product.update": "Tovarni o'zgartirdi",
    "product.import": "Tovarlarni import qildi",
    "product.delete": "Tovarni o'chirdi / arxivladi",
    "category.create": "Kategoriya qo'shdi",
    "category.update": "Kategoriyani o'zgartirdi",
    "category.delete": "Kategoriyani o'chirdi",
    "stock.receive": "Omborga tovar qo'shdi",
    "stock.adjust": "Qoldiqni o'zgartirdi",
    "purchase.create": "Kirim hujjati yaratdi",
    "purchase.update": "Kirim qoralamasini o'zgartirdi",
    "purchase.delete": "Kirim hujjatini o'chirdi",
    "count.create": "Inventarizatsiya boshladi",
    "count.cancel": "Inventarizatsiyani bekor qildi",
    "count.add": "Inventarizatsiyaga tovar qo'shdi",
    "customer.create": "Mijoz qo'shdi",
    "customer.update": "Mijozni o'zgartirdi",
    "supplier.create": "Yetkazib beruvchi qo'shdi",
    "supplier.update": "Yetkazib beruvchini o'zgartirdi",
    "payroll.create": "Ish haqi vedomosti yaratdi",
    "payroll.update": "Ish haqi vedomostini o'zgartirdi",
    "payroll.delete": "Ish haqi vedomostini o'chirdi",
    "employee.create": "Ish haqi xodimini qo'shdi",
    "employee.update": "Ish haqi xodimini o'zgartirdi",
    "purchase.post": "Kirimni o'tkazdi",
    "purchase.cancel": "Kirimni bekor qildi",
    "writeoff.create": "Hisobdan chiqardi",
    "count.save": "Inventarizatsiya sanog‘ini saqladi",
    "count.close": "Inventarizatsiyani yopdi",
    "cash.operation": "Pul operatsiyasi",
    "cash.category": "Xarajat turini o'zgartirdi",
    "payroll.post": "Ish haqini hisobladi",
    "tax.accrue": "Soliqni hisobladi",
    "staff.create": "Xodim qo'shdi",
    "staff.update": "Xodimni o'zgartirdi",
    "settings.update": "Sozlamalarni o'zgartirdi",
    "settings.backup": "Zaxira nusxa oldi",
    "backup.create": "Mahalliy zaxira nusxasi yaratildi",
    "backup.export": "Ma'lumotlarni yuklab oldi (zaxira)",
    "backup.restore": "Zaxira nusxadan tikladi",
    "document.create": "Hujjat yukladi",
    "document.update": "Hujjatni o'zgartirdi",
    "document.delete": "Hujjatni o'chirdi",
    "document.pack": "Barcha hujjatlarni yuklab oldi",
    "statutory.download": "Buxgalteriya hisobotini yuklab oldi",
    "profile.password": "Parolini almashtirdi",
    "profile.pin": "PIN kodini almashtirdi",
    "profile.setup": "Login va parolini yaratdi (Telegram orqali birinchi kirish)",
    "auth.reset": "Parolni Telegram bot orqali tikladi",
}


def _clean(details: dict | None) -> dict | None:
    if not details:
        return None
    return {k: v for k, v in details.items() if k not in SECRET_KEYS}


def client_ip(request: Request | None) -> str | None:
    """Ulanishning haqiqiy manzili. X-Forwarded-For ga ishonilmaydi: uni istalgan odam o'zi yozib yuborishi mumkin.

    Server ishonchli proksi ortida bo'lsa, manzil CLIENT_IP_HEADER da ko'rsatilgan sarlavhadan olinadi.
    """
    if request is None or request.client is None:
        return None
    if header := get_settings().client_ip_header:
        try:
            return str(ip_address(request.headers.get(header, "").strip()))
        except ValueError:
            pass  # sarlavha yo'q yoki buzilgan — ulanish manzili
    return request.client.host[:64]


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
            actor=((user.full_name or user.username) if user else "tizim")[:60],
            action=action,
            target=str(target)[:120] if target is not None else None,
            details=_clean(details),
            ip=client_ip(request),
        )
    )
