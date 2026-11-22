"""Hisob-kitob tekshiruvi: tizimdagi har bir "jonli" qoldiq buxgalteriya jurnali bilan tiyinigacha mos kelishi shart.

Tekshiriladi:
  * jurnal: har bir provodkada debet = kredit;
  * kassa va bank: pul harakatlari yig'indisi = 5010 / 5110 hisoblari qoldig'i;
  * ombor: partiyalar qiymati = 2900 hisobi; partiya qoldig'i = uning harakatlari yig'indisi;
  * mijozlar qarzi = 4010, yetkazib beruvchilar qarzi = 6010, xodimlarga ish haqi qarzi = 6710.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Batch, CashMovement, Customer, Employee, JournalEntry, JournalLine, StockMove, Supplier
from app.stock import value_of


async def _balances(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(
        select(JournalLine.account, func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0)).group_by(
            JournalLine.account
        )
    )
    return {a: int(v) for a, v in rows.all()}


def _item(key: str, label: str, system: int, ledger: int, hint: str) -> dict:
    return {
        "key": key,
        "label": label,
        "system": system,
        "ledger": ledger,
        "diff": system - ledger,
        "ok": system == ledger,
        "hint": hint,
    }


async def check(session: AsyncSession) -> dict:
    bal = await _balances(session)
    items: list[dict] = []

    unbalanced = (
        await session.execute(
            select(JournalEntry.id)
            .join(JournalLine)
            .group_by(JournalEntry.id)
            .having(func.sum(JournalLine.debit) != func.sum(JournalLine.credit))
        )
    ).all()
    totals = (
        await session.execute(
            select(func.coalesce(func.sum(JournalLine.debit), 0), func.coalesce(func.sum(JournalLine.credit), 0))
        )
    ).one()
    items.append(
        {
            "key": "journal",
            "label": "Jurnal: debet = kredit",
            "system": int(totals[0]),
            "ledger": int(totals[1]),
            "diff": int(totals[0]) - int(totals[1]),
            "ok": not unbalanced and totals[0] == totals[1],
            "hint": f"{len(unbalanced)} ta muvozanatsiz provodka" if unbalanced else "Barcha provodkalar muvozanatda",
        }
    )

    money = dict(
        (
            await session.execute(
                select(CashMovement.account, func.coalesce(func.sum(CashMovement.amount), 0)).group_by(
                    CashMovement.account
                )
            )
        ).all()
    )
    items.append(
        _item(
            "cash", "Kassa (naqd pul)", int(money.get("cash", 0)), bal.get("5010", 0), "Pul harakatlari ↔ 5010 hisobi"
        )
    )
    items.append(
        _item(
            "bank",
            "Bank / karta hisobi",
            int(money.get("bank", 0)),
            bal.get("5110", 0),
            "Pul harakatlari ↔ 5110 hisobi",
        )
    )

    batches = (await session.execute(select(Batch.id, Batch.qty_left, Batch.unit_cost))).all()
    stock_value = sum(value_of(q, c) for _, q, c in batches)
    items.append(
        _item("stock", "Ombor qiymati (tannarx)", stock_value, bal.get("2900", 0), "Partiyalar qiymati ↔ 2900 hisobi")
    )

    moved = dict(
        (await session.execute(select(StockMove.batch_id, func.sum(StockMove.qty)).group_by(StockMove.batch_id))).all()
    )
    bad_batches = [bid for bid, q, _ in batches if int(moved.get(bid) or 0) != q]
    items.append(
        {
            "key": "moves",
            "label": "Partiya qoldiqlari = harakatlar",
            "system": len(batches) - len(bad_batches),
            "ledger": len(batches),
            "diff": -len(bad_batches),
            "ok": not bad_batches,
            "hint": f"{len(bad_batches)} ta partiyada farq"
            if bad_batches
            else f"{len(batches)} ta partiya tekshirildi",
            "count": True,
        }
    )

    receivable = int(await session.scalar(select(func.coalesce(func.sum(Customer.debt), 0))) or 0)
    items.append(
        _item("customers", "Mijozlar qarzi (nasiya)", receivable, bal.get("4010", 0), "Mijozlar kartochkasi ↔ 4010")
    )
    payable = int(await session.scalar(select(func.coalesce(func.sum(Supplier.debt), 0))) or 0)
    items.append(
        _item("suppliers", "Yetkazib beruvchilarga qarz", payable, -bal.get("6010", 0), "Yetkazib beruvchilar ↔ 6010")
    )
    salaries = int(await session.scalar(select(func.coalesce(func.sum(Employee.balance), 0))) or 0)
    items.append(_item("salary", "Xodimlarga ish haqi qarzi", salaries, -bal.get("6710", 0), "Xodimlar ↔ 6710"))

    return {"ok": all(i["ok"] for i in items), "items": items}
