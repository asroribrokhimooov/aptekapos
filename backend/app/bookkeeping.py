"""Buxgalter ishini avtomatlashtirish: buxgalter tavsiyasidagi hisoblar bo'yicha operatsiyalar va oy yopilishi.

* Yetkazib beruvchi: qarzimizdan ortiq to'lov — bo'nak (Dt 4310); keyingi kirimda bo'nak avtomatik yopiladi.
* Xodim: avans (Dt 4210) ish haqi hisoblanganda avtomatik ushlanadi (Dt 6710 — Kt 4210); qarz / kamomad — 4710.
* Kamomad: inventarizatsiya, kassa kamomadi, singan/yo'qolgan tovar avval 5910 ga tushadi, keyin aybdorga (4710),
  boshqa shaxsga (4860) yoki xarajatga (9430) o'tkaziladi — yo'qotish hech qachon "izsiz" xarajat bo'lib ketmaydi.
* Asosiy vositalar (01xx): har oy to'g'ri chiziqli eskirish (Dt 9420 — Kt 0200), chiqarishda qoldiq qiymat 9430 ga.
* Shubhali qarzlar: muddati o'tgan nasiya bo'yicha rezerv (Dt 9430 — Kt 4910), to'lansa rezerv qaytadi (Kt 9390).
* Materiallar va inventar (1010/1080): sotib olish va sarflash.
* Oy yopilishi: yuqoridagi oy oxiri provodkalari bir marta, o'tgan oy uchun avtomatik (`auto_close`).
"""

import logging
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import ledger, store
from app.config import get_settings
from app.db import now, today
from app.ledger import ACCOUNTS, GROUPS
from app.models import (
    AssetDepreciation,
    Customer,
    Employee,
    FixedAsset,
    JournalEntry,
    JournalLine,
    PeriodClose,
    Setting,
    Shortage,
    Supplier,
    User,
)

log = logging.getLogger("aptekapos")

SHORTAGE_SOURCES = {
    "count": "Inventarizatsiya kamomadi",
    "shift": "Kassa kamomadi",
    "writeoff": "Singan / yo'qolgan tovar",
    "adjust": "Qoldiq tuzatishdagi kamomad",
    "manual": "Kamomad",
}
RESOLVE_KINDS = {
    "employee": "Aybdor xodimga (4710)",
    "third": "Boshqa shaxs / yetkazib beruvchiga (4860)",
    "expense": "Xarajatga (9430)",
}


# ---------------------------------------------------------------- yordamchilar


def month_bounds(period: str) -> tuple[datetime, datetime]:
    y, m = (int(x) for x in period.split("-"))
    start = datetime(y, m, 1)
    end = datetime(y + (m == 12), m % 12 + 1, 1)
    return start, end


def month_end(period: str) -> datetime:
    """Oy oxiri provodkalari sanasi: oyning oxirgi soniyasi (hisobotlarda shu oyga tushadi)."""
    return month_bounds(period)[1] - timedelta(seconds=1)


def period_of(d: date | datetime) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def prev_period(period: str) -> str:
    y, m = (int(x) for x in period.split("-"))
    return f"{y - (m == 1):04d}-{(m - 2) % 12 + 1:02d}"


def valid_period(period: str) -> str:
    try:
        y, m = (int(x) for x in period.split("-"))
        if not (2000 <= y <= 2100 and 1 <= m <= 12):
            raise ValueError
    except ValueError as e:
        raise HTTPException(422, "Davr YYYY-MM ko'rinishida bo'lsin") from e
    return f"{y:04d}-{m:02d}"


async def balances(session: AsyncSession, end: datetime | None = None, codes=None) -> dict[str, int]:
    """Hisoblar qoldig'i (debet − kredit) `end` gacha."""
    stmt = select(JournalLine.account, func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0)).join(
        JournalEntry
    )
    if end is not None:
        stmt = stmt.where(JournalEntry.date < end)
    if codes:
        stmt = stmt.where(JournalLine.account.in_(list(codes)))
    rows = await session.execute(stmt.group_by(JournalLine.account))
    return {a: int(v) for a, v in rows.all()}


# ---------------------------------------------------------------- yetkazib beruvchilar: qarz va bo'nak (6010 / 4310)


def supplier_increase(supplier: Supplier, amount: int) -> list[tuple[str, int, int]]:
    """Bizning qarzimiz `amount` ga oshadi (kirim): avval berilgan bo'nak yopiladi (Kt 4310), qolgani Kt 6010."""
    prepaid = max(0, -supplier.debt)
    offset = min(amount, prepaid)
    supplier.debt += amount
    return [("4310", 0, offset), ("6010", 0, amount - offset)]


def supplier_decrease(supplier: Supplier, amount: int) -> list[tuple[str, int, int]]:
    """Qarzimiz `amount` ga kamayadi (to'lov, qaytarish): avval qarz yopiladi (Dt 6010), ortig'i bo'nak (Dt 4310)."""
    owed = max(0, supplier.debt)
    pay = min(amount, owed)
    supplier.debt -= amount
    return [("6010", pay, 0), ("4310", amount - pay, 0)]


# ---------------------------------------------------------------- kamomad (5910)


async def add_shortage(
    session: AsyncSession, source: str, ref_id: int | None, amount: int, description: str, user_id: int | None
) -> Shortage | None:
    """Provodka (Dt 5910) chaqiruvchida yoziladi — bu yerda faqat hal qilinadigan yozuv ochiladi."""
    if amount <= 0:
        return None
    s = Shortage(
        source=source, ref_id=ref_id, amount=amount, description=description[:300], user_id=user_id, resolutions=[]
    )
    session.add(s)
    await session.flush()
    return s


async def resolve_shortage(
    session: AsyncSession,
    s: Shortage,
    kind: str,
    amount: int,
    user: User | None,
    *,
    employee_id: int | None = None,
    party: str = "",
    note: str = "",
    date: datetime | None = None,
) -> Shortage:
    if s.status != "open":
        raise HTTPException(409, "Bu kamomad allaqachon hal qilingan")
    if kind not in RESOLVE_KINDS:
        raise HTTPException(422, "Qaror turi noto'g'ri")
    left = s.amount - s.resolved
    if amount <= 0 or amount > left:
        raise HTTPException(422, f"Summa 1 dan {left:,} so'mgacha bo'lsin".replace(",", " "))
    who = ""
    if kind == "employee":
        if not get_settings().payroll_enabled:
            raise HTTPException(422, "Xodim bo‘yicha hisob o‘chirilgan. Shaxs yoki xarajatni tanlang")
        emp = await session.get(Employee, employee_id) if employee_id else None
        if not emp:
            raise HTTPException(422, "Aybdor xodimni tanlang")
        emp.owed += amount
        who = emp.full_name
        debit = "4710"
    elif kind == "third":
        who = (party or "").strip()
        if len(who) < 2:
            raise HTTPException(422, "Kimdan undirilishini yozing (yetkazib beruvchi, transport, shaxs)")
        debit = "4860"
    else:
        debit = "9430"
    label = f"Kamomad №{s.id}: {RESOLVE_KINDS[kind].split(' (')[0].lower()}{(' — ' + who) if who else ''}"
    entry = await ledger.post(
        session,
        "shortage",
        s.id,
        f"{label}. {note}".strip(". "),
        [(debit, amount, 0), ("5910", 0, amount)],
        user_id=user.id if user else None,
        date=date,
    )
    s.resolved += amount
    s.resolutions = [
        *(s.resolutions or []),
        {
            "date": (date or now()).isoformat(),
            "kind": kind,
            "amount": amount,
            "employeeId": employee_id if kind == "employee" else None,
            "party": who,
            "note": note[:200],
            "entryId": entry.id if entry else None,
            "user": (user.full_name or user.username) if user else "tizim",
        },
    ]
    if s.resolved >= s.amount:
        s.status = "closed"
    return s


# ---------------------------------------------------------------- asosiy vositalar (01xx / 0200)


def monthly_depreciation(a: FixedAsset) -> int:
    base = max(0, a.cost - a.salvage)
    return round(base / a.life_months) if a.life_months > 0 else base


def depreciation_for(a: FixedAsset, period: str) -> int:
    """Shu oy uchun eskirish: qabul qilingan oydan keyingi oydan boshlanadi (BHMS 5), qoldiq qiymatdan oshmaydi."""
    if a.status != "active":
        return 0
    start, _ = month_bounds(period)
    first = month_bounds(period_of(a.acquired_at))[1]  # keyingi oyning 1-kuni
    if start < first:
        return 0
    left = max(0, a.cost - a.salvage - a.accumulated)
    return min(monthly_depreciation(a), left)


async def depreciate(session: AsyncSession, period: str, user_id: int | None) -> int:
    done = set(await session.scalars(select(AssetDepreciation.asset_id).where(AssetDepreciation.period == period)))
    assets = list(await session.scalars(select(FixedAsset).where(FixedAsset.status == "active")))
    per_account: dict[str, int] = {}
    rows: list[tuple[FixedAsset, int]] = []
    for a in assets:
        if a.id in done:
            continue
        amount = depreciation_for(a, period)
        if amount <= 0:
            continue
        rows.append((a, amount))
        per_account[a.expense_account] = per_account.get(a.expense_account, 0) + amount
    total = sum(per_account.values())
    if not total:
        return 0
    entry = await ledger.post(
        session,
        "depreciation",
        None,
        f"Asosiy vositalar eskirishi {period} ({len(rows)} ta)",
        [*((acc, v, 0) for acc, v in per_account.items()), ("0200", 0, total)],
        user_id=user_id,
        date=month_end(period),
    )
    for a, amount in rows:
        a.accumulated += amount
        session.add(
            AssetDepreciation(asset_id=a.id, period=period, amount=amount, entry_id=entry.id if entry else None)
        )
    return total


async def dispose_asset(session: AsyncSession, a: FixedAsset, user: User, *, price: int = 0, method: str = "cash",
                        note: str = "") -> int:  # fmt: skip
    """Hisobdan chiqarish (BHMS 5) — 9210 «Asosiy vositalarning chiqib ketishi» oraliq hisobi orqali:
    1) Dt 9210 — Kt 01xx (boshlang'ich qiymat); Dt 0200 — Kt 9210 (eskirgan qismi);
    2) sotilsa: Dt 5010/5110 — Kt 9210 (tushum);
    3) natija: foyda — Dt 9210 — Kt 9310, zarar — Dt 9430 — Kt 9210. Qaytadi: qoldiq qiymat."""
    if a.status != "active":
        raise HTTPException(409, "Bu vosita allaqachon hisobdan chiqarilgan")
    residual = a.cost - a.accumulated
    title = f"{a.name}. {note}".strip(". ")
    await ledger.post(session, "asset", a.id, f"Asosiy vosita chiqib ketdi (boshlang'ich qiymat): {title}",
                      [("9210", a.cost, 0), (a.account, 0, a.cost)], user_id=user.id)  # fmt: skip
    await ledger.post(session, "asset", a.id, f"Chiqib ketgan vositaning eskirishi: {a.name}",
                      [("0200", a.accumulated, 0), ("9210", 0, a.accumulated)], user_id=user.id)  # fmt: skip
    if price > 0:
        from app import ops

        ops.cash_move(session, method=method, amount=price, kind="asset_sale", user_id=user.id, ref_type="asset",
                      ref_id=a.id, note=f"Sotildi: {a.name}")  # fmt: skip
        await ledger.post(
            session, "asset", a.id, f"Asosiy vosita sotildi: {a.name}",
            [(ledger.money_account(method), price, 0), ("9210", 0, price)], user_id=user.id,
        )  # fmt: skip
    result = price - residual
    if result > 0:
        await ledger.post(session, "asset", a.id, f"Asosiy vosita chiqib ketishidan foyda: {a.name}",
                          [("9210", result, 0), ("9310", 0, result)], user_id=user.id)  # fmt: skip
    elif result < 0:
        await ledger.post(session, "asset", a.id, f"Asosiy vosita chiqib ketishidan zarar: {a.name}",
                          [("9430", -result, 0), ("9210", 0, -result)], user_id=user.id)  # fmt: skip
    a.status, a.disposed_at = "disposed", today()
    return residual


# ---------------------------------------------------------------- shubhali qarzlar (4910)


AGING_BUCKETS: tuple[tuple[str, int, int | None], ...] = (
    ("0–30", 0, 30),
    ("31–60", 31, 60),
    ("61–90", 61, 90),
    ("90+", 91, None),
)


async def aging(session: AsyncSession, on: date) -> list[dict]:
    """Mijozlar qarzining hujjatlar bo'yicha yoshi (FIFO): to'lov va qaytarishlar eng eski qarzni yopadi, shuning
    uchun qolgan qarz — eng oxirgi nasiya cheklaridan iborat. Cheklar yetmasa, qolgani — boshlang'ich qarz."""
    from collections import defaultdict

    from app.models import Sale

    customers = list(await session.scalars(select(Customer).where(Customer.debt > 0).order_by(Customer.name)))
    if not customers:
        return []
    rows = (
        await session.execute(
            select(Sale.customer_id, Sale.number, Sale.created_at, Sale.paid_credit)
            .where(Sale.customer_id.in_([c.id for c in customers]), Sale.paid_credit > 0, Sale.status != "void")
            .order_by(Sale.created_at.desc(), Sale.id.desc())
        )
    ).all()
    docs: dict[int, list[tuple[date, int, str]]] = defaultdict(list)
    for cid, number, at, credit in rows:
        docs[cid].append((at.date(), int(credit), number))
    out = []
    for c in customers:
        left, parts = c.debt, []
        for day, amount, number in docs.get(c.id, []):
            if left <= 0:
                break
            take = min(amount, left)
            parts.append({"date": day, "amount": take, "doc": number})
            left -= take
        if left > 0:
            parts.append({"date": c.debt_since or c.created_at.date(), "amount": left, "doc": "Boshlang'ich qarz"})
        buckets = [0] * len(AGING_BUCKETS)
        for p in parts:
            p["days"] = max(0, (on - p["date"]).days)
            i = next(i for i, (_, lo, hi) in enumerate(AGING_BUCKETS) if hi is None or p["days"] <= hi)
            buckets[i] += p["amount"]
        out.append({"customer": c, "debt": c.debt, "parts": parts, "buckets": buckets})
    return out


async def doubtful_target(session: AsyncSession, on: date, days: int) -> tuple[int, list[Customer]]:
    """Rezerv bazasi: har bir nasiya hujjatining yoshi bo'yicha — `days` kundan eskirgan qismlar (BHMS 21, 4910)."""
    total, rows = 0, []
    for row in await aging(session, on):
        old = sum(p["amount"] for p in row["parts"] if p["days"] >= days)
        if old:
            total += old
            row["customer"].overdue = old  # ko'rsatish uchun (bazaga yozilmaydi)
            rows.append(row["customer"])
    return total, rows


async def adjust_reserve(session: AsyncSession, period: str, user_id: int | None) -> int:
    """Rezervni muddati o'tgan nasiyaga tenglaydi. Qaytadi: o'zgarish (+ hosil qilindi, − qaytarildi)."""
    cfg = await store.get(session, "accounting")
    end = month_end(period)
    target, _ = await doubtful_target(session, min(end.date(), today()), int(cfg["doubtfulDays"]))
    current = -(await balances(session, end + timedelta(seconds=1), ["4910"])).get("4910", 0)
    diff = target - current
    if diff > 0:
        await ledger.post(session, "reserve", None, f"Shubhali qarzlar rezervi {period}",
                          [("9430", diff, 0), ("4910", 0, diff)], user_id=user_id, date=end)  # fmt: skip
    elif diff < 0:
        await ledger.post(session, "reserve", None, f"Shubhali qarzlar rezervi qaytarildi {period}",
                          [("4910", -diff, 0), ("9390", 0, -diff)], user_id=user_id, date=end)  # fmt: skip
    return diff


async def write_off_bad_debt(session: AsyncSession, c: Customer, user: User, note: str = "") -> int:
    """Umidsiz qarz: rezerv hisobidan (4910), yetmasa — xarajatga (9430). Mijoz qarzi nolga tushadi."""
    if c.debt <= 0:
        raise HTTPException(409, "Mijozda qarz yo'q")
    amount = c.debt
    reserve = -(await balances(session, None, ["4910"])).get("4910", 0)
    from_reserve = min(max(reserve, 0), amount)
    await ledger.post(
        session,
        "baddebt",
        c.id,
        f"Umidsiz qarz hisobdan chiqarildi: {c.name}. {note}".strip(". "),
        [("4910", from_reserve, 0), ("9430", amount - from_reserve, 0), ("4010", 0, amount)],
        user_id=user.id,
    )
    c.debt, c.debt_since = 0, None
    return amount


# ---------------------------------------------------------------- tovar hisobini almashtirish (2920 ↔ 2810)


async def move_goods(session: AsyncSession, old: str, new: str, user: User | None) -> int:
    """Sozlamada tovar hisobi o'zgarsa — butun qoldiq yangi hisobga o'tkaziladi (hisob uzilmaydi)."""
    if old == new:
        return 0
    bal = (await balances(session, None, [old])).get(old, 0)
    if bal:
        await ledger.post(
            session,
            "goods",
            None,
            f"Tovar qoldig'i {old} hisobidan {new} hisobiga o'tkazildi",
            [(new, bal, 0), (old, 0, bal)],
            user_id=user.id if user else None,
        )
    return bal


# ---------------------------------------------------------------- oy yopilishi


async def close_month(session: AsyncSession, period: str, user: User | None, *, auto: bool = False) -> dict:
    """O'tgan oy provodkalari: eskirish, rezerv, eski kamomadlar. Qayta chaqirilsa ikki marta yozmaydi."""
    period = valid_period(period)
    if month_bounds(period)[1] > datetime.combine(today(), datetime.min.time()):
        raise HTTPException(409, "Oy hali tugamagan — yopish keyingi oyning 1-kunidan mumkin")
    token = ledger.closing.set(True)
    try:
        return await _close_month(session, period, user, auto=auto)
    finally:
        ledger.closing.reset(token)


async def reopen_month(session: AsyncSession, period: str) -> bool:
    """Yopilgan oyni qayta ochish (tuzatish kiritish uchun). Keyingi yopilishda provodkalar qayta tekshiriladi."""
    row = await session.get(PeriodClose, valid_period(period))
    if row is None:
        return False
    later = await session.scalar(select(PeriodClose.period).where(PeriodClose.period > period).limit(1))
    if later:
        raise HTTPException(409, f"Avval keyingi yopilgan oyni ({later}) qayta oching")
    await session.delete(row)
    await ledger.invalidate_snapshots(session, month_bounds(period)[0])
    return True


async def _close_month(session: AsyncSession, period: str, user: User | None, *, auto: bool) -> dict:
    uid = user.id if user else None
    cfg = await store.get(session, "accounting")
    summary = {
        "depreciation": await depreciate(session, period, uid),
        "reserve": await adjust_reserve(session, period, uid),
    }
    days = int(cfg.get("shortageExpenseDays") or 0)
    expensed = 0
    if days:
        old = month_end(period) - timedelta(days=days)
        for s in await session.scalars(select(Shortage).where(Shortage.status == "open", Shortage.created_at <= old)):
            left = s.amount - s.resolved
            await resolve_shortage(session, s, "expense", left, user, note="muddatida hal qilinmadi",
                                   date=month_end(period))  # fmt: skip
            expensed += left
    summary["shortagesExpensed"] = expensed
    row = await session.get(PeriodClose, period)
    if row:
        row.closed_at, row.summary, row.auto, row.user_id = now(), summary, auto, uid
    else:
        session.add(PeriodClose(period=period, closed_at=now(), summary=summary, auto=auto, user_id=uid))
    # Balans snapshoti: keyingi hisobotlar shu oy oxirigacha provodkalarni qayta yig'maydi
    await ledger.take_snapshot(session, period, month_bounds(period)[1])
    return summary


async def auto_close(session: AsyncSession) -> list[str]:
    """Fon vazifasi: yopilmagan o'tgan oylar (oxirgi 12 oy ichida, birinchi provodkadan keyingi) yopiladi."""
    out = await pending_closes(session)
    for p in out:
        await close_month(session, p, None, auto=True)
    return out


async def pending_closes(session: AsyncSession) -> list[str]:
    """Avtomatik yopilishi kerak bo'lgan oylar (faqat o'qiydi — yozish qulfini olmaydi)."""
    cfg = await store.get(session, "accounting")
    if not cfg.get("autoClose"):
        return []
    first = await session.scalar(select(func.min(JournalEntry.date)))
    if not first:
        return []
    closed = set(await session.scalars(select(PeriodClose.period)))
    out = []
    p = prev_period(period_of(today()))
    for _ in range(12):
        if p < period_of(first):
            break
        if p not in closed:
            out.append(p)
        p = prev_period(p)
    return sorted(out)


async def loop() -> None:  # pragma: no cover - fon vazifasi
    import asyncio

    from app.db import SQLITE, SessionLocal, read_only

    await asyncio.sleep(30)
    while True:
        try:
            # Avval yozish qulfisiz tekshiramiz: yopiladigan oy bo'lmasa, kassaga umuman xalaqit bermaydi
            async with SessionLocal() as session:
                if SQLITE:
                    await read_only(session)
                todo = await pending_closes(session)
            done = []
            for p in todo:  # har oy alohida tranzaksiyada — yozish qulfi qisqa ushlanadi
                async with SessionLocal() as session:
                    await close_month(session, p, None, auto=True)
                    await session.commit()
                done.append(p)
            async with SessionLocal() as session:
                from app.routers.auth import prune_sessions

                await prune_sessions(session)
                await session.commit()
            if done:
                log.info("Buxgalteriya: oy avtomatik yopildi: %s", ", ".join(done))
        except Exception:
            log.exception("Oyni avtomatik yopib bo'lmadi")
        await asyncio.sleep(3600)


# ---------------------------------------------------------------- ko'rinishlar


async def groups(session: AsyncSession, start: datetime, end: datetime) -> list[dict]:
    """Buxgalter tavsiyasidagi guruhlar: har bir hisob bo'yicha boshlang'ich qoldiq, aylanma va oxirgi qoldiq."""
    from app.routers.accounting import turnovers

    before = await turnovers(session, None, start)
    during = await turnovers(session, start, end)
    out = []
    for key, title, codes in GROUPS:
        items = []
        for code in codes:
            bd, bc = before.get(code, (0, 0))
            td, tc = during.get(code, (0, 0))
            items.append(
                {
                    "code": code,
                    "name": ACCOUNTS[code][0],
                    "type": ACCOUNTS[code][1],
                    "opening": bd - bc,
                    "debit": td,
                    "credit": tc,
                    "closing": bd - bc + td - tc,
                }
            )
        if key == "staff" and not get_settings().payroll_enabled:
            items = [item for item in items if item["opening"] or item["debit"] or item["credit"]]
            if not items:
                continue
        out.append({"key": key, "title": title, "accounts": items})
    return out


def shortage_out(s: Shortage) -> dict:
    return {
        "id": s.id,
        "createdAt": s.created_at.isoformat() if s.created_at else None,
        "source": s.source,
        "sourceLabel": SHORTAGE_SOURCES.get(s.source, s.source),
        "refId": s.ref_id,
        "description": s.description,
        "amount": s.amount,
        "resolved": s.resolved,
        "left": s.amount - s.resolved,
        "status": s.status,
        "resolutions": s.resolutions or [],
    }


def asset_out(a: FixedAsset) -> dict:
    return {
        "id": a.id,
        "name": a.name,
        "inventoryNo": a.inventory_no,
        "account": a.account,
        "accountName": ACCOUNTS.get(a.account, ("?",))[0],
        "expenseAccount": a.expense_account,
        "cost": a.cost,
        "salvage": a.salvage,
        "lifeMonths": a.life_months,
        "acquiredAt": a.acquired_at.isoformat() if a.acquired_at else None,
        "accumulated": a.accumulated,
        "residual": a.cost - a.accumulated,
        "monthly": monthly_depreciation(a),
        "status": a.status,
        "disposedAt": a.disposed_at.isoformat() if a.disposed_at else None,
        "note": a.note,
    }


# ---------------------------------------------------------------- eski bazani yangi hisoblar rejasiga o'tkazish

LEDGER_VERSION_KEY = "ledger-version"
LEDGER_VERSION = 2


async def migrate(session: AsyncSession) -> None:
    """1.1.6: 2900 → 2920 (chakana savdodagi tovarlar), ortiqcha to'lovlar → 4310 bo'nak. Bir marta bajariladi."""
    row = await session.get(Setting, LEDGER_VERSION_KEY)
    version = int(row.value) if row and isinstance(row.value, int) else 1
    if version >= LEDGER_VERSION:
        return
    # Eski "2900 Tovarlar" yozuvlari — tovar hisobiga (standart 2920)
    from sqlalchemy import update

    await session.execute(update(JournalLine).where(JournalLine.account == "2900").values(account=ledger.DEFAULT_GOODS))
    # Yetkazib beruvchiga ortiqcha to'langan summa avval 6010 ning debetida turardi — endi bo'nak (4310)
    prepaid = int(
        await session.scalar(select(func.coalesce(func.sum(-Supplier.debt), 0)).where(Supplier.debt < 0)) or 0
    )
    if prepaid:
        await ledger.post(session, "migrate", None, "Yetkazib beruvchilarga ortiqcha to'lovlar bo'nakka (4310) o'tkazildi",
                          [("4310", prepaid, 0), ("6010", 0, prepaid)])  # fmt: skip
    if row:
        row.value = LEDGER_VERSION
    else:
        session.add(Setting(key=LEDGER_VERSION_KEY, value=LEDGER_VERSION))
    log.info("Buxgalteriya hisoblar rejasi yangilandi (versiya %s)", LEDGER_VERSION)
