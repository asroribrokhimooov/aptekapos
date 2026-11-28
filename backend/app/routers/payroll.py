"""Ish haqi: xodimlar, oylik hisob-kitob (JShDS, ijtimoiy soliq), vedomost."""

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from app import ledger, store, xlsx
from app.audit import record
from app.db import now
from app.deps import Me, Session, UserDep
from app.models import CashMovement, Employee, PayrollLine, PayrollRun, User
from app.ops import percent
from app.schemas import Day, Id, In, Money, Phone, iso, month_bounds

router = APIRouter(prefix="/api/payroll", tags=["payroll"], dependencies=[UserDep])


class EmployeeIn(In):
    full_name: str = Field(min_length=1, max_length=160)
    position: str = Field(default="", max_length=120)
    salary: Money = 0
    pinfl: str = Field(default="", max_length=20)
    phone: Phone = ""
    user_id: Id | None = None
    hired_at: Day | None = None
    is_active: bool = True


class RunIn(In):
    period: str = Field(pattern=r"^\d{4}-\d{2}$")


class RunLineIn(In):
    id: Id
    base: Money | None = None
    bonus: Money | None = None
    deduction: Money | None = None


class RunLinesIn(In):
    lines: list[RunLineIn] = Field(max_length=2000)


def employee_out(e: Employee) -> dict:
    return {
        "id": e.id, "fullName": e.full_name, "position": e.position, "salary": e.salary, "pinfl": e.pinfl, "phone": e.phone,
        "userId": e.user_id, "balance": e.balance, "advance": e.advance, "owed": e.owed, "hiredAt": iso(e.hired_at), "isActive": e.is_active,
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
    # Yarmi yuqoriga yaxlitlanadi (Python round() 0.5 ni juftga yaxlitlaydi — soliqda bunday bo'lmaydi)
    line.pit = percent(line.gross, float(tax["pitRate"]))
    line.social = percent(line.gross, float(tax["socialRate"]))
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


async def _check_user(session, user_id: int | None) -> None:
    if user_id and not await session.get(User, user_id):
        raise HTTPException(404, "Bog'langan foydalanuvchi topilmadi")


@router.post("/employees", status_code=201)
async def employee_create(data: EmployeeIn, session: Session, request: Request):
    await _check_user(session, data.user_id)
    e = Employee(**data.model_dump())
    session.add(e)
    record(session, request, "employee.create", data.full_name, {"salary": data.salary})
    await session.commit()
    return employee_out(e)


@router.patch("/employees/{eid}")
async def employee_update(eid: int, data: EmployeeIn, session: Session, request: Request):
    e = await session.get(Employee, eid)
    if not e:
        raise HTTPException(404, "Topilmadi")
    await _check_user(session, data.user_id)
    changes = {}
    for k, v in data.model_dump().items():
        if getattr(e, k) != v:
            changes[k] = {
                "from": iso(getattr(e, k)) if k == "hired_at" else getattr(e, k),
                "to": iso(v) if k == "hired_at" else v,
            }
            setattr(e, k, v)
    if changes:
        record(session, request, "employee.update", e.full_name, {"changes": changes})
    await session.commit()
    return employee_out(e)


@router.get("/employees/{eid}")
async def employee_get(eid: int, session: Session):
    e = await session.get(Employee, eid)
    if not e:
        raise HTTPException(404, "Topilmadi")
    lines = await session.execute(
        select(PayrollLine.net, PayrollLine.gross, PayrollRun.period, PayrollRun.posted_at)
        .join(PayrollRun)
        .where(PayrollLine.employee_id == eid, PayrollRun.status == "posted")
        .order_by(PayrollRun.period.desc())
        .limit(500)
    )
    paid = await session.scalars(
        select(CashMovement).where(CashMovement.employee_id == eid).order_by(CashMovement.id.desc()).limit(500)
    )
    history = [
        {"date": iso(at), "label": f"Hisoblandi ({p})", "amount": net, "gross": gross}
        for net, gross, p, at in lines.all()
    ]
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
async def run_create(data: RunIn, session: Session, request: Request):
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
    record(session, request, "payroll.create", data.period, {"lines": len(r.lines)})
    await session.commit()
    return run_out(await session.get(PayrollRun, r.id, populate_existing=True))


@router.patch("/runs/{rid}")
async def run_update(rid: int, data: RunLinesIn, session: Session, request: Request):
    r = await session.get(PayrollRun, rid)
    if not r or r.status != "draft":
        raise HTTPException(409, "Faqat qoralamani o'zgartirish mumkin")
    tax = await store.get(session, "tax")
    by_id = {x.id: x for x in r.lines}
    for item in data.lines:
        line = by_id.get(item.id)
        if not line:
            continue
        for key in ("base", "bonus", "deduction"):
            if (v := getattr(item, key)) is not None:
                setattr(line, key, v)
        _calc(line, tax)
    _totals(r)
    record(session, request, "payroll.update", r.period, {"gross": r.gross_total})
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
    advances: list[tuple[Employee, int]] = []
    for line in r.lines:
        emp = await session.get(Employee, line.employee_id)
        emp.balance += line.net
        # Berilgan avans (4210) shu oylikdan avtomatik ushlanadi
        held = min(max(emp.advance, 0), max(line.net, 0))
        if held:
            emp.advance -= held
            emp.balance -= held
            advances.append((emp, held))
    start, end = month_bounds(r.period)
    entry_date = max(min(now(), end - timedelta(seconds=1)), start)
    await ledger.post(
        session, "payroll", r.id, f"Ish haqi {r.period}",
        [("9420", r.gross_total + r.social_total, 0), ("6710", 0, r.net_total), ("6410", 0, r.pit_total), ("6520", 0, r.social_total)],
        user_id=me.id, date=entry_date,
    )  # fmt: skip
    if advances:
        held_total = sum(v for _, v in advances)
        await ledger.post(
            session, "payroll", r.id, f"Avanslar ish haqidan ushlandi {r.period}: " + ", ".join(e.full_name for e, _ in advances),
            [("6710", held_total, 0), ("4210", 0, held_total)], user_id=me.id, date=entry_date,
        )  # fmt: skip
    r.status, r.posted_at = "posted", now()
    record(session, request, "payroll.post", r.period, {"gross": r.gross_total, "net": r.net_total})
    await session.commit()
    return run_out(r)


@router.delete("/runs/{rid}", status_code=204)
async def run_delete(rid: int, session: Session, request: Request):
    r = await session.get(PayrollRun, rid)
    if not r or r.status != "draft":
        raise HTTPException(409, "Faqat qoralamani o'chirish mumkin")
    record(session, request, "payroll.delete", r.period)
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
