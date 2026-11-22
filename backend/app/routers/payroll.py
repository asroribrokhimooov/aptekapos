"""Ish haqi: xodimlar, oylik hisob-kitob (JShDS, ijtimoiy soliq), vedomost."""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from app import ledger, store, xlsx
from app.audit import record
from app.db import now
from app.deps import Me, Session, UserDep
from app.models import CashMovement, Employee, PayrollLine, PayrollRun
from app.schemas import In, iso, month_bounds

router = APIRouter(prefix="/api/payroll", tags=["payroll"], dependencies=[UserDep])


class EmployeeIn(In):
    full_name: str = Field(min_length=1, max_length=160)
    position: str = ""
    salary: int = Field(default=0, ge=0)
    pinfl: str = ""
    phone: str = ""
    user_id: int | None = None
    hired_at: str | None = None
    is_active: bool = True


class RunIn(In):
    period: str = Field(pattern=r"^\d{4}-\d{2}$")


class RunLinesIn(In):
    lines: list[dict]  # [{id, bonus, deduction, base}]


def employee_out(e: Employee) -> dict:
    return {
        "id": e.id, "fullName": e.full_name, "position": e.position, "salary": e.salary, "pinfl": e.pinfl, "phone": e.phone,
        "userId": e.user_id, "balance": e.balance, "hiredAt": iso(e.hired_at), "isActive": e.is_active,
    }  # fmt: skip


def run_out(r: PayrollRun) -> dict:
    return {
        "id": r.id, "period": r.period, "status": r.status, "grossTotal": r.gross_total, "pitTotal": r.pit_total,
        "socialTotal": r.social_total, "netTotal": r.net_total, "createdAt": iso(r.created_at), "postedAt": iso(r.posted_at),
        "lines": [
            {"id": x.id, "employeeId": x.employee_id, "employee": x.employee.full_name, "position": x.employee.position, "base": x.base,
             "bonus": x.bonus, "deduction": x.deduction, "gross": x.gross, "pit": x.pit, "social": x.social, "net": x.net}
            for x in r.lines
        ],
    }  # fmt: skip


def _calc(line: PayrollLine, tax: dict) -> None:
    line.gross = max(0, line.base + line.bonus - line.deduction)
    line.pit = round(line.gross * float(tax["pitRate"]) / 100)
    line.social = round(line.gross * float(tax["socialRate"]) / 100)
    line.net = line.gross - line.pit


def _totals(r: PayrollRun) -> None:
    r.gross_total = sum(x.gross for x in r.lines)
    r.pit_total = sum(x.pit for x in r.lines)
    r.social_total = sum(x.social for x in r.lines)
    r.net_total = sum(x.net for x in r.lines)


@router.get("/employees")
async def employees(session: Session):
    return [
        employee_out(e)
        for e in await session.scalars(select(Employee).order_by(Employee.is_active.desc(), Employee.full_name))
    ]


@router.post("/employees", status_code=201)
async def employee_create(data: EmployeeIn, session: Session):
    e = Employee(
        **data.model_dump(exclude={"hired_at"}), hired_at=date.fromisoformat(data.hired_at) if data.hired_at else None
    )
    session.add(e)
    await session.commit()
    return employee_out(e)


@router.patch("/employees/{eid}")
async def employee_update(eid: int, data: EmployeeIn, session: Session):
    e = await session.get(Employee, eid)
    if not e:
        raise HTTPException(404, "Topilmadi")
    for k, v in data.model_dump(exclude={"hired_at"}).items():
        setattr(e, k, v)
    e.hired_at = date.fromisoformat(data.hired_at) if data.hired_at else None
    await session.commit()
    return employee_out(e)


@router.get("/employees/{eid}")
async def employee_get(eid: int, session: Session):
    e = await session.get(Employee, eid)
    if not e:
        raise HTTPException(404, "Topilmadi")
    lines = await session.scalars(
        select(PayrollLine)
        .join(PayrollRun)
        .where(PayrollLine.employee_id == eid, PayrollRun.status == "posted")
        .order_by(PayrollRun.period.desc())
    )
    paid = await session.scalars(
        select(CashMovement).where(CashMovement.employee_id == eid).order_by(CashMovement.id.desc())
    )
    history = [{"date": None, "label": "Hisoblandi", "amount": x.net, "gross": x.gross} for x in lines]
    return {
        **employee_out(e),
        "accruals": history,
        "payments": [
            {"date": iso(m.created_at), "amount": -m.amount, "method": m.method, "note": m.note} for m in paid
        ],
    }


@router.get("/runs")
async def runs(session: Session):
    return [run_out(r) for r in await session.scalars(select(PayrollRun).order_by(PayrollRun.period.desc()))]


@router.post("/runs", status_code=201)
async def run_create(data: RunIn, session: Session):
    month_bounds(data.period)
    if await session.scalar(select(PayrollRun).where(PayrollRun.period == data.period)):
        raise HTTPException(409, "Bu oy uchun vedomost bor")
    tax = await store.get(session, "tax")
    r = PayrollRun(period=data.period, lines=[])
    for e in await session.scalars(select(Employee).where(Employee.is_active.is_(True)).order_by(Employee.full_name)):
        line = PayrollLine(employee_id=e.id, base=e.salary, bonus=0, deduction=0)
        _calc(line, tax)
        r.lines.append(line)
    _totals(r)
    session.add(r)
    await session.commit()
    return run_out(await session.get(PayrollRun, r.id, populate_existing=True))


@router.patch("/runs/{rid}")
async def run_update(rid: int, data: RunLinesIn, session: Session):
    r = await session.get(PayrollRun, rid)
    if not r or r.status != "draft":
        raise HTTPException(409, "Faqat qoralamani o'zgartirish mumkin")
    tax = await store.get(session, "tax")
    by_id = {x.id: x for x in r.lines}
    for item in data.lines:
        line = by_id.get(int(item.get("id", 0)))
        if not line:
            continue
        for key in ("base", "bonus", "deduction"):
            if key in item and item[key] is not None:
                setattr(line, key, max(0, int(item[key])))
        _calc(line, tax)
    _totals(r)
    await session.commit()
    return run_out(r)


@router.post("/runs/{rid}/post")
async def run_post(rid: int, session: Session, me: Me, request: Request):
    """Dt 9420 (ish haqi + ijtimoiy soliq) — Kt 6710 (qo'lga), Kt 6410 (JShDS), Kt 6520 (ijtimoiy soliq)."""
    r = await session.get(PayrollRun, rid)
    if not r or r.status != "draft":
        raise HTTPException(409, "Vedomost qoralama emas")
    if not r.lines:
        raise HTTPException(422, "Vedomostda xodim yo'q")
    for line in r.lines:
        emp = await session.get(Employee, line.employee_id)
        emp.balance += line.net
    start, end = month_bounds(r.period)
    entry_date = min(now(), end - timedelta(seconds=1))
    await ledger.post(
        session, "payroll", r.id, f"Ish haqi {r.period}",
        [("9420", r.gross_total + r.social_total, 0), ("6710", 0, r.net_total), ("6410", 0, r.pit_total), ("6520", 0, r.social_total)],
        user_id=me.id, date=max(entry_date, start),
    )  # fmt: skip
    r.status, r.posted_at = "posted", now()
    record(session, request, "payroll.post", r.period, {"gross": r.gross_total, "net": r.net_total})
    await session.commit()
    return run_out(r)


@router.delete("/runs/{rid}", status_code=204)
async def run_delete(rid: int, session: Session):
    r = await session.get(PayrollRun, rid)
    if not r or r.status != "draft":
        raise HTTPException(409, "Faqat qoralamani o'chirish mumkin")
    await session.delete(r)
    await session.commit()


@router.get("/runs/{rid}.xlsx")
async def run_xlsx(rid: int, session: Session):
    r = await session.get(PayrollRun, rid)
    if not r:
        raise HTTPException(404, "Topilmadi")
    o = run_out(r)
    data = xlsx.workbook(
        f"Ish haqi {r.period}",
        ["Xodim", "Lavozim", "Oklad", "Mukofot", "Ushlanma", "Hisoblangan", "JShDS", "Qo'lga", "Ijtimoiy soliq"],
        [
            [
                x["employee"],
                x["position"],
                x["base"],
                x["bonus"],
                x["deduction"],
                x["gross"],
                x["pit"],
                x["net"],
                x["social"],
            ]
            for x in o["lines"]
        ],
        totals=["Jami", "", "", "", "", r.gross_total, r.pit_total, r.net_total, r.social_total],
    )
    return xlsx.response(data, f"ish-haqi-{r.period}.xlsx")
