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
from app.db import now, today
from app.deps import Me, Session, UserDep
from app.models import CashMovement, PayrollRun, Purchase, Sale, SaleReturn, TaxAccrual
from app.routers.accounting import pnl, turnovers
from app.routers.cash import TAX_LABELS
from app.schemas import In, iso, month_bounds

router = APIRouter(prefix="/api/taxes", tags=["taxes"], dependencies=[UserDep])


class AccrueIn(In):
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    tax_type: str
    amount: int | None = Field(default=None, ge=0)  # property/land/other uchun qo'lda
    note: str = ""


async def calculate(session, p: str) -> dict:
    start, end = month_bounds(p)
    tax = await store.get(session, "tax")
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
    input_vat = int(
        await session.scalar(
            select(func.coalesce(func.sum(Purchase.vat_total), 0)).where(
                Purchase.status == "posted",
                Purchase.kind == "purchase",
                Purchase.posted_at >= start,
                Purchase.posted_at < end,
            )
        )
        or 0
    )
    t = await turnovers(session, start, end)
    other_income = t.get("9390", (0, 0))[1] - t.get("9390", (0, 0))[0]
    gross_revenue = int(sales[0]) - int(rets[0])
    output_vat = int(sales[1]) - int(rets[1])
    run = await session.scalar(select(PayrollRun).where(PayrollRun.period == p, PayrollRun.status == "posted"))
    result = await pnl(session, start, end)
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
                "rate": rate,
                "amount": round(base * rate / 100),
                "note": "Sotuvdan tushum (qaytarishlarsiz) + boshqa daromadlar",
            }
        )
    else:
        items.append(
            {
                "type": "vat",
                "label": TAX_LABELS["vat"],
                "base": output_vat,
                "rate": float(tax["vatRate"]),
                "amount": max(0, output_vat - input_vat),
                "note": f"Sotuv QQS {output_vat:,} − kirim QQS {input_vat:,}".replace(",", " "),
                "outputVat": output_vat,
                "inputVat": input_vat,
            }
        )
        before_tax = result["profitBeforeTax"]
        rate = float(tax["profitRate"])
        items.append(
            {
                "type": "profit",
                "label": TAX_LABELS["profit"],
                "base": max(0, before_tax),
                "rate": rate,
                "amount": round(max(0, before_tax) * rate / 100),
                "note": "Soliq to'lagunga qadar foyda (taxminiy, oylik)",
            }
        )
    items.append(
        {
            "type": "pit",
            "label": TAX_LABELS["pit"],
            "base": run.gross_total if run else 0,
            "rate": float(tax["pitRate"]),
            "amount": run.pit_total if run else 0,
            "note": "Ish haqi vedomostidan" if run else "Bu oy ish haqi hisoblanmagan",
            "auto": True,
        }
    )
    items.append(
        {
            "type": "social",
            "label": TAX_LABELS["social"],
            "base": run.gross_total if run else 0,
            "rate": float(tax["socialRate"]),
            "amount": run.social_total if run else 0,
            "note": "Ish haqi vedomostidan" if run else "Bu oy ish haqi hisoblanmagan",
            "auto": True,
        }
    )
    for kind in ("property", "land", "other"):
        if kind in accruals:
            a = accruals[kind]
            items.append(
                {
                    "type": kind,
                    "label": TAX_LABELS[kind],
                    "base": a.base,
                    "rate": a.rate,
                    "amount": a.amount,
                    "note": a.note,
                    "manual": True,
                }
            )
    for it in items:
        acc = accruals.get(it["type"])
        if it.get("auto"):
            it["accrued"] = it["amount"] if run else 0
        else:
            it["accrued"] = acc.amount if acc else None
        it["accruedAt"] = iso(acc.created_at) if acc else None
        it["paid"] = int(paid.get(it["type"], 0))
    return {
        "period": p,
        "regime": tax["regime"],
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
    debt_budget = t.get("6410", (0, 0))[1] - t.get("6410", (0, 0))[0]
    debt_social = t.get("6520", (0, 0))[1] - t.get("6520", (0, 0))[0]
    return {**data, "budgetDebt": debt_budget, "socialDebt": debt_social}


@router.get("/year")
async def year(session: Session, year: int = Query(default_factory=lambda: today().year), format: str = "json"):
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
    if data.tax_type in ("pit", "social"):
        raise HTTPException(422, "JShDS va ijtimoiy soliq ish haqi vedomosti bilan avtomatik hisoblanadi")
    if data.tax_type not in TAX_LABELS:
        raise HTTPException(422, "Soliq turi noto'g'ri")
    start, end = month_bounds(data.period)
    calc = await calculate(session, data.period)
    item = next((i for i in calc["items"] if i["type"] == data.tax_type), None)
    if data.tax_type in ("property", "land", "other"):
        if data.amount is None:
            raise HTTPException(422, "Summani kiriting")
        base, rate, amount = data.amount, 0.0, data.amount
    elif item is None:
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
        # QQS: kirim QQS sotuv QQS hisobiga o'tkaziladi (zachyot). Qolgan qarz 6410 da qoladi.
        offset = min(item.get("inputVat", 0), item.get("outputVat", 0))
        lines = [("6410", offset, 0), ("4410", 0, offset)]
    else:
        lines = [("9810", amount, 0), ("6410", 0, amount)]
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
