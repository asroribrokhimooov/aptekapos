"""Soliqlar: oylik hisob-kitob, hisoblab yozish (provodka), to'lovlar va qoldiq qarz.

Hisob-kitob sozlamadagi stavkalar bo'yicha. Yakuniy deklaratsiyani buxgalter soliq.uz'da tasdiqlaydi —
tizim unga tayyor raqamlarni beradi.
"""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, select

from app import ledger, store, xlsx
from app.audit import record
from app.config import get_settings
from app.db import now, today
from app.deps import Me, Session, UserDep
from app.ledger import ACCOUNTS, BUDGET_ACCOUNTS, TAX_SUB
from app.models import CashMovement, JournalEntry, JournalLine, PayrollRun, Sale, SaleReturn, TaxAccrual
from app.ops import percent
from app.routers.accounting import pnl, turnovers
from app.routers.cash import TAX_LABELS
from app.schemas import In, Money, iso, month_bounds

router = APIRouter(prefix="/api/taxes", tags=["taxes"], dependencies=[UserDep])


class AccrueIn(In):
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    tax_type: str = Field(max_length=20)
    amount: Money | None = None  # property/land/other uchun qo'lda
    note: str = Field(default="", max_length=500)


async def _vat_4410(session, *where) -> int:
    """Kirim QQS hisobi (4410) bo'yicha Dt − Kt."""
    return int(
        await session.scalar(
            select(func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0))
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
            .where(JournalLine.account == "4410", *where)
        )
        or 0
    )


TAX_ACCOUNT = {
    "turnover": "9820",
    "profit": "9810",
    "property": "9430",
    "land": "9430",
    "other": "9430",
    "sole_social": "9430",
}
MANUAL = ("property", "land", "other")
AUTO = ("pit", "inps", "social", "dividend")  # boshqa hujjat (vedomost, dividend to'lovi) bilan avtomatik yoziladi


async def esf_warning(session, p: str) -> dict:
    """QQS rejimi: shu oyda o'tkazilgan, QQSli, lekin ESF tasdiqlanmagan kirimlar — kirim QQS xavf ostida."""
    from app.models import Purchase

    start, end = month_bounds(p)
    row = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(Purchase.vat_total), 0)).where(
                Purchase.status == "posted",
                Purchase.vat_total > 0,
                Purchase.posted_at >= start,
                Purchase.posted_at < end,
                Purchase.esf_status != "confirmed",
            )
        )
    ).one()
    return {"count": int(row[0]), "vat": int(row[1])}


async def threshold(session, p: str) -> dict:
    """Aylanma solig'i chegarasi: yil boshidan shu oy oxirigacha jami daromad (sotuv − qaytarish + boshqa daromad)."""
    tax = await store.get(session, "tax")
    year_start, _ = month_bounds(f"{p[:4]}-01")
    _, end = month_bounds(p)
    sold = await session.scalar(
        select(func.coalesce(func.sum(Sale.total), 0)).where(Sale.created_at >= year_start, Sale.created_at < end)
    )
    returned = await session.scalar(
        select(func.coalesce(func.sum(SaleReturn.total), 0)).where(
            SaleReturn.created_at >= year_start, SaleReturn.created_at < end
        )
    )
    t = await turnovers(session, year_start, end)
    other = max(0, sum(t.get(a, (0, 0))[1] - t.get(a, (0, 0))[0] for a in ("9390", "9310")))
    income = int(sold) - int(returned) + other
    limit = int(tax["thresholdBhm"]) * int(tax["bhmValue"])
    pct = round(income / limit * 100, 1) if limit else 0
    return {
        "income": income,
        "limit": limit,
        "pct": pct,
        "level": "over" if pct >= 100 else "near" if pct >= 80 else "ok",
        "regime": tax["regime"],
        "bhm": int(tax["thresholdBhm"]),
        "bhmValue": int(tax["bhmValue"]),
    }


async def calculate(session, p: str) -> dict:
    start, end = month_bounds(p)
    tax = await store.tax_for(session, p)
    sales = (
        await session.execute(
            select(func.coalesce(func.sum(Sale.total), 0), func.coalesce(func.sum(Sale.vat_total), 0)).where(
                Sale.created_at >= start, Sale.created_at < end
            )
        )
    ).one()
    rets = (
        await session.execute(
            select(
                func.coalesce(func.sum(SaleReturn.total), 0), func.coalesce(func.sum(SaleReturn.vat_total), 0)
            ).where(SaleReturn.created_at >= start, SaleReturn.created_at < end)
        )
    ).one()
    t = await turnovers(session, start, end)
    # Boshqa daromadlar: 9390 + asosiy vositani sotishdan foyda (9310 — sotish va qoldiq qiymat farqi, SK 467-modda)
    other_income = sum(t.get(a, (0, 0))[1] - t.get(a, (0, 0))[0] for a in ("9390", "9310"))
    gross_revenue = int(sales[0]) - int(rets[0])
    output_vat = int(sales[1]) - int(rets[1])
    run = None
    if get_settings().payroll_enabled:
        run = await session.scalar(select(PayrollRun).where(PayrollRun.period == p, PayrollRun.status == "posted"))
    accruals = {a.tax_type: a for a in await session.scalars(select(TaxAccrual).where(TaxAccrual.period == p))}
    paid = dict(
        (
            await session.execute(
                select(CashMovement.tax_type, func.coalesce(func.sum(-CashMovement.amount), 0))
                .where(CashMovement.kind == "tax", CashMovement.created_at >= start, CashMovement.created_at < end)
                .group_by(CashMovement.tax_type)
            )
        ).all()
    )

    items = []
    if tax["regime"] == "turnover":
        base = gross_revenue + max(other_income, 0)
        rate = float(tax["turnoverRate"])
        items.append(
            {
                "type": "turnover",
                "label": TAX_LABELS["turnover"],
                "base": base,
                "baseLabel": "Tushum + boshqa daromad",
                "rate": rate,
                "amount": percent(max(0, base), rate),
                "note": "Sotuvdan tushum (qaytarishlarsiz) + boshqa daromadlar",
            }
        )
    elif tax["regime"] == "vat_simple":
        # Soddalashtirilgan QQS: sotuvdagi QQS (pasaytirilgan stavkada) to'liq to'lanadi, kirim QQS ayirilmaydi
        items.append(
            {
                "type": "vat",
                "label": TAX_LABELS["vat"] + " (soddalashtirilgan)",
                "base": gross_revenue,
                "baseLabel": "Tushum (QQS bilan)",
                "rate": float(tax.get("simpleVatRate", 6)),
                "amount": max(0, output_vat),
                "note": "Sotuvdagi QQS to'liq — kirim QQS hisobga olinmaydi (xarid QQSi tannarxda)",
                "outputVat": output_vat,
                "inputVat": 0,
                "carriedVat": 0,
                "offsetVat": 0,
            }
        )
    if tax["regime"] == "vat":
        # Kirim QQS — buxgalteriyadan (4410): kirim, bekor qilingan kirim va yetkazib beruvchiga qaytarish hisobga olinadi.
        # Oldingi oylarda zachyot qilinmay qolgani (sotuv QQS idan ko'p bo'lgani) shu oyga o'tadi.
        own = accruals.get("vat")
        not_own = (JournalEntry.id != own.entry_id,) if own and own.entry_id else ()
        input_vat = await _vat_4410(
            session, JournalEntry.date >= start, JournalEntry.date < end, JournalEntry.ref_type != "tax"
        )
        available = max(0, await _vat_4410(session, JournalEntry.date < end, *not_own))
        carried = max(0, available - input_vat)
        offset = max(0, min(available, output_vat))
        note = f"Sotuv QQS {output_vat:,} − kirim QQS {input_vat:,}"
        if carried:
            note += f" − oldingi oylardan o'tgan {carried:,}"
        if available > offset:
            note += f". Keyingi oyga o'tadi: {available - offset:,}"
        items.append(
            {
                "type": "vat",
                "label": TAX_LABELS["vat"],
                # Bu yerda «baza» — sotuvdagi QQS summasi (stavkalar 0/6/12 aralash bo'lishi mumkin); to'lanadigani — undan kirim QQS ayirilgani
                "base": output_vat,
                "baseLabel": "Sotuvdagi QQS summasi",
                "rate": float(tax["vatRate"]),
                "amount": max(0, output_vat - available),
                "note": note.replace(",", " "),
                "outputVat": output_vat,
                "inputVat": input_vat,
                "carriedVat": carried,
                "offsetVat": offset,
            }
        )
    if tax["regime"] in ("vat", "vat_simple"):
        # Foyda solig'i yil boshidan o'suvchi jamida: zararli oy keyingi oylar foydasini kamaytiradi,
        # oldingi oylarda hisoblangani ayiriladi
        year_start, _ = month_bounds(f"{p[:4]}-01")
        ytd = (await pnl(session, year_start, end))["profitBeforeTax"]
        rate = float(tax["profitRate"])
        earlier = int(
            await session.scalar(
                select(func.coalesce(func.sum(TaxAccrual.amount), 0)).where(
                    TaxAccrual.tax_type == "profit", TaxAccrual.period >= f"{p[:4]}-01", TaxAccrual.period < p
                )
            )
            or 0
        )
        due = max(0, percent(max(0, ytd), rate) - earlier)
        items.append(
            {
                "type": "profit",
                "label": TAX_LABELS["profit"],
                "base": max(0, ytd),
                "baseLabel": "Foyda, yil boshidan",
                "rate": rate,
                "amount": due,
                "note": f"Yil boshidan soliq to'lagunga qadar foyda {ytd:,}; oldingi oylarda hisoblangan {earlier:,}".replace(
                    ",", " "
                ),
            }
        )
    if get_settings().payroll_enabled:
        inps = (run.inps_total or 0) if run else 0
        sick = sum(line.sick or 0 for line in run.lines) if run else 0
        items.append(
            {
                "type": "pit",
                "label": TAX_LABELS["pit"] + " (INPS ayirilgan)",
                "base": run.gross_total if run else 0,
                "baseLabel": "Ish haqi fondi (yalpi)",
                "rate": float(tax["pitRate"]),
                "amount": run.pit_total - inps if run else 0,
                "withheldTotal": run.pit_total if run else 0,
                "note": "Ish haqi vedomostidan" if run else "Bu oy ish haqi hisoblanmagan",
                "auto": True,
            }
        )
        items.append(
            {
                "type": "inps",
                "label": TAX_LABELS["inps"],
                "base": run.gross_total if run else 0,
                "baseLabel": "Ish haqi fondi (yalpi)",
                "rate": float(tax.get("inpsRate", 0.1)),
                "amount": inps,
                "note": "JShDS ichidan ajratilgan",
                "auto": True,
            }
        )
        items.append(
            {
                "type": "social",
                "label": TAX_LABELS["social"],
                "base": run.gross_total - sick if run else 0,
                "baseLabel": "Kasallik nafaqasisiz ish haqi",
                "rate": float(tax["socialRate"]),
                "amount": run.social_total if run else 0,
                "note": "Ish haqi vedomostidan" if run else "Bu oy ish haqi hisoblanmagan",
                "auto": True,
            }
        )
    # Dividend solig'i: «Egasi oldi» (MChJ) bilan avtomatik ushlanadi — 6416 kreditidan
    div = t.get("6416", (0, 0))[1]
    if div or tax.get("entity", "llc") == "llc":
        div_rate = float(tax.get("dividendRate", 5.0))
        gross_div = t.get("6610", (0, 0))[1]
        items.append(
            {
                "type": "dividend",
                "label": TAX_LABELS["dividend"],
                "base": int(gross_div),
                "baseLabel": "Dividend (yalpi)",
                "rate": div_rate,
                "amount": int(div),
                "note": "«Egasi oldi» (MChJ) — dividend to'lovida ushlangan" if div else "Bu oy dividend to'lanmagan",
                "auto": True,
            }
        )
    if tax.get("entity", "llc") == "sole" and (int(tax.get("soleSocialMonthly", 0)) or "sole_social" in accruals):
        fixed = int(tax.get("soleSocialMonthly", 0))
        items.append(
            {
                "type": "sole_social",
                "label": TAX_LABELS["sole_social"],
                "base": fixed,
                "baseLabel": "Qat'iy summa (oyiga)",
                "rate": 0.0,
                "amount": fixed,
                "note": "YaTT o'zi uchun to'laydigan qat'iy ijtimoiy soliq (Sozlamalar → Soliq)",
            }
        )
    for kind in MANUAL:
        if kind in accruals:
            a = accruals[kind]
            items.append(
                {
                    "type": kind,
                    "label": TAX_LABELS[kind],
                    "base": a.base,
                    "baseLabel": "Soliq solinadigan baza",
                    "rate": a.rate,
                    "amount": a.amount,
                    "note": a.note,
                    "manual": True,
                }
            )
    for kind in sorted(set(paid) - {i["type"] for i in items}, key=str):
        if kind and paid[kind]:
            items.append({
                "type": kind, "label": TAX_LABELS.get(kind, kind), "amount": 0,
                "rate": 0, "base": 0, "baseLabel": "Hisoblanmagan",
                "note": "Davrda faqat to‘lov bor", "auto": True,
            })
    for it in items:
        acc = accruals.get(it["type"])
        if it["type"] == "dividend":
            it["accrued"] = it["amount"]
        elif it.get("auto"):
            it["accrued"] = it["amount"] if run else 0
        else:
            it["accrued"] = acc.amount if acc else None
        it["accruedAt"] = iso(acc.created_at) if acc else None
        it["paid"] = int(paid.get(it["type"], 0))
    return {
        "period": p,
        "regime": tax["regime"],
        "entity": tax.get("entity", "llc"),
        "revenue": gross_revenue,
        "otherIncome": other_income,
        "items": items,
        "total": sum(i["amount"] for i in items),
        "paidTotal": sum(i["paid"] for i in items),
    }


@router.get("")
async def summary(session: Session, period: str | None = None):
    p = period or today().strftime("%Y-%m")
    data = await calculate(session, p)
    upto = month_bounds(p)[1]
    t = await turnovers(session, None, upto)

    def credit(code: str) -> int:
        d, c = t.get(code, (0, 0))
        return int(c - d)

    debts = [
        {"account": code, "name": ACCOUNTS[code][0], "amount": credit(code)}
        for code in (*BUDGET_ACCOUNTS, "6520", "6521")
        if credit(code)
    ]
    return {
        **data,
        "budgetDebt": sum(credit(c) for c in BUDGET_ACCOUNTS),
        "socialDebt": credit("6520") + credit("6521"),
        "debts": debts,
        "esf": await esf_warning(session, p) if data["regime"] == "vat" else None,
        "threshold": await threshold(session, p),
    }


@router.get("/year")
async def year(
    session: Session, year: int = Query(default_factory=lambda: today().year, ge=2000, le=2100), format: str = "json"
):
    months = []
    for m in range(1, 13):
        p = f"{year}-{m:02d}"
        if date(year, m, 1) > today():
            break
        d = await calculate(session, p)
        months.append(
            {
                "period": p,
                "revenue": d["revenue"],
                "total": d["total"],
                "paid": d["paidTotal"],
                "items": {i["type"]: i["amount"] for i in d["items"]},
            }
        )
    if format == "xlsx":
        types = sorted({k for m in months for k in m["items"]})
        data = xlsx.workbook(
            f"Soliqlar {year}",
            ["Oy", "Tushum", *[TAX_LABELS.get(t, t) for t in types], "Jami hisoblangan", "To'langan"],
            [
                [m["period"], m["revenue"], *[m["items"].get(t, 0) for t in types], m["total"], m["paid"]]
                for m in months
            ],
            totals=[
                "Jami",
                sum(m["revenue"] for m in months),
                *[sum(m["items"].get(t, 0) for m in months) for t in types],
                sum(m["total"] for m in months),
                sum(m["paid"] for m in months),
            ],
        )
        return xlsx.response(data, f"soliqlar-{year}.xlsx")
    return {"year": year, "months": months}


@router.post("/accrue")
async def accrue(data: AccrueIn, session: Session, me: Me, request: Request):
    """Oy uchun soliqni hisoblab yozadi (qayta bosilsa — eski yozuv almashtiriladi)."""
    if data.tax_type in AUTO:
        raise HTTPException(
            422, "JShDS, INPS, ijtimoiy soliq va dividend solig'i o'z hujjati (vedomost, dividend to'lovi) bilan yoziladi"
        )
    if data.tax_type not in TAX_LABELS:
        raise HTTPException(422, "Soliq turi noto'g'ri")
    start, end = month_bounds(data.period)
    calc = await calculate(session, data.period)
    item = next((i for i in calc["items"] if i["type"] == data.tax_type), None)
    if data.tax_type in MANUAL:
        if data.amount is None:
            raise HTTPException(422, "Summani kiriting")
        base, rate, amount = data.amount, 0.0, data.amount
    elif item is None or item.get("auto"):
        raise HTTPException(422, "Bu soliq joriy soliq rejimiga tegishli emas")
    else:
        base, rate, amount = item["base"], item["rate"], item["amount"]
    existing = await session.scalar(
        select(TaxAccrual).where(TaxAccrual.tax_type == data.tax_type, TaxAccrual.period == data.period)
    )
    if existing:
        await ledger.remove(session, existing.entry_id)
        await session.delete(existing)
        await session.flush()
    entry_date = max(start, min(now(), end - timedelta(seconds=1)))
    if data.tax_type == "vat":
        # QQS: kirim QQS (o'tgan oylardan qolgani bilan) sotuv QQS hisobiga o'tkaziladi (zachyot).
        # Sotuv QQS i o'tgan zahoti 6410 da — qolgan qarz o'sha yerda qoladi.
        offset = item.get("offsetVat", 0)
        lines = [("6412", offset, 0), ("4410", 0, offset)]
    else:
        lines = [(TAX_ACCOUNT[data.tax_type], amount, 0), (TAX_SUB[data.tax_type], 0, amount)]
    entry = await ledger.post(
        session, "tax", None, f"{TAX_LABELS[data.tax_type]} {data.period}", lines, user_id=me.id, date=entry_date
    )
    acc = TaxAccrual(
        tax_type=data.tax_type,
        period=data.period,
        base=base,
        rate=rate,
        amount=amount,
        entry_id=entry.id if entry else None,
        note=data.note,
    )
    session.add(acc)
    record(session, request, "tax.accrue", f"{data.tax_type} {data.period}", {"amount": amount})
    await session.commit()
    return await summary(session, data.period)
