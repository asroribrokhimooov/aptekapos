"""Karta va Click/Payme. Chekda kutilgan, bank ko‘chirmasida haqiqiy komissiya."""

from collections import defaultdict
from fractions import Fraction

from sqlalchemy import and_, func, or_, select

from app import store
from app.models import CashMovement, ExpenseCategory, SaleReturn
from app.money import percent, share


def rate_for(cfg: dict, method: str) -> float:
    return cfg["cardFee" if method == "card" else "transferFee"]


def quote(cfg: dict, card: int, transfer: int) -> list[dict]:
    rows = []
    for method, amount in (("card", card), ("transfer", transfer)):
        if amount:
            rate = rate_for(cfg, method)
            row = {"method": method, "rate": rate}
            if cfg.get("feePayer") == "customer":
                # Bank foizni terminalga kiritilgan jami summadan oladi.
                # Butun so‘mda gross − round(gross × rate / 100) = amount.
                pct = Fraction(str(rate)) / 100
                row.update(payer="customer", base=amount)
                amount = share(amount, pct.denominator, pct.denominator - pct.numerator)
            rows.append({**row, "amount": amount, "fee": percent(amount, rate)})
    return rows


def pending(method: str):
    """Oxirgi to‘liq bank o‘tkazmasidan keyingi 5710 yozuvlari."""
    m = CashMovement
    last = (
        select(func.coalesce(func.max(m.id), 0))
        .where(m.account == "transit", m.method == method, or_(m.kind == "settle", m.ref_type == "acquiring"))
        .correlate(None)
        .scalar_subquery()
    )
    return and_(m.account == "transit", m.method == method, m.id > last)


async def pending_fee(session, method: str) -> int:
    """Har tushumni o‘z stavkasida va butun so‘mda hisoblaymiz.

    Qaytarilgan qism avvalo o‘z cheki summasidan ayiriladi. Boshqa usulda yoki
    avvalgi o‘tkazmadan keyin qaytarilgan pul avvalgi ochiq tushumlardan olinadi.
    """
    m = CashMovement
    rows = await session.execute(
        select(m.ref_type, m.ref_id, m.amount, m.acquiring_rate, SaleReturn.sale_id)
        .outerjoin(SaleReturn, and_(m.ref_type == "return", SaleReturn.id == m.ref_id))
        .where(pending(method))
        .order_by(m.id)
    )
    refunds: dict[int | None, int] = defaultdict(int)
    receipts = []
    for ref, ref_id, amount, rate, sale_id in rows:
        if amount < 0:
            refunds[sale_id] -= amount
        else:
            receipts.append((ref, ref_id, amount, rate))
    amounts = []
    for ref, ref_id, amount, rate in receipts:
        if ref == "sale" and ref_id in refunds:
            used = min(amount, refunds[ref_id])
            refunds[ref_id] -= used
            amount -= used
        amounts.append((amount, rate))
    other = sum(refunds.values())
    fee = legacy = 0
    for amount, rate in amounts:
        used = min(amount, other)
        amount -= used
        other -= used
        if rate is None:
            legacy += amount
        else:
            fee += percent(amount, rate)
    if legacy:
        # Yangilanishdan oldingi ochiq summa uchun eski qoida saqlanadi.
        fee += percent(legacy, rate_for(await store.get(session, "acquiring"), method))
    return fee


async def category_id(session) -> int:
    """Foydalanuvchining boshqa hisobga bog‘langan toifasini o‘zgartirmaymiz."""
    base = "Ekvayring komissiyasi"
    names = dict((await session.execute(
        select(ExpenseCategory.name, ExpenseCategory.account).where(ExpenseCategory.name.startswith(base))
    )).all())
    name = base
    n = 0
    while name in names and names[name] != "9410":
        n += 1
        name = f"{base} (9410)" if n == 1 else f"{base} (9410) {n}"
    if name in names:
        return await session.scalar(select(ExpenseCategory.id).where(ExpenseCategory.name == name))
    cat = ExpenseCategory(name=name, account="9410")
    session.add(cat)
    await session.flush()
    return cat.id
