"""Butun so‘mda hisoblash. Oraliq natijalar suzuvchi nuqtaga o‘tkazilmaydi."""

from decimal import Decimal
from fractions import Fraction


def share(total: int, part: int, whole: int) -> int:
    """Jamlangan ulush. Yarim so‘m yuqoriga yaxlitlanadi."""
    return (2 * total * part + whole) // (2 * whole) if whole else 0


def percent(amount: int, pct: float) -> int:
    rate = Fraction(str(pct))
    return share(amount, rate.numerator, 100 * rate.denominator)


def gross_dividend(net: int, rate: float) -> int:
    pct = Decimal(str(rate))
    if not 0 <= pct < 100:
        raise ValueError("Dividend solig‘i 100% dan kichik bo‘lishi kerak")
    n, d = pct.as_integer_ratio()
    return share(net, 100 * d, 100 * d - n)


def margin(profit: int, revenue: int) -> float:
    return round(profit * 100 / revenue, 1) if revenue else 0.0
