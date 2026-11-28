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
        "autoClose": True,  # chek chop etilgach oyna o'zi yopiladi, kassa yangi sotuvga tayyor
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
        "weeklyReport": True,  # haftalik: o'tgan 7 kun
        "weeklyReportDay": 0,  # 0 — dushanba
        "weeklyReportTime": "09:00",
        "monthlyReport": True,  # oy boshida: o'tgan oy natijasi
        "monthlyReportTime": "09:00",
        "attachExcel": True,  # kunlik hisobotga PDF va Excel fayl
        "onShiftOpen": True,
        "onShiftClose": True,
        "bigReturn": 200_000,
        "onVoid": True,
        "onShiftDiff": True,
        "onLowStock": True,
    },
    "accounting": {
        # Tovar hisobi: 2920 — chakana savdodagi tovarlar (apteka), 2810 — ombordagi tovarlar (ulgurji / ombor)
        "stockAccount": "2920",
        # Oy tugagach o'tgan oy avtomatik yopiladi: asosiy vositalar eskirishi, shubhali qarzlar rezervi
        "autoClose": True,
        # Shuncha kundan beri to'lanmagan nasiya — shubhali qarz (4910 rezerv)
        "doubtfulDays": 90,
        # Kamomad (5910) shuncha kun ichida hal qilinmasa — oy yopilishida xarajatga (9430) o'tkaziladi. 0 — o'tkazilmaydi
        "shortageExpenseDays": 0,
    },
    "telegram": {
        # «Telegram orqali kirish» (OpenID Connect): @BotFather → Bot → Login Widget dagi Client ID va Client Secret.
        # Server .env dagi TELEGRAM_CLIENT_ID / TELEGRAM_CLIENT_SECRET ustun turadi.
        "clientId": "",
        "clientSecret": "",
    },
    "fiscal": {
        # manual — kassir ERA terminalida (PAX A930) uradi va chekdagi QR-ni skanerlaydi; api — ERA·API (bulut)
        "mode": "manual",
        # ERA chekidagi QR-kodni kassada skanerlash shartmi. O'chiq bo'lsa — chek urilgach oyna o'zi yopiladi,
        # sotuvlar «urilmagan» deb navbatda turmaydi (fiskal chekni ERA terminalining o'zi chiqaradi)
        "requireScan": False,
        "deviceModel": "PAX A930 (ERA)",
        # Fiskal modul raqami (chekda "FM ID", UZ bilan boshlanadi). To'ldirilsa — boshqa apparat cheki qabul qilinmaydi
        "fmId": "",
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


CHOICES: dict[tuple[str, str], tuple] = {
    ("tax", "regime"): ("turnover", "vat"),
    ("fiscal", "mode"): ("off", "manual", "api"),
    ("pos", "receiptWidth"): (58, 80),
    ("accounting", "stockAccount"): ("2920", "2810"),
}

# Butun sonli sozlamalarning yuqori chegarasi (berilmagani — 1 trln)
LIMITS: dict[tuple[str, str], int] = {
    ("tax", "vatRate"): 50,
    ("pos", "cashierMaxDiscountPct"): 100,
    ("pos", "returnDays"): 3650,
    ("stock", "expiryWarnDays"): 3650,
    ("stock", "defaultMarkupPct"): 1000,
    ("stock", "priceRound"): 1_000_000,
    ("customers", "overdueDays"): 3650,
    ("notify", "weeklyReportDay"): 6,
    ("accounting", "doubtfulDays"): 3650,
    ("accounting", "shortageExpenseDays"): 3650,
}
SECRETS = ("apiKey", "clientSecret")  # panelga ochiq berilmaydigan kalitlar
MASK = "••••"  # panelga maxfiy kalit o'rnida shu ko'rinadi; qaytib kelsa — "o'zgarmagan"


def _coerce(group: str, key: str, value):
    """Qiymatni standart qiymat turiga keltiradi; noto'g'ri bo'lsa ValueError (sabab bilan)."""
    default = DEFAULTS[group][key]
    try:
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise ValueError
            out = value
        elif isinstance(default, int):
            if isinstance(value, bool) or value in (None, ""):
                raise ValueError
            out = int(round(float(value)))
            if not 0 <= out <= LIMITS.get((group, key), 1_000_000_000_000):
                raise ValueError
        elif isinstance(default, float):
            if isinstance(value, bool) or value in (None, ""):
                raise ValueError
            out = float(value)
            if not 0 <= out <= 100:
                raise ValueError
        else:
            out = "" if value is None else str(value).strip()[:500]
    except (TypeError, ValueError, OverflowError) as e:
        raise ValueError(f"«{key}» qiymati noto'g'ri") from e
    if key.endswith("Time"):
        hh, _, mm = out.partition(":")
        if not (hh.isdigit() and mm.isdigit() and int(hh) < 24 and int(mm) < 60):
            raise ValueError(f"«{key}»: vaqt SS:DD ko'rinishida bo'lsin (masalan 21:00)")
        out = f"{int(hh):02d}:{int(mm):02d}"
    if key == "clientId" and out and not out.isdigit():
        raise ValueError("Client ID — faqat raqamlar (bot ID si)")
    if key == "apiUrl" and out and not out.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        # Kalit (token) ochiq tarmoqda ko'rinib qolmasin
        raise ValueError("Fiskal API manzili https:// bilan boshlansin")
    choices = CHOICES.get((group, key))
    if choices and out not in choices:
        raise ValueError(f"«{key}»: {', '.join(map(str, choices))} dan biri bo'lsin")
    return out


async def patch(session: AsyncSession, group: str, data: dict) -> dict:
    if group not in DEFAULTS:
        raise KeyError(group)
    allowed = DEFAULTS[group].keys()
    row = await session.get(Setting, group)
    current = dict(row.value) if row and isinstance(row.value, dict) else {}
    for k, v in data.items():
        if k in allowed:
            current[k] = _coerce(group, k, v)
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
