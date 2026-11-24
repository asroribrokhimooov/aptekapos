"""Umumiy sxema bazasi va davr (sana oralig'i) yordamchilari."""

from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.db import today

# Chegaralar: bitta summa 1 trln so'mgacha, bir birlik narxi 10 mlrd so'mgacha — hisob 64 bitli songa doim sig'adi
MAX_MONEY = 1_000_000_000_000
MAX_PRICE = 10_000_000_000
MAX_QTY = 1_000_000
MAX_LINES = 500
MIN_DATE, MAX_DATE = date(2000, 1, 1), date(2100, 12, 31)

Id = Annotated[int, Field(gt=0, le=2**53)]
Money = Annotated[int, Field(ge=0, le=MAX_MONEY)]
Price = Annotated[int, Field(ge=0, le=MAX_PRICE)]
Qty = Annotated[int, Field(gt=0, le=MAX_QTY)]
BaseQty = Annotated[int, Field(gt=0, le=100_000_000)]  # asosiy birlikda (ml, g, tabletka)
Phone = Annotated[str, Field(max_length=40)]
Note = Annotated[str, Field(max_length=2000)]
PayMethod = Literal["cash", "card", "transfer", "bank"]
Day = Annotated[date, Field(ge=MIN_DATE, le=MAX_DATE)]


class In(BaseModel):
    """Kiruvchi ma'lumot: camelCase ham, snake_case ham qabul qilinadi."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="ignore",
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )


def iso(v: datetime | date | None) -> str | None:
    return v.isoformat() if v else None


def check_day(*days: date | None) -> None:
    for d in days:
        if d is not None and not MIN_DATE <= d <= MAX_DATE:
            raise HTTPException(422, "Sana 2000–2100 yillar oralig'ida bo'lsin")


def period(
    date_from: date | None, date_to: date | None, default_days: int = 30
) -> tuple[datetime, datetime, date, date]:
    """[boshlanish, tugash) — datetime chegaralari va kiritilgan sanalar."""
    check_day(date_from, date_to)
    end = date_to or today()
    start = date_from or (end - timedelta(days=default_days - 1))
    if start > end:
        raise HTTPException(422, "Boshlanish sanasi tugash sanasidan keyin bo'lishi mumkin emas")
    if (end - start).days > 3660:
        raise HTTPException(422, "Davr juda uzun")
    return (
        datetime.combine(start, datetime.min.time()),
        datetime.combine(end + timedelta(days=1), datetime.min.time()),
        start,
        end,
    )


def month_bounds(p: str) -> tuple[datetime, datetime]:
    try:
        y, m = (int(x) for x in p.split("-"))
        start = datetime(y, m, 1)
    except (ValueError, TypeError) as e:
        raise HTTPException(422, "Davr YYYY-MM ko'rinishida bo'lishi kerak") from e
    check_day(start.date())
    end = datetime(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return start, end
