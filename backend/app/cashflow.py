"""Kassa, bank va yo‘ldagi pulning umumiy hisobot qoidalari."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.models import CashMovement

INTERNAL = ("encashment", "bank_cash", "settle")
LEGACY_FEE = "Ekvayring komissiyasi (avvalgi o‘tkazma)"


def legacy_fees(start: datetime, end: datetime):
    """Eski bankka topshirishda 5710 dan yalpi, 5110 ga sof summa yozilgan.

    Ikkala satrning farqi 9410 xarajati bo‘lgan. Yangi guruhlarda bank va
    tranzit satrlari teng, komissiya allaqachon alohida xarajat satrida.
    """
    transit, bank = aliased(CashMovement), aliased(CashMovement)
    fee = -transit.amount - func.coalesce(bank.amount, 0)
    return (
        select(
            transit.created_at, transit.method, transit.user_id, transit.note, transit.group_id, fee.label("fee")
        )
        .outerjoin(bank, (bank.group_id == transit.group_id) & (bank.kind == "settle") & (bank.account == "bank"))
        .where(
            transit.kind == "settle", transit.account == "transit", transit.group_id.is_not(None),
            transit.created_at >= start, transit.created_at < end, fee > 0,
        )
    )
