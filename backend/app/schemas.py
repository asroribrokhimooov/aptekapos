"""Umumiy sxema bazasi va davr (sana oralig'i) yordamchilari."""

from datetime import date, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.db import today


class In(BaseModel):
    """Kiruvchi ma'lumot: camelCase ham, snake_case ham qabul qilinadi."""

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="ignore", str_strip_whitespace=True
    )


def iso(v: datetime | date | None) -> str | None:
    return v.isoformat() if v else None


def period(
    date_from: date | None, date_to: date | None, default_days: int = 30
) -> tuple[datetime, datetime, date, date]:
    """[boshlanish, tugash) — datetime chegaralari va kiritilgan sanalar."""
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
    end = datetime(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return start, end
