"""Buxgalteriya ishlari: hisob guruhlari, kamomadlar, asosiy vositalar, materiallar, shubhali qarzlar, oy yopish
va tayyor hisobot to'plami (PDF / Excel). Hammasi avtomatik provodka bilan."""

import asyncio
from datetime import date
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import func, select

from app import bookkeeping, ledger, ops, reportdoc, store, xlsx
from app.audit import record
from app.config import get_settings
from app.db import today
from app.deps import Me, Session, UserDep
from app.ledger import ACCOUNTS, ASSET_ACCOUNTS, EXPENSE_ACCOUNTS
from app.models import Customer, Employee, FixedAsset, PeriodClose, Shortage, Supplier
from app.schemas import Day, Id, In, Money, PayMethod, iso, period

router = APIRouter(prefix="/api/accounting", tags=["accounting"], dependencies=[UserDep])


# ---------------------------------------------------------------- umumiy ko'rinish


@router.get("/groups")
async def get_groups(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
):
    start, end, d1, d2 = period(date_from, date_to, 30)
    return {"from": iso(d1), "to": iso(d2), "groups": await bookkeeping.groups(session, start, end)}


@router.get("/overview")
async def overview(session: Session):
    """Buxgalteriya bosh sahifasi: nima qilingan, nima kutilmoqda."""
    cfg = await store.get(session, "accounting")
    shortages = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(Shortage.amount - Shortage.resolved), 0)).where(
                Shortage.status == "open"
            )
        )
    ).one()
    assets = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(FixedAsset.cost - FixedAsset.accumulated), 0)).where(
                FixedAsset.status == "active"
            )
        )
    ).one()
    doubtful, rows = await bookkeeping.doubtful_target(session, today(), int(cfg["doubtfulDays"]))
    last = await session.scalar(select(PeriodClose).order_by(PeriodClose.period.desc()).limit(1))
    prev = bookkeeping.prev_period(bookkeeping.period_of(today()))
    prepaid = int(
        await session.scalar(select(func.coalesce(func.sum(-Supplier.debt), 0)).where(Supplier.debt < 0)) or 0
    )
    emp = (0, 0)
    if get_settings().payroll_enabled:
        emp = (
            await session.execute(
                select(func.coalesce(func.sum(Employee.advance), 0), func.coalesce(func.sum(Employee.owed), 0))
            )
        ).one()
    return {
        "settings": cfg,
        "goodsAccount": await ledger.goods_account(session),
        "shortages": {"count": int(shortages[0]), "amount": int(shortages[1])},
        "assets": {"count": int(assets[0]), "residual": int(assets[1])},
        "doubtful": {"count": len(rows), "amount": doubtful},
        "supplierPrepaid": prepaid,
        "advances": int(emp[0]),
        "employeeDebts": int(emp[1]),
        "lastClose": {
            "period": last.period,
            "closedAt": iso(last.closed_at),
            "auto": last.auto,
            "summary": last.summary,
        }
        if last
        else None,
        "previousPeriod": prev,
        "previousClosed": bool(await session.get(PeriodClose, prev)),
    }


# ---------------------------------------------------------------- kamomadlar (5910)


class ResolveIn(In):
    kind: Literal["employee", "third", "expense"]
    amount: Money
    employee_id: Id | None = None
    party: str = Field(default="", max_length=160)
    note: str = Field(default="", max_length=200)


@router.get("/shortages")
async def shortages(session: Session, status: Literal["open", "closed", "all"] = "open"):
    stmt = select(Shortage).order_by(Shortage.created_at.desc()).limit(500)
    if status != "all":
        stmt = stmt.where(Shortage.status == status)
    items = [bookkeeping.shortage_out(s) for s in await session.scalars(stmt)]
    return {"items": items, "openTotal": sum(i["left"] for i in items if i["status"] == "open")}


@router.post("/shortages/{sid}/resolve")
async def resolve(sid: int, data: ResolveIn, session: Session, me: Me, request: Request):
    s = await session.get(Shortage, sid, with_for_update=True)
    if not s:
        raise HTTPException(404, "Kamomad topilmadi")
    await bookkeeping.resolve_shortage(
        session, s, data.kind, data.amount, me, employee_id=data.employee_id, party=data.party, note=data.note
    )
    record(session, request, "accounting.shortage", f"№{s.id}", {"kind": data.kind, "amount": data.amount})
    await session.commit()
    return bookkeeping.shortage_out(s)


# ---------------------------------------------------------------- asosiy vositalar (01xx / 0200)


class AssetIn(In):
    name: str = Field(min_length=2, max_length=160)
    inventory_no: str = Field(default="", max_length=40)
    account: Literal[ASSET_ACCOUNTS] = "0190"  # type: ignore[valid-type]
    expense_account: Literal[EXPENSE_ACCOUNTS] = "9420"  # type: ignore[valid-type]
    cost: Money
    salvage: Money = 0
    life_months: int = Field(default=60, ge=1, le=600)
    acquired_at: Day | None = None
    # Qanday olindi: pul bilan, yetkazib beruvchidan qarzga, yoki tizimgacha bor edi (boshlang'ich)
    source: Literal["cash", "card", "transfer", "bank", "supplier", "opening"] = "cash"
    supplier_id: Id | None = None
    accumulated: Money = 0  # faqat boshlang'ich: shu kungacha eskirgan qismi
    note: str = Field(default="", max_length=500)


class DisposeIn(In):
    price: Money = 0  # sotilgan bo'lsa — sotuv narxi
    method: PayMethod = "cash"
    note: str = Field(default="", max_length=200)


@router.get("/assets")
async def assets(session: Session):
    rows = list(await session.scalars(select(FixedAsset).order_by(FixedAsset.status, FixedAsset.acquired_at.desc())))
    items = [bookkeeping.asset_out(a) for a in rows]
    active = [i for i in items if i["status"] == "active"]
    return {
        "items": items,
        "accounts": [{"code": c, "name": ACCOUNTS[c][0]} for c in ASSET_ACCOUNTS],
        "totals": {
            "cost": sum(i["cost"] for i in active),
            "accumulated": sum(i["accumulated"] for i in active),
            "residual": sum(i["residual"] for i in active),
            "monthly": sum(min(i["monthly"], max(0, i["residual"] - i["salvage"])) for i in active),
        },
    }


@router.post("/assets", status_code=201)
async def asset_create(data: AssetIn, session: Session, me: Me, request: Request):
    if data.cost <= 0:
        raise HTTPException(422, "Qiymat 0 dan katta bo'lsin")
    if data.salvage >= data.cost:
        raise HTTPException(422, "Tugatish qiymati boshlang'ich qiymatdan kichik bo'lsin")
    if data.accumulated and data.source != "opening":
        raise HTTPException(422, "Eskirgan qism faqat boshlang'ich (avvaldan bor) vosita uchun kiritiladi")
    if data.accumulated > data.cost - data.salvage:
        raise HTTPException(422, "Eskirgan qism qiymatdan oshmasin")
    a = FixedAsset(
        name=data.name,
        inventory_no=data.inventory_no,
        account=data.account,
        expense_account=data.expense_account,
        cost=data.cost,
        salvage=data.salvage,
        life_months=data.life_months,
        acquired_at=data.acquired_at or today(),
        accumulated=data.accumulated,
        note=data.note,
        user_id=me.id,
    )
    session.add(a)
    await session.flush()
    label = f"Asosiy vosita qabul qilindi: {a.name}"
    if data.source == "opening":
        lines = [(a.account, a.cost, 0), ("0200", 0, a.accumulated), ("8710", 0, a.cost - a.accumulated)]
    elif data.source == "supplier":
        supplier = await session.get(Supplier, data.supplier_id) if data.supplier_id else None
        if not supplier:
            raise HTTPException(422, "Yetkazib beruvchini tanlang")
        lines = [(a.account, a.cost, 0), *bookkeeping.supplier_increase(supplier, a.cost)]
        label += f" ({supplier.name})"
    else:
        if me.role not in ("owner", "accountant"):
            raise HTTPException(403, "Ruxsat yo'q")
        shift = await ops.open_shift(session)
        ops.cash_move(session, method=data.source, amount=-a.cost, kind="asset", user_id=me.id, ref_type="asset",
                      ref_id=a.id, note=label, shift_id=shift.id if shift and data.source == "cash" else None)  # fmt: skip
        await ops.ensure_funds(session, data.source)
        lines = [(a.account, a.cost, 0), (ledger.money_account(data.source), 0, a.cost)]
    await ledger.post(session, "asset", a.id, label, lines, user_id=me.id)
    record(session, request, "accounting.asset", a.name, {"cost": a.cost, "source": data.source})
    await session.commit()
    return bookkeeping.asset_out(a)


@router.post("/assets/{aid}/dispose")
async def asset_dispose(aid: int, data: DisposeIn, session: Session, me: Me, request: Request):
    a = await session.get(FixedAsset, aid, with_for_update=True)
    if not a:
        raise HTTPException(404, "Topilmadi")
    residual = await bookkeeping.dispose_asset(session, a, me, price=data.price, method=data.method, note=data.note)
    record(session, request, "accounting.asset_dispose", a.name, {"residual": residual, "price": data.price})
    await session.commit()
    return bookkeeping.asset_out(a)


# ---------------------------------------------------------------- materiallar va inventar (1010 / 1080)


class MaterialUseIn(In):
    account: Literal["1010", "1080"]
    amount: Money
    expense_account: Literal[EXPENSE_ACCOUNTS] = "9420"  # type: ignore[valid-type]
    note: str = Field(default="", max_length=200)


@router.get("/materials")
async def materials(session: Session):
    bal = await bookkeeping.balances(session, None, ["1010", "1080"])
    return {"items": [{"code": c, "name": ACCOUNTS[c][0], "balance": bal.get(c, 0)} for c in ("1010", "1080")]}


@router.post("/materials/use")
async def material_use(data: MaterialUseIn, session: Session, me: Me, request: Request):
    """Material / inventar ishlatildi (sarflandi): Dt 94xx — Kt 1010/1080."""
    have = (await bookkeeping.balances(session, None, [data.account])).get(data.account, 0)
    if data.amount <= 0 or data.amount > have:
        raise HTTPException(422, f"{data.account} hisobida {max(have, 0):,} so'm bor".replace(",", " "))
    await ledger.post(
        session,
        "material",
        None,
        f"{ACCOUNTS[data.account][0]} sarflandi. {data.note}".strip(". "),
        [(data.expense_account, data.amount, 0), (data.account, 0, data.amount)],
        user_id=me.id,
    )
    record(session, request, "accounting.material", data.account, {"amount": data.amount})
    await session.commit()
    return await materials(session)


# ---------------------------------------------------------------- shubhali qarzlar (4910)


@router.get("/doubtful")
async def doubtful(session: Session):
    cfg = await store.get(session, "accounting")
    days = int(cfg["doubtfulDays"])
    total, rows = await bookkeeping.doubtful_target(session, today(), days)
    reserve = -(await bookkeeping.balances(session, None, ["4910"])).get("4910", 0)
    return {
        "days": days,
        "total": total,
        "reserve": reserve,
        "items": [
            {
                "id": c.id,
                "name": c.name,
                "phone": c.phone,
                "debt": c.debt,
                "overdue": getattr(c, "overdue", c.debt),
                "debtSince": iso(c.debt_since),
                "days": (today() - c.debt_since).days if c.debt_since else None,
            }
            for c in sorted(rows, key=lambda c: c.debt_since or today())
        ],
    }


@router.get("/aging")
async def receivables_aging(session: Session, format: str = "json"):
    """Debitorlik qarzining yoshi: 0–30 / 31–60 / 61–90 / 90+ kun (har nasiya cheki bo'yicha, FIFO)."""
    rows = await bookkeeping.aging(session, today())
    labels = [b[0] for b in bookkeeping.AGING_BUCKETS]
    items = [
        {
            "id": r["customer"].id,
            "name": r["customer"].name,
            "phone": r["customer"].phone,
            "debt": r["debt"],
            "buckets": r["buckets"],
            "oldest": max((p["days"] for p in r["parts"]), default=0),
            "parts": [{**p, "date": iso(p["date"])} for p in r["parts"]],
        }
        for r in rows
    ]
    totals = [sum(i["buckets"][k] for i in items) for k in range(len(labels))]
    if format == "xlsx":
        data = xlsx.workbook(
            "Debitorlar yoshi",
            ["Mijoz", "Telefon", "Qarz", *[f"{x} kun" for x in labels], "Eng eski, kun"],
            [[i["name"], i["phone"], i["debt"], *i["buckets"], i["oldest"]] for i in items],
            totals=["Jami", "", sum(i["debt"] for i in items), *totals, ""],
        )
        return xlsx.response(data, f"debitorlar-yoshi-{today():%Y-%m-%d}.xlsx")
    return {"buckets": labels, "totals": totals, "total": sum(totals), "items": items}


class BadDebtIn(In):
    note: str = Field(default="", max_length=200)


@router.post("/doubtful/{cid}/write-off")
async def bad_debt(cid: int, data: BadDebtIn, session: Session, me: Me, request: Request):
    if me.role != "owner":
        raise HTTPException(403, "Umidsiz qarzni faqat ega hisobdan chiqaradi")
    c = await session.get(Customer, cid, with_for_update=True)
    if not c:
        raise HTTPException(404, "Mijoz topilmadi")
    amount = await bookkeeping.write_off_bad_debt(session, c, me, data.note)
    record(session, request, "accounting.bad_debt", c.name, {"amount": amount})
    await session.commit()
    return {"ok": True, "amount": amount}


# ---------------------------------------------------------------- oy yopish


class CloseIn(In):
    period: str = Field(pattern=r"^\d{4}-\d{2}$")


@router.get("/closes")
async def closes(session: Session):
    rows = list(await session.scalars(select(PeriodClose).order_by(PeriodClose.period.desc()).limit(36)))
    return [
        {"period": r.period, "closedAt": iso(r.closed_at), "auto": r.auto, "summary": r.summary or {}} for r in rows
    ]


@router.post("/close")
async def close(data: CloseIn, session: Session, me: Me, request: Request):
    summary = await bookkeeping.close_month(session, data.period, me)
    record(session, request, "accounting.close", data.period, summary)
    await session.commit()
    return {"period": data.period, "summary": summary}


@router.post("/reopen")
async def reopen(data: CloseIn, session: Session, me: Me, request: Request):
    """Yopilgan oyni qayta ochish: tuzatish kiritilgach, oy yana yopiladi. Jurnalda kim va qachon ochgani qoladi."""
    if not await bookkeeping.reopen_month(session, data.period):
        raise HTTPException(404, "Bu oy yopilmagan")
    record(session, request, "accounting.reopen", data.period, {"by": me.username})
    await session.commit()
    return {"period": data.period, "reopened": True}


# ---------------------------------------------------------------- tayyor hisobot to'plami


@router.get("/pack")
async def pack(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: Literal["pdf", "xlsx"] = "pdf",
):
    """Buxgalteriya to'plami: 1-shakl, 2-shakl, aylanma-saldo, hisob guruhlari, kamomad, asosiy vositalar, soliqlar.
    Telegram botdagi «Buxgalteriya» hisobotining aynan o'zi."""
    from app.routers.service_reports import build

    d2 = date_to or today()
    d1 = date_from or d2.replace(day=1)
    r = await build(session, "bux", d1, d2)
    await session.close()
    if format == "xlsx":
        return xlsx.response(await asyncio.to_thread(reportdoc.to_xlsx, r), r.filename + ".xlsx")
    return Response(
        await asyncio.to_thread(reportdoc.to_pdf, r),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(r.filename + '.pdf')}"},
    )
