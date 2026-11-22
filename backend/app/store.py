"""Apteka sozlamalari: kalit-qiymat jadvali + standart qiymatlar. Har bir guruh — bitta yozuv."""

import copy

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Counter, Setting

DEFAULTS: dict[str, dict] = {
    "pharmacy": {
        "name": "Veterinariya aptekasi",
        "legalName": "",
        "inn": "",
        "address": "",
        "phone": "",
        "receiptHeader": "Xaridingiz uchun rahmat!",
        "receiptFooter": "Dorini veterinar maslahatisiz ishlatmang.",
    },
    "tax": {
        # turnover — aylanmadan olinadigan soliq; vat — QQS + foyda solig'i (umumbelgilangan tartib)
        "regime": "turnover",
        "turnoverRate": 4.0,
        "vatRate": 12,
        "profitRate": 15.0,
        "pitRate": 12.0,  # JShDS
        "socialRate": 12.0,  # ijtimoiy soliq (ish beruvchi)
    },
    "pos": {
        "allowPriceEdit": False,
        "cashierMaxDiscountPct": 5,
        "markingRequired": False,
        "receiptWidth": 80,
        "autoPrint": True,
        "returnDays": 14,
    },
    "stock": {
        "expiryWarnDays": 60,
        "defaultMarkupPct": 25,
        "priceRound": 100,
    },
    "customers": {
        "defaultCreditLimit": 0,
        "overdueDays": 30,
    },
    "notify": {
        "dailyReport": True,
        "dailyReportTime": "21:00",
        "morningReport": True,  # ertalab: kechagi natija, muddat, kam qolgan, qarzlar
        "morningReportTime": "09:00",
        "weeklyReport": True,  # haftalik: o'tgan 7 kun, top tovarlar, talab
        "weeklyReportDay": 0,  # 0 — dushanba
        "weeklyReportTime": "09:00",
        "monthlyReport": True,  # oy boshida: o'tgan oy natijasi
        "monthlyReportTime": "09:00",
        "attachExcel": True,  # kunlik hisobotga Excel fayl
        "onShiftOpen": True,
        "onShiftClose": True,
        "bigReturn": 200_000,
        "onVoid": True,
        "onShiftDiff": True,
        "onLowStock": True,
    },
    "fiscal": {
        # manual — kassir chekni fiskal apparatda alohida uradi; api — integratsiya (apparat modeli aniqlangach)
        "mode": "manual",
        "deviceModel": "",
        "apiUrl": "",
        "apiKey": "",
    },
}


async def get(session: AsyncSession, group: str) -> dict:
    row = await session.get(Setting, group)
    value = copy.deepcopy(DEFAULTS.get(group, {}))
    if row and isinstance(row.value, dict):
        value.update(row.value)
    return value


async def get_all(session: AsyncSession) -> dict:
    return {g: await get(session, g) for g in DEFAULTS}


async def patch(session: AsyncSession, group: str, data: dict) -> dict:
    if group not in DEFAULTS:
        raise KeyError(group)
    allowed = DEFAULTS[group].keys()
    row = await session.get(Setting, group)
    current = dict(row.value) if row and isinstance(row.value, dict) else {}
    for k, v in data.items():
        if k in allowed:
            current[k] = v
    if row:
        row.value = current
    else:
        session.add(Setting(key=group, value=current))
    return await get(session, group) | current


async def next_number(session: AsyncSession, key: str, prefix: str = "", width: int = 6) -> str:
    row = await session.get(Counter, key, with_for_update=True)
    if row is None:
        row = Counter(key=key, value=0)
        session.add(row)
    row.value += 1
    await session.flush()
    return f"{prefix}{row.value:0{width}d}"


async def next_int(session: AsyncSession, key: str) -> int:
    row = await session.get(Counter, key, with_for_update=True)
    if row is None:
        row = Counter(key=key, value=0)
        session.add(row)
    row.value += 1
    await session.flush()
    return row.value
