"""Buxgalteriya hisobotlari: jurnal, aylanma-saldo vedomosti, balans (1-shakl), moliyaviy natijalar (2-shakl)."""

from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app import forms, integrity, xlsx
from app.db import today
from app.deps import Session, UserDep
from app.ledger import ACCOUNTS, GROUPS
from app.models import JournalEntry, JournalLine, User
from app.schemas import iso, period

router = APIRouter(prefix="/api/accounting", tags=["accounting"], dependencies=[UserDep])


async def turnovers(session, start: datetime | None, end: datetime) -> dict[str, tuple[int, int]]:
    """Hisoblar aylanmasi [start, end). start=None — ish boshidan: oxirgi yopilgan oy snapshoti + keyingi yozuvlar."""
    base = None
    if start is None:
        from app.ledger import snapshot_before

        base = await snapshot_before(session, end)
        if base is not None:
            start = base.cutoff
    stmt = (
        select(
            JournalLine.account,
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalEntry)
        .where(JournalEntry.date < end)
        .group_by(JournalLine.account)
    )
    if start is not None:
        stmt = stmt.where(JournalEntry.date >= start)
    out = {a: (int(d), int(c)) for a, d, c in (await session.execute(stmt)).all()}
    if base is not None:
        for a, (d, c) in base.data.items():
            od, oc = out.get(a, (0, 0))
            out[a] = (od + int(d), oc + int(c))
    return out


def _side(code: str, debit: int, credit: int) -> tuple[int, int]:
    net = debit - credit
    return (net, 0) if net > 0 else (0, -net)


async def trial_balance(session, start: datetime, end: datetime) -> list[dict]:
    before = await turnovers(session, None, start)
    during = await turnovers(session, start, end)
    rows = []
    for code, (name, kind) in ACCOUNTS.items():
        bd, bc = before.get(code, (0, 0))
        td, tc = during.get(code, (0, 0))
        od, oc = _side(code, bd, bc)
        cd, cc = _side(code, bd + td, bc + tc)
        if not any((od, oc, td, tc, cd, cc)):
            continue
        rows.append(
            {
                "code": code,
                "name": name,
                "type": kind,
                "openingDebit": od,
                "openingCredit": oc,
                "debit": td,
                "credit": tc,
                "closingDebit": cd,
                "closingCredit": cc,
            }
        )
    return rows


async def pnl(session, start: datetime, end: datetime) -> dict:
    t = await turnovers(session, start, end)

    def credit_net(code: str) -> int:
        d, c = t.get(code, (0, 0))
        return c - d

    def debit_net(code: str) -> int:
        d, c = t.get(code, (0, 0))
        return d - c

    revenue = credit_net("9020")
    returns = debit_net("9040")
    net_revenue = revenue - returns
    cogs = debit_net("9120")
    gross = net_revenue - cogs
    selling, admin, other_exp = debit_net("9410"), debit_net("9420"), debit_net("9430")
    # 9310 — asosiy vositani sotishdan foyda (9210 oraliq hisobidan natija)
    other_income = credit_net("9390") + credit_net("9310")
    operating = gross - selling - admin - other_exp + other_income
    profit_tax, other_taxes = debit_net("9810"), debit_net("9820")
    tax = profit_tax + other_taxes
    return {
        "revenue": revenue,
        "returns": returns,
        "netRevenue": net_revenue,
        "cogs": cogs,
        "grossProfit": gross,
        "grossMargin": round(gross / net_revenue * 100, 1) if net_revenue else 0,
        "sellingExpenses": selling,
        "adminExpenses": admin,
        "otherExpenses": other_exp,
        "periodExpenses": selling + admin + other_exp,
        "otherIncome": other_income,
        "operatingProfit": operating,
        "profitBeforeTax": operating,
        "tax": tax,
        "profitTax": profit_tax,
        "otherTaxes": other_taxes,
        "netProfit": operating - tax,
    }


BALANCE_ALWAYS = ("2920", "4010", "5010", "5110")


async def balance_sheet(session, on: date) -> dict:
    end = datetime.combine(on, datetime.max.time())
    t = await turnovers(session, None, end)

    def bal(code: str) -> int:
        d, c = t.get(code, (0, 0))
        return d - c

    # Aktivlar: kontr-aktivlar (0200 eskirish, 4910 rezerv) manfiy bo'lib ko'rinadi — aktivlar sof qiymatda
    assets = [
        {"code": c, "name": n, "amount": bal(c)}
        for c, (n, k) in ACCOUNTS.items()
        if k in ("A", "C") and (bal(c) or c in BALANCE_ALWAYS)
    ]
    liabilities = [
        {"code": c, "name": n, "amount": -bal(c)}
        for c, (n, k) in ACCOUNTS.items()
        if k == "L" and (bal(c) or c == "6010")
    ]
    retained = -bal("8710")
    contributed = -bal("8330")
    # Daromad/xarajat hisoblari yil oxirida yopiladi: o'tgan yillar natijasi taqsimlanmagan foydaga, joriy yilniki alohida
    year_t = await turnovers(session, datetime(on.year, 1, 1), end)
    result_all = -sum(bal(c) for c, (_, k) in ACCOUNTS.items() if k in ("R", "X"))
    current = sum(c - d for code, (d, c) in year_t.items() if ACCOUNTS.get(code, ("", ""))[1] in ("R", "X"))
    prior = result_all - current
    equity = [
        *([{"code": "8330", "name": ACCOUNTS["8330"][0], "amount": contributed}] if contributed else []),
        {"code": "8710", "name": "Taqsimlanmagan foyda: boshlang'ich qoldiqlar va egasi olgan pul", "amount": retained},
        *([{"code": "8710", "name": "O'tgan yillar sof foydasi (zarari)", "amount": prior}] if prior else []),
        {"code": "", "name": f"Joriy yil ({on.year}) sof foydasi", "amount": current},
    ]
    ta = sum(a["amount"] for a in assets)
    tl = sum(a["amount"] for a in liabilities)
    te = sum(a["amount"] for a in equity)
    return {
        "date": iso(on),
        "assets": assets,
        "liabilities": liabilities,
        "equity": equity,
        "totalAssets": ta,
        "totalLiabilities": tl,
        "totalEquity": te,
        "balanced": ta == tl + te,
    }


@router.get("/accounts")
async def accounts():
    group_of = {code: title for _, title, codes in GROUPS for code in codes}
    return [{"code": c, "name": n, "type": k, "group": group_of.get(c)} for c, (n, k) in ACCOUNTS.items()]


@router.get("/journal")
async def journal(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    account: str | None = None,
    ref_type: str | None = Query(None, alias="refType"),
    page: int = Query(1, ge=1),
    size: int = Query(100, ge=1, le=1000),
    format: str = "json",
):
    start, end, d1, d2 = period(date_from, date_to, 30)
    stmt = select(JournalEntry).where(JournalEntry.date >= start, JournalEntry.date < end)
    if account:
        stmt = stmt.where(JournalEntry.id.in_(select(JournalLine.entry_id).where(JournalLine.account == account)))
    if ref_type:
        stmt = stmt.where(JournalEntry.ref_type == ref_type)
    users = {u.id: u.full_name or u.username for u in await session.scalars(select(User))}
    if format == "xlsx":
        rows = []
        for e in await session.scalars(stmt.order_by(JournalEntry.date, JournalEntry.id)):
            for x in sorted(e.lines, key=lambda x: -x.debit):
                rows.append(
                    [
                        e.id,
                        e.date,
                        e.description,
                        x.account,
                        ACCOUNTS.get(x.account, ("?",))[0],
                        x.debit or None,
                        x.credit or None,
                    ]
                )
        data = xlsx.workbook(
            "Jurnal",
            ["№", "Sana", "Mazmuni", "Hisob", "Hisob nomi", "Debet", "Kredit"],
            rows,
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
        )
        return xlsx.response(data, f"jurnal-{d1}-{d2}.xlsx")
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    entries = await session.scalars(
        stmt.order_by(JournalEntry.date.desc(), JournalEntry.id.desc()).offset((page - 1) * size).limit(size)
    )
    return {
        "total": total,
        "items": [
            {
                "id": e.id,
                "date": iso(e.date),
                "refType": e.ref_type,
                "refId": e.ref_id,
                "description": e.description,
                "user": users.get(e.user_id or 0),
                "lines": [
                    {
                        "account": x.account,
                        "name": ACCOUNTS.get(x.account, ("?",))[0],
                        "debit": x.debit,
                        "credit": x.credit,
                    }
                    for x in e.lines
                ],
            }
            for e in entries
        ],
    }


@router.get("/trial-balance")
async def get_trial_balance(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: str = "json",
):
    start, end, d1, d2 = period(date_from, date_to, 30)
    rows = await trial_balance(session, start, end)
    totals = {
        k: sum(r[k] for r in rows)
        for k in ("openingDebit", "openingCredit", "debit", "credit", "closingDebit", "closingCredit")
    }
    if format == "xlsx":
        data = xlsx.workbook(
            "Aylanma-saldo vedomosti",
            [
                "Hisob",
                "Nomi",
                "Boshl. saldo Dt",
                "Boshl. saldo Kt",
                "Aylanma Dt",
                "Aylanma Kt",
                "Oxirgi saldo Dt",
                "Oxirgi saldo Kt",
            ],
            [
                [
                    r["code"],
                    r["name"],
                    r["openingDebit"],
                    r["openingCredit"],
                    r["debit"],
                    r["credit"],
                    r["closingDebit"],
                    r["closingCredit"],
                ]
                for r in rows
            ],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
            totals=["", "Jami", *totals.values()],
        )
        return xlsx.response(data, f"aylanma-saldo-{d1}-{d2}.xlsx")
    return {"from": iso(d1), "to": iso(d2), "rows": rows, "totals": totals}


@router.get("/balance-sheet")
async def get_balance_sheet(session: Session, on: date | None = None, format: str = "json"):

    data = await balance_sheet(session, on or today())
    if format == "xlsx":
        rows = (
            [["AKTIVLAR", "", ""]]
            + [[a["code"], a["name"], a["amount"]] for a in data["assets"]]
            + [["", "Aktivlar jami", data["totalAssets"]], ["MAJBURIYATLAR", "", ""]]
            + [[a["code"], a["name"], a["amount"]] for a in data["liabilities"]]
            + [["", "Majburiyatlar jami", data["totalLiabilities"]], ["XUSUSIY KAPITAL", "", ""]]
            + [[a["code"], a["name"], a["amount"]] for a in data["equity"]]
            + [
                ["", "Kapital jami", data["totalEquity"]],
                ["", "Passivlar jami", data["totalLiabilities"] + data["totalEquity"]],
            ]
        )
        out = xlsx.workbook(
            "Buxgalteriya balansi",
            ["Hisob", "Moddalar", "Summa"],
            rows,
            subtitle=f"{(on or today()):%d.%m.%Y} holatiga",
        )
        return xlsx.response(out, f"balans-{on or today()}.xlsx")
    return data


# 2-shakl satr kodlari (Moliya vazirligining 140-son buyrug'i shakli); moliyaviy faoliyat (110–210) va favqulodda
# moddalar (230) dorixonada yo'q — to'liq shakl «Rasmiy shakllar» bo'limida (app/forms.py)
PNL_ROWS = [
    ("010", "Mahsulot (tovar) sotishdan sof tushum", "netRevenue"),
    ("", "  shu jumladan: sotuv", "revenue"),
    ("", "  qaytarilgan tovarlar", "returns"),
    ("020", "Sotilgan tovarlar tannarxi", "cogs"),
    ("030", "Yalpi foyda", "grossProfit"),
    ("040", "Davr xarajatlari, jami", "periodExpenses"),
    ("050", "  shu jumladan: sotish xarajatlari", "sellingExpenses"),
    ("060", "  ma'muriy xarajatlar", "adminExpenses"),
    ("070", "  boshqa operatsion xarajatlar", "otherExpenses"),
    ("090", "Asosiy faoliyatning boshqa daromadlari", "otherIncome"),
    ("100", "Asosiy faoliyatning foydasi", "operatingProfit"),
    ("240", "Daromad (foyda) solig'ini to'lagunga qadar foyda", "profitBeforeTax"),
    ("250", "Daromad (foyda) solig'i", "profitTax"),
    ("260", "Foydadan boshqa soliqlar va yig'imlar (aylanma solig'i)", "otherTaxes"),
    ("270", "Hisobot davrining sof foydasi", "netProfit"),
]


@router.get("/pnl")
async def get_pnl(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: str = "json",
):
    start, end, d1, d2 = period(date_from, date_to, 30)
    data = await pnl(session, start, end)
    if format == "xlsx":
        out = xlsx.workbook(
            "Moliyaviy natijalar",
            ["Satr", "Ko'rsatkich", "Summa"],
            [[c, n, data[k]] for c, n, k in PNL_ROWS],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
        )
        return xlsx.response(out, f"moliyaviy-natijalar-{d1}-{d2}.xlsx")
    return {
        "from": iso(d1),
        "to": iso(d2),
        **data,
        "rows": [{"code": c, "name": n, "key": k, "amount": data[k]} for c, n, k in PNL_ROWS],
    }


@router.get("/account/{code}")
async def account_card(
    code: str,
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
):
    """Hisob kartochkasi: boshlang'ich qoldiq, har bir yozuv va oxirgi qoldiq."""
    start, end, d1, d2 = period(date_from, date_to, 30)
    before = (await turnovers(session, None, start)).get(code, (0, 0))
    opening = before[0] - before[1]
    rows = (
        await session.execute(
            select(
                JournalEntry.date,
                JournalEntry.description,
                JournalEntry.ref_type,
                JournalEntry.ref_id,
                JournalLine.debit,
                JournalLine.credit,
            )
            .join(JournalEntry)
            .where(JournalLine.account == code, JournalEntry.date >= start, JournalEntry.date < end)
            .order_by(JournalEntry.date, JournalEntry.id)
        )
    ).all()
    running = opening
    items = []
    for d, desc, rt, rid, dr, cr in rows:
        running += dr - cr
        items.append(
            {
                "date": iso(d),
                "description": desc,
                "refType": rt,
                "refId": rid,
                "debit": dr,
                "credit": cr,
                "balance": running,
            }
        )
    return {
        "code": code,
        "name": ACCOUNTS.get(code, ("?",))[0],
        "from": iso(d1),
        "to": iso(d2),
        "opening": opening,
        "closing": running,
        "items": items,
    }


@router.get("/forms/{form}")
async def official_form(
    form: int, session: Session, year: int | None = Query(None, ge=2000, le=2100), format: str = "json"
):
    """Rasmiy moliyaviy hisobot shakllari: 1 (balans), 2 (moliyaviy natijalar), 4 (pul oqimlari), 5 (kapital)."""
    if form not in forms.TITLES:
        raise HTTPException(404, "Shakl topilmadi: 1, 2, 4 yoki 5")
    data = await forms.build(session, form, year or today().year)
    if format == "xlsx":
        out = xlsx.workbook(
            data["title"],
            ["Satr kodi", "Ko'rsatkich", *data["columns"]],
            [
                [
                    r["code"],
                    ("    " if r["kind"] == "sub" else "") + r["name"],
                    *(r["values"] or [None] * len(data["columns"])),
                ]
                for r in data["rows"]
            ],
            subtitle=f"{data['from']} — {data['to']}",
        )
        return xlsx.response(out, f"{form}-shakl-{data['year']}.xlsx")
    return data


@router.get("/integrity")
async def integrity_check(session: Session):
    """Hisob-kitob tekshiruvi: kassa, bank, ombor, qarzlar va jurnal bir-biriga tiyinigacha mos kelishi."""
    return await integrity.check(session)
