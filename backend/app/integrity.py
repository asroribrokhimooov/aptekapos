"""Hisob-kitob tekshiruvi: tizimdagi har bir "jonli" qoldiq buxgalteriya jurnali bilan tiyinigacha mos kelishi shart.

Tekshiriladi:
  * jurnal: har bir provodkada debet = kredit;
  * kassa va bank: pul harakatlari yig'indisi = 5010 / 5110 hisoblari qoldig'i;
  * ombor: partiyalar qiymati = 2920 + 2810 hisoblari; partiya qoldig'i = uning harakatlari yig'indisi;
  * mijozlar qarzi = 4010, yetkazib beruvchilar qarzi = 6010 − 4310 (bo'nak), xodimlarga ish haqi qarzi = 6710;
  * xodimlar avansi = 4210, xodimlar qarzi = 4710, hal qilinmagan kamomadlar = 5910;
  * asosiy vositalar qiymati = 01xx, to'plangan eskirish = 0200.
"""

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.ledger import ASSET_ACCOUNTS, GOODS_ACCOUNTS
from app.models import (
    Batch,
    CashMovement,
    Customer,
    Employee,
    FixedAsset,
    JournalEntry,
    JournalLine,
    Sale,
    SaleLine,
    SaleReturn,
    SaleReturnLine,
    Shortage,
    StockMove,
    Supplier,
)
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

    # Qatorlar va to‘lovlarni har bir hujjat kesimida solishtiramiz.
    for doc, line, fk, key, label in (
        (Sale, SaleLine, SaleLine.sale_id, "sales", "Cheklar"),
        (SaleReturn, SaleReturnLine, SaleReturnLine.return_id, "refunds", "Qaytarishlar"),
    ):
        sums = select(
            fk.label("doc_id"),
            func.sum(line.total).label("total"),
            func.sum(line.cost).label("cost"),
            func.sum(line.vat).label("vat"),
        )
        if doc is Sale:
            sums = sums.add_columns(func.sum(line.discount).label("discount"))
        sums = sums.group_by(fk).subquery()
        stmt = select(func.count()).select_from(doc).outerjoin(sums, sums.c.doc_id == doc.id)
        problems = [
            sums.c.doc_id.is_(None),
            doc.total != sums.c.total,
            doc.cost_total != sums.c.cost,
            doc.vat_total != sums.c.vat,
            doc.total != doc.paid_cash + doc.paid_card + doc.paid_transfer + doc.paid_credit,
        ]
        if doc is Sale:
            refunded = (
                select(SaleReturn.sale_id, func.sum(SaleReturn.total).label("total"))
                .group_by(SaleReturn.sale_id).subquery()
            )
            stmt = stmt.outerjoin(refunded, refunded.c.sale_id == doc.id)
            problems.extend([
                doc.subtotal - doc.discount != doc.total,
                doc.discount != sums.c.discount,
                doc.paid_cash != doc.received_cash - doc.change,
                doc.returned_total != func.coalesce(refunded.c.total, 0),
                doc.returned_total > doc.total,
            ])
        bad = int(await session.scalar(stmt.where(or_(*problems))) or 0)
        items.append({
            **_item(key, label, bad, 0, "Summa, tannarx, QQS va to‘lovlar bo‘yicha farqli hujjatlar"),
            "count": True,
        })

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
    items.append(
        _item(
            "transit",
            "Yo'ldagi pul (karta/o'tkazma)",
            int(money.get("transit", 0)),
            bal.get("5710", 0),
            "Pul harakatlari ↔ 5710 hisobi",
        )
    )

    batches = (await session.execute(select(Batch.id, Batch.qty_left, Batch.unit_cost))).all()
    stock_value = sum(value_of(q, c) for _, q, c in batches)
    items.append(
        _item(
            "stock",
            "Ombor qiymati (tannarx)",
            stock_value,
            sum(bal.get(c, 0) for c in GOODS_ACCOUNTS),
            "Partiyalar qiymati ↔ 2920 / 2810 hisoblari",
        )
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
        _item(
            "suppliers",
            "Yetkazib beruvchilarga qarz (bo'nak ayirilgan)",
            payable,
            -bal.get("6010", 0) - bal.get("4310", 0),
            "Yetkazib beruvchilar ↔ 6010 − 4310",
        )
    )
    if get_settings().payroll_enabled:
        emp = (
            await session.execute(
                select(
                    func.coalesce(func.sum(Employee.balance), 0),
                    func.coalesce(func.sum(Employee.advance), 0),
                    func.coalesce(func.sum(Employee.owed), 0),
                )
            )
        ).one()
        items.append(_item("salary", "Xodimlarga ish haqi qarzi", int(emp[0]), -bal.get("6710", 0), "Xodimlar ↔ 6710"))
        items.append(_item("advance", "Xodimlarga berilgan avans", int(emp[1]), bal.get("4210", 0), "Xodimlar ↔ 4210"))
        items.append(
            _item("owed", "Xodimlarning qarzi (qarz, kamomad)", int(emp[2]), bal.get("4710", 0), "Xodimlar ↔ 4710")
        )
    shortages = int(
        await session.scalar(
            select(func.coalesce(func.sum(Shortage.amount - Shortage.resolved), 0)).where(Shortage.status == "open")
        )
        or 0
    )
    items.append(_item("shortage", "Hal qilinmagan kamomadlar", shortages, bal.get("5910", 0), "Kamomadlar ↔ 5910"))
    assets = (
        await session.execute(
            select(
                func.coalesce(func.sum(FixedAsset.cost), 0), func.coalesce(func.sum(FixedAsset.accumulated), 0)
            ).where(FixedAsset.status == "active")
        )
    ).one()
    items.append(
        _item(
            "assets",
            "Asosiy vositalar (boshlang'ich qiymat)",
            int(assets[0]),
            sum(bal.get(c, 0) for c in ASSET_ACCOUNTS),
            "Vositalar ro'yxati ↔ 01xx",
        )
    )
    items.append(_item("depreciation", "To'plangan eskirish", int(assets[1]), -bal.get("0200", 0), "Vositalar ↔ 0200"))

    return {"ok": all(i["ok"] for i in items), "items": items}
