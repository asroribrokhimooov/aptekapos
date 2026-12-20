"""Asosiy operatsiyalar: kirim, sotuv, qaytarish, hisobdan chiqarish, inventarizatsiya, pul harakati.

Har bir funksiya sessiyaga yozadi va provodka qiladi; commit'ni chaqiruvchi endpoint qiladi
(shunda xato bo'lsa hammasi birga bekor bo'ladi).
"""

import math
import uuid
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from app import acquiring, bookkeeping, ledger, notify, store
from app.config import get_settings
from app.db import now, today
from app.ledger import BANK, CASH, GOODS, TRANSIT, money_account, split_vat
from app.models import (
    Barcode,
    Batch,
    CashMovement,
    Customer,
    Employee,
    ExpenseCategory,
    JournalEntry,
    JournalLine,
    MarkingCode,
    Product,
    ProductUnit,
    Purchase,
    PurchaseLine,
    Sale,
    SaleLine,
    SaleLineBatch,
    SaleReturn,
    SaleReturnLine,
    Shift,
    StockCount,
    StockCountLine,
    StockMove,
    Supplier,
    User,
    Writeoff,
    WriteoffLine,
)
from app.money import gross_dividend, percent
from app.money import share as _share
from app.schemas import MAX_MONEY, MAX_PRICE
from app.stock import allocate, change_cost, move, value_of

MAX_STOCK = 1_000_000_000  # bitta partiya miqdori (asosiy birlikda)


def round_price(value: float | Fraction, step: int) -> int:
    if step <= 1:
        return int(math.ceil(value))
    return int(math.ceil(value / step) * step)


async def open_shift(session: AsyncSession) -> Shift | None:
    return await session.scalar(select(Shift).where(Shift.status == "open").order_by(Shift.id.desc()).limit(1))


async def require_shift(session: AsyncSession) -> Shift:
    shift = await open_shift(session)
    if not shift:
        raise HTTPException(409, "Smena ochilmagan. Avval smenani oching")
    return shift


def cash_move(
    session: AsyncSession,
    *,
    method: str,
    amount: int,
    kind: str,
    shift_id: int | None = None,
    user_id: int | None = None,
    ref_type: str = "",
    ref_id: int | None = None,
    note: str = "",
    group_id: str | None = None,
    account: str | None = None,
    **extra,
) -> None:
    """account: cash | bank | transit (karta/o'tkazma bilan tushgan, bankka hali o'tmagan pul — 5710)."""
    if not amount:
        return
    session.add(
        CashMovement(
            account=account or ("cash" if method == "cash" else "bank"),
            method=method,
            amount=amount,
            kind=kind,
            shift_id=shift_id,
            user_id=user_id,
            ref_type=ref_type,
            ref_id=ref_id,
            note=note[:300],
            group_id=group_id,
            **extra,
        )
    )


ACCOUNT_NAMES = {"cash": "Kassada (naqd)", "bank": "Bank hisobida", "transit": "Yo'ldagi pulda (karta/o'tkazma)"}
LEDGER_OF = {"cash": CASH, "bank": BANK, "transit": TRANSIT}


def _sum(v: int) -> str:
    return f"{v:,}".replace(",", " ")


async def ensure_funds(session: AsyncSession, method: str, account: str | None = None) -> None:
    """Pul chiqimidan keyin qoldiq manfiy bo'lib qolmasligi shart: yo'q pulni sarflab bo'lmaydi."""
    account = account or ("cash" if method == "cash" else "bank")
    await session.flush()
    balance = await session.scalar(
        select(func.coalesce(func.sum(CashMovement.amount), 0)).where(CashMovement.account == account)
    )
    if balance < 0:
        raise HTTPException(
            409,
            f"{ACCOUNT_NAMES[account]} pul yetarli emas: {_sum(-balance)} so'm yetmayapti. "
            "Pul haqiqatda bor bo'lsa, avval «Pul qo'shish» orqali qoldiqni kiriting.",
        )


# ================================================================ KIRIM


async def post_purchase(
    session: AsyncSession, p: Purchase, user: User, *, paid_now: int = 0, pay_method: str = "cash"
) -> Purchase:
    if p.status != "draft":
        raise HTTPException(409, "Bu kirim allaqachon o'tkazilgan")
    if not p.lines:
        raise HTTPException(422, "Kirimda tovar yo'q")
    if p.kind == "purchase" and p.supplier_id:
        vendor = await session.get(Supplier, p.supplier_id)
        if not vendor or not vendor.is_active:
            raise HTTPException(422, "Faol yetkazib beruvchini tanlang")
        if p.doc_number:
            duplicate = select(Purchase.number).where(
                Purchase.supplier_id == p.supplier_id, Purchase.id != p.id,
                Purchase.status == "posted", func.lower(Purchase.doc_number) == p.doc_number.lower(),
            )
            if p.doc_date:
                duplicate = duplicate.where(
                    (Purchase.doc_date == p.doc_date) | Purchase.doc_date.is_(None)
                )
            prior = await session.scalar(duplicate)
            if prior:
                raise HTTPException(409, f"Bu hujjat avval kirim qilingan ({prior}). Hujjat raqami va sanani tekshiring")
    tax = await store.get(session, "tax")
    stock_cfg = await store.get(session, "stock")
    vat_mode = tax["regime"] == "vat"
    total = vat_total = net_total = 0
    batches: list[tuple[Batch, int]] = []
    for line in p.lines:
        if line.qty <= 0 or line.cost < 0:
            raise HTTPException(422, "Miqdor va narx musbat bo'lishi kerak")
        if p.kind == "purchase" and line.expiry and line.expiry < today():
            # Muddati o'tgan dorini yetkazib beruvchidan qabul qilish taqiqlanadi. Boshlang'ich qoldiqda ruxsat:
            # u allaqachon javonda turibdi va hisobga olinib, hisobdan chiqarilishi kerak.
            raise HTTPException(
                422, f"Muddati o'tgan tovar kirim qilinmaydi ({line.expiry:%d.%m.%Y}) — yetkazib beruvchiga qaytaring"
            )
        line.total = line.qty * line.cost
        qty_base = line.qty * line.factor
        if line.total > MAX_MONEY or qty_base > MAX_STOCK:
            raise HTTPException(422, "Miqdor yoki summa juda katta — kiritilgan raqamlarni tekshiring")
        line_vat = split_vat(line.total, line.vat_rate) if vat_mode else 0
        net = line.total - line_vat
        total += line.total
        vat_total += line_vat
        net_total += net
        batch = Batch(
            product_id=line.product_id,
            purchase_line_id=line.id,
            supplier_id=p.supplier_id,
            batch_no=line.batch_no,
            expiry=line.expiry,
            qty_in=qty_base,
            qty_left=qty_base,
            unit_cost=net / qty_base,
            received_at=now(),
        )
        batches.append((batch, net))
    if total > MAX_MONEY:
        raise HTTPException(422, "Kirim jami ruxsat etilgan summadan oshdi")
    if not 0 <= paid_now <= total or (p.kind == "opening" and paid_now):
        raise HTTPException(422, "To‘lov kirim summasidan oshmasin. Boshlang‘ich qoldiqqa to‘lov kiritilmaydi")
    session.add_all([b for b, _ in batches])
    await session.flush()
    for batch, net in batches:
        kind = "opening" if p.kind == "opening" else "purchase"
        move(session, batch, batch.qty_in, net, kind, "purchase", p.id, user.id)
    p.price_changes = await _update_prices(session, p, stock_cfg)  # jurnal (audit) uchun — bazaga yozilmaydi
    p.total, p.vat_total = total, vat_total
    p.status, p.posted_at = "posted", now()

    who = p.supplier.name if p.supplier else ("Boshlang'ich qoldiq" if p.kind == "opening" else "Yetkazib beruvchisiz")
    if p.kind == "opening":
        await ledger.post(
            session,
            "purchase",
            p.id,
            f"Boshlang'ich qoldiq {p.number}",
            # Dastlabki qoldiqning QQS i tizimgacha hisobga olingan — ikkinchi marta zachyot qilinmaydi (4410 ga tushmaydi)
            [(GOODS, net_total, 0), ("8710", 0, net_total)],
            user_id=user.id,
        )
    elif p.supplier_id:
        supplier = await session.get(Supplier, p.supplier_id)
        await ledger.post(
            session,
            "purchase",
            p.id,
            f"Kirim {p.number}: {who}",
            [(GOODS, net_total, 0), ("4410", vat_total, 0), *bookkeeping.supplier_increase(supplier, total)],
            user_id=user.id,
        )
        if paid_now:
            await supplier_payment(
                session,
                supplier,
                paid_now,
                pay_method,
                user,
                note=f"Kirim {p.number} uchun",
                ref=("purchase", p.id),
            )
    else:
        if paid_now and paid_now != total:
            raise HTTPException(422, "Yetkazib beruvchisiz kirim to'liq to'lanishi kerak")
        account = money_account(pay_method)
        await ledger.post(
            session,
            "purchase",
            p.id,
            f"Kirim {p.number} (naqd xarid)",
            [(GOODS, net_total, 0), ("4410", vat_total, 0), (account, 0, total)],
            user_id=user.id,
        )
        shift = await open_shift(session)
        cash_move(
            session,
            method=pay_method,
            amount=-total,
            kind="purchase",
            shift_id=shift.id if shift and pay_method == "cash" else None,
            user_id=user.id,
            ref_type="purchase",
            ref_id=p.id,
            note=f"Kirim {p.number}",
        )
        await ensure_funds(session, pay_method)
    return p


async def _update_prices(session: AsyncSession, p: Purchase, cfg: dict) -> list[dict]:
    """Yangi sotuv narxi berilgan bo'lsa — shu birlikka; narxi 0 bo'lgan birliklarga ustama bilan avtomatik."""
    ids = {line.product_id for line in p.lines}
    names = dict((await session.execute(select(Product.id, Product.name).where(Product.id.in_(ids)))).all())
    by_product: dict[int, list[ProductUnit]] = {}
    for u in await session.scalars(select(ProductUnit).where(ProductUnit.product_id.in_(ids))):
        by_product.setdefault(u.product_id, []).append(u)
    old = {u.id: u.price for units in by_product.values() for u in units}
    step = int(cfg.get("priceRound") or 1)
    markup = Fraction(str(cfg.get("defaultMarkupPct") or 0))
    for line in p.lines:
        units = by_product.get(line.product_id, [])
        if line.sale_price:
            for u in units:
                if u.name == line.unit_name and u.factor == line.factor:
                    u.price = line.sale_price
            base_price = Fraction(line.sale_price, line.factor)
        else:
            base_price = Fraction(line.cost, line.factor) * (1 + markup / 100)
        for u in units:
            if u.price == 0:
                u.price = round_price(base_price * u.factor, step)
                if u.price > MAX_PRICE:
                    raise HTTPException(422, "Avtomatik sotuv narxi juda katta. Birlik narxini qo‘lda belgilang")
    return [
        {"field": f"Sotuv narxi: {names.get(pid, '')} ({u.name})", "from": old[u.id], "to": u.price}
        for pid, units in by_product.items()
        for u in units
        if old[u.id] != u.price
    ]


async def create_opening_purchase(session: AsyncSession, lines: list[dict], user: User, note: str = "") -> Purchase:
    from app.store import next_number

    p = Purchase(
        number=await next_number(session, "purchase", "K-"), kind="opening", note=note, user_id=user.id, lines=[]
    )
    for line in lines:
        p.lines.append(PurchaseLine(**line))
    session.add(p)
    await session.flush()
    await session.refresh(p, ["supplier"])
    return await post_purchase(session, p, user)


async def cancel_purchase(session: AsyncSession, p: Purchase, user: User) -> None:
    if p.status != "posted":
        raise HTTPException(409, "Faqat o'tkazilgan kirimni bekor qilish mumkin")
    batches = list(
        await session.scalars(select(Batch).where(Batch.purchase_line_id.in_([line.id for line in p.lines])))
    )
    ids = [b.id for b in batches]
    # Sanoqda ortiqcha topilib qoldiq tiklansa ham avvalgi chiqim QQSi qayta yechilmasin.
    if any(b.qty_left != b.qty_in for b in batches) or await session.scalar(
        select(StockMove.id).where(StockMove.batch_id.in_(ids), StockMove.kind.in_(("writeoff", "supplier_return"))).limit(1)
    ):
        raise HTTPException(
            409,
            "Bu kirimdagi tovar sotilgan yoki harakatlangan — bekor qilib bo'lmaydi. Yetkazib beruvchiga qaytarishdan foydalaning",
        )
    if await session.scalar(
        select(StockCountLine.id)
        .join(StockCount, StockCount.id == StockCountLine.count_id)
        .where(StockCountLine.batch_id.in_(ids), StockCount.status == "open")
        .limit(1)
    ):
        raise HTTPException(409, "Bu kirim partiyasi ochiq inventarizatsiyada. Avval sanoqni yakunlang yoki bekor qiling")
    net_total = 0
    for b in batches:
        cost = change_cost(b, b.qty_left, 0)
        net_total += cost
        move(session, b, -b.qty_left, -cost, "cancel", "purchase", p.id, user.id)
        b.qty_left = 0
    # Kirimda hisobga olingan QQS (boshlang'ich qoldiqda — nol)
    vat = int(
        await session.scalar(
            select(func.coalesce(func.sum(JournalLine.debit - JournalLine.credit), 0))
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
            .where(JournalEntry.ref_type == "purchase", JournalEntry.ref_id == p.id, JournalLine.account == "4410")
        )
        or 0
    )
    amount = net_total + vat
    debit: list[tuple[str, int, int]] = []
    if p.kind == "opening":
        debit = [("8710", amount, 0)]
    elif p.supplier_id:
        supplier = await session.get(Supplier, p.supplier_id)
        debit = bookkeeping.supplier_decrease(supplier, amount)
    else:
        # Pul qaysi usulda to'langan bo'lsa (naqd/karta/o'tkazma) — o'sha hisobga qaytadi
        paid = await session.scalar(
            select(CashMovement).where(
                CashMovement.ref_type == "purchase", CashMovement.ref_id == p.id, CashMovement.amount < 0
            )
        )
        method = paid.method if paid else "cash"
        debit = [(money_account(method), amount, 0)]
        shift = await open_shift(session)
        cash_move(
            session,
            method=method,
            amount=amount,
            kind="purchase",
            shift_id=shift.id if shift and method == "cash" else None,
            user_id=user.id,
            ref_type="purchase",
            ref_id=p.id,
            note=f"Kirim {p.number} bekor qilindi",
        )
    await ledger.post(
        session,
        "purchase",
        p.id,
        f"Kirim {p.number} bekor qilindi",
        [*debit, (GOODS, 0, net_total), ("4410", 0, vat)],
        user_id=user.id,
    )
    p.status = "cancelled"


# ================================================================ SOTUV


@dataclass
class CartLine:
    product_id: int
    unit_id: int
    qty: int
    price: int | None = None
    discount: int = 0
    marking_codes: list[str] = field(default_factory=list)
    expected_price: int | None = None


@dataclass
class Payments:
    cash: int = 0
    card: int = 0
    transfer: int = 0
    credit: int = 0


async def create_sale(
    session: AsyncSession,
    user: User,
    lines: list[CartLine],
    payments: Payments,
    *,
    customer_id: int | None = None,
    expected_acquiring: dict | None = None,
    discount: int = 0,
    discount_pct: float | None = None,
    note: str = "",
    approved_by: User | None = None,
) -> Sale:
    """discount_pct=None — mijozning doimiy chegirmasi qo'llanadi; 0 — chegirma berilmagan."""
    if not lines:
        raise HTTPException(422, "Savat bo'sh")
    shift = await require_shift(session)
    pos = await store.get(session, "pos")
    tax = await store.get(session, "tax")
    # Soddalashtirilgan QQS (vat_simple): QQS solinadigan tovarlar bitta pasaytirilgan stavkada, kirim QQS hisobga olinmaydi
    vat_mode = tax["regime"] in ("vat", "vat_simple")
    simple_rate = int(tax.get("simpleVatRate", 6))
    privileged = approved_by is not None

    customer = await session.get(Customer, customer_id) if customer_id else None
    if customer_id and not customer:
        raise HTTPException(404, "Mijoz topilmadi")
    if customer and not customer.is_active:
        raise HTTPException(409, f"«{customer.name}» arxivga olingan mijoz — avval uni faollashtiring")

    sale = Sale(
        number=await store.next_number(session, "sale", "", 7),
        shift_id=shift.id,
        user_id=user.id,
        customer_id=customer_id,
        note=note,
        lines=[],
    )
    # Barcha tovarlar bitta so'rovda (har qator uchun alohida emas)
    products = {
        p.id: p for p in await session.scalars(select(Product).where(Product.id.in_({cl.product_id for cl in lines})))
    }
    built: list[tuple[SaleLine, Product, int]] = []
    overrides: list[dict] = []
    seen_codes: set[str] = set()
    subtotal = line_discounts = 0
    for cl in lines:
        product = products.get(cl.product_id)
        if not product or not product.is_active:
            raise HTTPException(404, "Tovar topilmadi yoki faol emas")
        unit = next((u for u in product.units if u.id == cl.unit_id), None)
        if not unit:
            raise HTTPException(422, f"«{product.name}»: birlik noto'g'ri")
        if cl.qty <= 0:
            raise HTTPException(422, f"«{product.name}»: miqdor musbat bo'lishi kerak")
        if cl.expected_price is not None and cl.expected_price != unit.price:
            raise HTTPException(409, f"{product.name} narxi o‘zgardi. Savatni yangilang va summani tekshiring.")
        price = unit.price
        if cl.price is not None and cl.price != unit.price:
            if not (pos["allowPriceEdit"] or privileged):
                raise HTTPException(403, "Narxni o'zgartirish uchun ega yoki menejer ruxsati kerak")
            price = cl.price
            overrides.append({"field": f"{product.name} ({unit.name})", "from": unit.price, "to": price})
        if price <= 0:
            raise HTTPException(422, f"«{product.name}» ({unit.name}) uchun narx belgilanmagan")
        gross = price * cl.qty
        if subtotal + gross > MAX_MONEY:
            raise HTTPException(422, "Chegirmagacha bo‘lgan chek summasi juda katta")
        if cl.discount < 0 or cl.discount > gross:
            raise HTTPException(422, f"«{product.name}»: chegirma noto'g'ri")
        codes = [c.replace(chr(29), "").strip() for c in cl.marking_codes if c.strip()]
        if codes and not product.marked:
            raise HTTPException(422, f"«{product.name}» markirovkalangan tovar emas — kod skanerlanmasin")
        if codes:
            # DataMatrix ichidagi GTIN (01 + 14 raqam) shu tovarning shtrix-kodiga mos bo'lishi kerak
            own = {b.code for b in await session.scalars(select(Barcode).where(Barcode.product_id == product.id))}
            for c in codes:
                if c.startswith("01") and len(c) > 16 and own and not own.intersection(gtin_variants(c[2:16])):
                    raise HTTPException(422, f"«{product.name}»: markirovka kodi boshqa tovarga tegishli ({c[2:16]})")
        if product.marked and pos["markingRequired"]:
            biggest = max(u.factor for u in product.units)
            need = (cl.qty * unit.factor + biggest - 1) // biggest
            if len(codes) != need:
                raise HTTPException(422, f"«{product.name}»: markirovka kodlari sonini tekshiring ({len(codes)}/{need})")
        if len(set(codes)) != len(codes) or seen_codes.intersection(codes):
            raise HTTPException(422, "Bir xil markirovka kodi ikki marta skanerlangan")
        seen_codes.update(codes)
        line = SaleLine(
            product_id=product.id,
            name=product.name,
            unit_name=unit.name,
            factor=unit.factor,
            qty=cl.qty,
            price=price,
            discount=cl.discount,
            total=gross - cl.discount,
            vat_rate=(product.vat_rate if tax["regime"] == "vat" else simple_rate if product.vat_rate else 0)
            if vat_mode
            else 0,
            ikpu_code=product.ikpu_code,
            package_code=product.package_code,
            marking_codes=codes,
            withdrawal=withdrawal_text(product),
            batches=[],
        )
        subtotal += gross
        line_discounts += cl.discount
        built.append((line, product, unit.factor))

    # Chek chegirmasi (summa yoki foiz) qatorlarga mutanosib taqsimlanadi
    after_lines = subtotal - line_discounts
    if discount_pct is None:
        discount_pct = customer.discount_pct if customer and not discount else 0
    extra = discount + percent(after_lines, discount_pct)
    if extra < 0 or extra > after_lines:
        raise HTTPException(422, "Chegirma noto'g'ri")
    total_discount = line_discounts + extra
    if total_discount and not privileged:
        limit = float(pos["cashierMaxDiscountPct"] or 0)
        if customer and customer.discount_pct:
            limit = max(limit, customer.discount_pct)
        # Yaxlitlash hisobiga 1 so'mlik ortiqcha — chegaradan oshish emas
        if total_discount > math.ceil(subtotal * limit / 100):
            raise HTTPException(403, f"Chegirma {limit:g}% dan oshdi — ega yoki menejer ruxsati kerak")
    if extra:
        # Jamlangan ulush: qatorlar yig'indisi chegirmaga aynan teng, har qatorga adolatli bo'linadi
        done = given = 0
        for line, _, _ in built:
            done += line.total
            share = _share(extra, done, after_lines) - given
            given += share
            line.discount += share
            line.total -= share

    total = sum(line.total for line, _, _ in built)
    if total > MAX_MONEY:
        raise HTTPException(422, "Chek summasi juda katta — miqdor va narxni tekshiring")
    # To'lovlar
    if min(payments.cash, payments.card, payments.transfer, payments.credit) < 0:
        raise HTTPException(422, "To'lov summasi manfiy bo'lishi mumkin emas")
    non_cash = payments.card + payments.transfer + payments.credit
    if non_cash > total:
        raise HTTPException(422, f"Karta/o'tkazma/nasiya summasi chek summasidan ({_sum(total)}) oshmasin")
    if payments.cash + non_cash < total:
        raise HTTPException(422, f"To'lov yetarli emas: {_sum(total - payments.cash - non_cash)} so'm kam")
    change = payments.cash + non_cash - total
    cash_net = payments.cash - change
    if payments.credit:
        if not customer:
            raise HTTPException(422, "Nasiyaga sotish uchun mijozni tanlang")
        cfg = await store.get(session, "customers")
        limit = customer.credit_limit or cfg["defaultCreditLimit"]
        if limit and customer.debt + payments.credit > limit and not privileged:
            raise HTTPException(403, f"Mijozning qarz limiti ({_sum(limit)} so'm) oshadi — ruxsat kerak")

    card, transfer = payments.card, payments.transfer
    if card or transfer:
        cfg = await store.get(session, "acquiring")
        expected = expected_acquiring or {}
        if (
            cfg["feePayer"] != expected.get("feePayer", "pharmacy")
            or (expected and card and cfg["cardFee"] != expected["cardFee"])
            or (expected and transfer and cfg["transferFee"] != expected["transferFee"])
        ):
            raise HTTPException(409, "Komissiya sozlamasi o‘zgardi. Summani tekshirib, qayta tasdiqlang")
        sale.acquiring = acquiring.quote(cfg, card, transfer)
        gross = {part["method"]: part["amount"] for part in sale.acquiring}
        card, transfer = gross.get("card", 0), gross.get("transfer", 0)
        surcharge = card + transfer - payments.card - payments.transfer
        if subtotal + surcharge > MAX_MONEY:
            raise HTTPException(422, "Komissiya bilan chek summasi juda katta. Stavkani tekshiring")
        if surcharge:
            # Chegirmadan keyingi qatorlarga taqsimlash QQS va qisman qaytarishda jami summani saqlaydi.
            done = given = 0
            for line, _, _ in built:
                done += line.total
                portion = _share(surcharge, done, total) - given
                given += portion
                line.total += portion
            subtotal += surcharge
            total += surcharge

    sale.subtotal, sale.discount, sale.total = subtotal, total_discount, total
    sale.paid_cash, sale.received_cash, sale.change = cash_net, payments.cash, change
    sale.paid_card, sale.paid_transfer, sale.paid_credit = card, transfer, payments.credit
    sale.approved_by = approved_by.id if approved_by else None
    session.add(sale)
    await session.flush()

    cost_total = vat_total = 0
    for line, product, factor in built:
        line.vat = split_vat(line.total, line.vat_rate)
        sale.lines.append(line)
        await session.flush()
        taken = await allocate(session, product.id, line.qty * factor, name=product.name)
        line.cost = sum(t.cost for t in taken)
        for t in taken:
            line.batches.append(SaleLineBatch(batch_id=t.batch.id, qty=t.qty, unit_cost=t.batch.unit_cost))
            move(session, t.batch, -t.qty, -t.cost, "sale", "sale", sale.id, user.id)
        for code in line.marking_codes:
            existing = await session.scalar(select(MarkingCode).where(MarkingCode.code == code))
            if existing and existing.status == "sold":
                raise HTTPException(409, f"Markirovka kodi allaqachon sotilgan: {code[:40]}")
            if existing:
                existing.status, existing.line_id, existing.product_id = "sold", line.id, product.id
            else:
                session.add(MarkingCode(code=code, product_id=product.id, line_id=line.id))
        cost_total += line.cost
        vat_total += line.vat
    sale.cost_total, sale.vat_total = cost_total, vat_total

    fiscal_cfg = await store.get(session, "fiscal")
    # API — chek serverga yuboriladi (natija kutiladi); ERA terminali — QR skanerlash yoqilgan bo'lsagina navbatda turadi
    tracked = fiscal_cfg["mode"] == "api" or (fiscal_cfg["mode"] == "manual" and fiscal_cfg["requireScan"])
    sale.fiscal_status = "pending" if tracked else "none"

    # Pul harakati
    common = {
        "shift_id": shift.id,
        "user_id": user.id,
        "ref_type": "sale",
        "ref_id": sale.id,
        "note": f"Chek {sale.number}",
    }
    cash_move(session, method="cash", amount=cash_net, kind="sale", **common)
    # Karta/o'tkazma puli avval «yo'lda» (5710): bank ko'chirmasi kelganda (yoki smena yopilganda) 5110 ga o'tadi
    for part in sale.acquiring or []:
        cash_move(
            session, method=part["method"], amount=part["amount"], kind="sale", account="transit",
            acquiring_rate=part["rate"], **common,
        )
    if payments.credit:
        if customer.debt <= 0:
            customer.debt_since = today()
        customer.debt += payments.credit

    # Provodkalar: Dt 5010/5710/4010 — Kt 9020 (+ Kt 6412 QQS); Dt 9120 — Kt 2900
    await ledger.post(
        session,
        "sale",
        sale.id,
        f"Sotuv, chek {sale.number}",
        [
            (CASH, cash_net, 0),
            (TRANSIT, card + transfer, 0),
            ("4010", payments.credit, 0),
            ("9020", 0, total - vat_total),
            ("6412", 0, vat_total),
            ("9120", cost_total, 0),
            (GOODS, 0, cost_total),
        ],
        user_id=user.id,
    )
    sale.price_overrides = overrides  # jurnal (audit) uchun — bazaga yozilmaydi
    return sale


@dataclass
class Refund:
    """Qaytariladigan pulning qismlari."""

    cash: int = 0
    card: int = 0
    transfer: int = 0
    credit: int = 0  # mijoz qarzidan ayiriladi

    @property
    def method(self) -> str:
        used = [m for m in REFUND_METHODS if getattr(self, m)]
        return used[0] if len(used) == 1 else "mixed" if used else "cash"


REFUND_METHODS = ("cash", "card", "transfer", "credit")


async def refund_split(session: AsyncSession, sale: Sale, total: int, method: str, *, void: bool = False) -> Refund:
    """Qaytariladigan summa qanday bo'linadi.

    Nasiyaga sotilgan qism avval mijoz qarzidan ayiriladi (olinmagan pul qo'lga berilmaydi), qolgani tanlangan usulda.
    Bekor qilishda (void) pul aynan qanday to'langan bo'lsa, shunday qaytadi. Mijoz qarzini allaqachon to'lagan
    bo'lsa, nasiya qismi naqd qaytariladi — qarz hech qachon minusga tushmaydi.
    """
    customer = await session.get(Customer, sale.customer_id) if sale.customer_id else None
    owed = max(customer.debt, 0) if customer else 0
    if method == "credit" and not void:
        if not customer:
            raise HTTPException(422, "Chekda mijoz yo'q — nasiyadan ayirib bo'lmaydi")
        if total > owed:
            raise HTTPException(
                422,
                f"Mijoz qarzi {_sum(owed)} so'm, qaytarish esa {_sum(total)} so'm. Naqd, karta yoki o'tkazmani tanlang — "
                "nasiya qismi qarzdan o'zi ayiriladi",
            )
        return Refund(credit=total)
    already = await session.scalar(
        select(func.coalesce(func.sum(SaleReturn.paid_credit), 0)).where(SaleReturn.sale_id == sale.id)
    )
    credit = min(total, max(0, sale.paid_credit - int(already or 0)), owed)
    if void:
        return Refund(sale.paid_cash + sale.paid_credit - credit, sale.paid_card, sale.paid_transfer, credit)
    split = Refund(credit=credit)
    setattr(split, "cash" if method == "credit" else method, total - credit)
    return split


async def create_return(
    session: AsyncSession,
    sale: Sale,
    user: User,
    items: list[tuple[int, int]] | None,
    method: str,
    reason: str,
    *,
    approved_by: User | None = None,
    void: bool = False,
) -> SaleReturn:
    """items: [(sale_line_id, qty)]; None — hammasi. Pul qanday qaytishi — `refund_split`."""
    if sale.status in ("void", "returned"):
        raise HTTPException(409, "Bu chek to'liq qaytarilgan yoki bekor qilingan")
    if method not in REFUND_METHODS:
        raise HTTPException(422, "Qaytarish usuli noto'g'ri")
    if void and any(line.returned_qty for line in sale.lines):
        raise HTTPException(409, "Chekda qaytarish bor — bekor qilib bo‘lmaydi")
    by_id = {line.id: line for line in sale.lines}
    if items is None:
        items = [(line.id, line.qty - line.returned_qty) for line in sale.lines if line.qty > line.returned_qty]
    if not items:
        raise HTTPException(422, "Qaytariladigan tovar tanlanmagan")
    if len({key for key, _ in items}) != len(items):
        raise HTTPException(422, "Bir chek qatori ikki marta tanlangan")
    ret = SaleReturn(
        number=await store.next_number(session, "return", "V-", 6),
        sale_id=sale.id,
        user_id=user.id,
        approved_by=approved_by.id if approved_by else None,
        method=method,
        reason=reason,
        is_void=void,
        lines=[],
    )
    session.add(ret)
    await session.flush()
    total = vat_total = cost_total = 0
    for line_id, qty in items:
        line = by_id.get(line_id)
        if not line:
            raise HTTPException(404, "Chek qatori topilmadi")
        if qty <= 0 or qty > line.qty - line.returned_qty:
            raise HTTPException(422, f"«{line.name}»: qaytariladigan miqdor noto'g'ri")
        # Jamlangan ulush farqi: bir necha qismli qaytarish yig'indisi har doim qator summasiga (va QQS ga) teng chiqadi
        before_qty, after_qty = line.returned_qty, line.returned_qty + qty
        amount = _share(line.total, after_qty, line.qty) - _share(line.total, before_qty, line.qty)
        vat = _share(line.vat, after_qty, line.qty) - _share(line.vat, before_qty, line.qty)
        base_left = qty * line.factor
        cost = 0
        for lb in sorted(line.batches, key=lambda x: -x.id):
            if base_left <= 0:
                break
            back = min(lb.qty - lb.returned, base_left)
            if back <= 0:
                continue
            batch = await session.get(Batch, lb.batch_id, options=[lazyload(Batch.product)])
            before = batch.qty_left
            batch.qty_left += back
            lb.returned += back
            base_left -= back
            c = change_cost(batch, before, batch.qty_left)
            cost += c
            move(session, batch, back, c, "return", "return", ret.id, user.id)
        if base_left:
            raise HTTPException(409, "Partiya miqdori chek bilan mos emas. Ombor harakatlarini tekshiring")
        line.returned_qty += qty
        released = []
        if line.marking_codes:
            # Hali qaytarilmagan kodlardan (oldingi qisman qaytarishda belgilanganlarini qayta olmaslik)
            sold = list(
                await session.scalars(
                    select(MarkingCode).where(
                        MarkingCode.line_id == line.id,
                        MarkingCode.code.in_(line.marking_codes),
                        MarkingCode.status == "sold",
                    )
                )
            )
            order = {c: i for i, c in enumerate(line.marking_codes)}
            sold.sort(key=lambda m: order.get(m.code, 0))
            # Qisman sotilgan qadoq to‘liq qaytmaguncha uning kodi band.
            release = len(sold) if line.returned_qty >= line.qty else max(
                0, len(sold) - math.ceil(len(line.marking_codes) * (line.qty - line.returned_qty) / line.qty)
            )
            for mc in sold[:release]:
                mc.status = "returned"
                released.append(mc.code)
        ret.lines.append(
            SaleReturnLine(
                line_id=line.id, name=line.name, unit_name=line.unit_name, qty=qty, total=amount, vat=vat, cost=cost,
                marking_codes=released,
            )
        )
        total += amount
        vat_total += vat
        cost_total += cost
    ret.total, ret.vat_total, ret.cost_total = total, vat_total, cost_total
    sale.returned_total += total
    fully = all(line.returned_qty >= line.qty for line in sale.lines)
    sale.status = "void" if void and fully else "returned" if fully else "partial_return"
    # Fiskal: asl chek fiskal apparatda urilgan bo'lsa — qaytarish ham urilishi kerak.
    # Urilmagan chek bekor qilinsa — fiskal apparatda qilinadigan ish yo'q.
    if sale.fiscal_status == "done":
        ret.fiscal_status = "pending"
    elif void and sale.fiscal_status in ("pending", "error"):
        sale.fiscal_status, sale.fiscal_error = "none", ""

    split = await refund_split(session, sale, total, method, void=void)
    shift = await require_shift(session) if split.cash else await open_shift(session)
    ret.shift_id = shift.id if shift else None
    ret.method = split.method
    ret.paid_cash, ret.paid_card, ret.paid_transfer, ret.paid_credit = (
        split.cash,
        split.card,
        split.transfer,
        split.credit,
    )
    if split.credit:
        customer = await session.get(Customer, sale.customer_id)
        customer.debt -= split.credit
        if customer.debt <= 0:
            customer.debt_since = None
    from_account = {"cash": 0, "bank": 0, "transit": 0}
    for m in ("cash", "card", "transfer"):
        if amount := getattr(split, m):
            # Karta/o'tkazmaga qaytarish: pul hali yo'lda bo'lsa — o'sha yerdan (ekvayring keyingi o'tkazmadan ayiradi)
            acc_kind = "cash" if m == "cash" else await refund_account(session, m, amount, sale.id)
            from_account[acc_kind] += amount
            cash_move(
                session,
                method=m,
                amount=-amount,
                kind="refund",
                shift_id=shift.id if shift else None,
                user_id=user.id,
                ref_type="return",
                ref_id=ret.id,
                note=f"Qaytarish {ret.number} (chek {sale.number})",
                account=acc_kind,
            )
            await ensure_funds(session, m, acc_kind)
    await ledger.post(
        session,
        "return",
        ret.id,
        f"{'Bekor qilish' if void else 'Qaytarish'} {ret.number}, chek {sale.number}",
        [
            ("9040", total - vat_total, 0),
            ("6412", vat_total, 0),
            (CASH, 0, from_account["cash"]),
            (BANK, 0, from_account["bank"]),
            (TRANSIT, 0, from_account["transit"]),
            ("4010", 0, split.credit),
            (GOODS, cost_total, 0),
            ("9120", 0, cost_total),
        ],
        user_id=user.id,
    )
    cfg = await store.get(session, "notify")
    if (void and cfg["onVoid"]) or (cfg["bigReturn"] and total >= cfg["bigReturn"]):
        who = notify.esc(user.full_name or user.username)
        title = "❌ Chek bekor qilindi" if void else "↩️ Katta qaytarish"
        ret.alert = (  # tranzaksiya saqlangandan keyin yuboriladi (router)
            f"<b>{title}</b>\nChek: {sale.number}\nSumma: {notify.money(total)}\nKassir: {who}\n"
            f"Sabab: {notify.esc(reason) or '—'}"
        )
    return ret


# ================================================================ PUL OPERATSIYALARI

KINDS = {
    "expense": "Xarajat",
    "customer_payment": "Mijoz qarzini to'ladi",
    "supplier_payment": "Yetkazib beruvchiga to'lov",
    "encashment": "Inkassatsiya (kassadan bankka)",
    "bank_cash": "Bankdan kassaga naqd olindi",
    "withdrawal": "Egasi oldi",
    "deposit": "Kassaga pul qo'shildi",
    "salary": "Ish haqi to'lovi",
    "tax": "Soliq to'lovi",
    "other_income": "Boshqa daromad",
    "advance": "Xodimga avans (4210)",
    "employee_loan": "Xodimga qarz berildi (4710)",
    "employee_repay": "Xodim qarzini qaytardi (4710)",
    "material": "Material / inventar xaridi (1010, 1080)",
    "debtor_out": "Turli debitorga pul berildi (4810)",
    "debtor_in": "Debitordan pul qaytdi (4810)",
    "claim_in": "Kamomad summasi undirildi (4860)",
}
MATERIAL_ACCOUNTS = {"1010": "Xom ashyo va materiallar", "1080": "Inventar va xo'jalik jihozlari"}
TAX_ACCOUNTS = {k: v for k, v in ledger.TAX_SUB.items() if k != "inps"} | {"inps": "6521"}


async def account_balance(session: AsyncSession, account: str, method: str | None = None) -> int:
    await session.flush()
    stmt = select(func.coalesce(func.sum(CashMovement.amount), 0)).where(CashMovement.account == account)
    if method:
        stmt = stmt.where(CashMovement.method == method)
    return int(await session.scalar(stmt) or 0)


async def refund_account(session: AsyncSession, method: str, amount: int, sale_id: int) -> str:
    if await account_balance(session, "transit", method) < amount:
        return "bank"
    # O‘tkazib bo‘lingan chek qaytarilsa, imkon qadar boshqa chekning komissiyasini saqlaymiz.
    own = await session.scalar(select(CashMovement.id).where(
        acquiring.pending(method), CashMovement.ref_type == "sale", CashMovement.ref_id == sale_id,
    ))
    return "transit" if own or await account_balance(session, "bank") < amount else "bank"


async def settle_transit(
    session: AsyncSession, user: User, method: str, received: int | None = None, *, note: str = ""
) -> dict:
    """Yo'ldagi pul (5710) bankka tushdi: Dt 5110 (tushgan) + Dt 9410 (ekvayring komissiyasi) — Kt 5710.
    received berilmasa — tushum paytida saqlangan foiz bo‘yicha hisoblanadi."""
    if method not in ("card", "transfer"):
        raise HTTPException(422, "Usul: karta yoki o'tkazma")
    have = await account_balance(session, "transit", method)
    if have <= 0:
        return {"method": method, "amount": 0, "received": 0, "fee": 0}
    if received is None:
        received = have - await acquiring.pending_fee(session, method)
    if not 0 <= received <= have:
        raise HTTPException(422, f"Bankka tushgan summa 0 dan {have:,} so'mgacha bo'lsin".replace(",", " "))
    fee = have - received
    group = str(uuid.uuid4())
    label = "karta" if method == "card" else "o'tkazma"
    # Ichki o‘tkazma ikki tomonda ham sof summada, haqiqiy bank ushlanmasi alohida xarajat.
    if fee:
        cash_move(
            session, method=method, amount=-fee, kind="expense", user_id=user.id, group_id=group,
            ref_type="acquiring", category_id=await acquiring.category_id(session), account="transit",
            note=f"Ekvayring ({label}) · {_sum(have)} − {_sum(received)} = {_sum(fee)}. {note}".rstrip(),
        )
    cash_move(session, method=method, amount=-received, kind="settle", user_id=user.id, group_id=group,
              note=note or f"Bankka o'tdi ({label})", account="transit")  # fmt: skip
    cash_move(session, method="bank", amount=received, kind="settle", user_id=user.id, group_id=group,
              note=note or f"Ekvayring: {label}" + (f", komissiya {fee:,}".replace(",", " ") if fee else ""))  # fmt: skip
    await ledger.post(
        session,
        "cash",
        None,
        f"Yo'ldagi pul bankka tushdi ({label})" + (f", komissiya {fee}" if fee else ""),
        [(BANK, received, 0), ("9410", fee, 0), (TRANSIT, 0, have)],
        user_id=user.id,
    )
    return {"method": method, "amount": have, "received": received, "fee": fee}


async def supplier_payment(
    session,
    supplier: Supplier,
    amount: int,
    method: str,
    user: User,
    *,
    note: str = "",
    ref: tuple[str, int] | None = None,
    group_id: str | None = None,
) -> None:
    shift = await open_shift(session)
    lines = bookkeeping.supplier_decrease(supplier, amount)
    cash_move(
        session, method=method, amount=-amount, kind="supplier_payment", shift_id=shift.id if shift and method == "cash" else None,
        user_id=user.id, supplier_id=supplier.id, group_id=group_id, note=note or supplier.name, ref_type=ref[0] if ref else "", ref_id=ref[1] if ref else None,
    )  # fmt: skip
    await ensure_funds(session, method)
    await ledger.post(
        session,
        "cash",
        None,
        f"To'lov: {supplier.name}" + (" (bo'nak)" if lines[1][1] else ""),
        [*lines, (money_account(method), 0, amount)],
        user_id=user.id,
    )


async def cash_operation(
    session: AsyncSession,
    user: User,
    kind: str,
    amount: int,
    method: str = "cash",
    *,
    category_id: int | None = None,
    customer_id: int | None = None,
    supplier_id: int | None = None,
    employee_id: int | None = None,
    tax_type: str | None = None,
    account: str | None = None,
    note: str = "",
    vat: int = 0,
    request_id: str | None = None,
) -> str:
    if not get_settings().payroll_enabled and (
        kind in {"salary", "advance", "employee_loan", "employee_repay"}
        or (kind == "tax" and tax_type in {"pit", "inps", "social"})
    ):
        raise HTTPException(422, "Ish haqi moduli o‘chirilgan")
    if kind not in KINDS:
        raise HTTPException(422, "Operatsiya turi noto'g'ri")
    if amount <= 0:
        raise HTTPException(422, "Summa musbat bo'lishi kerak")
    if method not in ("cash", "card", "transfer", "bank"):
        raise HTTPException(422, "To'lov usuli noto'g'ri")
    if user.role == "cashier":
        if kind not in ("expense", "customer_payment", "deposit"):
            raise HTTPException(403, "Kassir faqat xarajat, mijoz to'lovi va kassaga qo'shishni kirita oladi")
        if method != "cash" and kind != "customer_payment":
            raise HTTPException(403, "Kassir xarajat va pul qo'shishni faqat naqd kirita oladi")
        if method == "bank":
            raise HTTPException(403, "Kassir bank hisobi bilan ishlay olmaydi")
    shift = await open_shift(session)
    if user.role == "cashier":
        if not shift:
            raise HTTPException(409, "Smena ochilmagan")
        if kind == "expense":
            moved = await session.scalar(
                select(func.coalesce(func.sum(CashMovement.amount), 0))
                .where(CashMovement.shift_id == shift.id, CashMovement.account == "cash")
            )
            if amount > shift.opening_cash + int(moved or 0):
                raise HTTPException(409, "Smena kassasida naqd pul yetarli emas")
    shift_id = shift.id if shift and (method == "cash" or kind == "customer_payment") else None
    acc = money_account(method)
    group = request_id or str(uuid.uuid4())
    if vat and kind != "expense":
        raise HTTPException(422, "Xarajat QQSini faqat xarajat amalida kiriting")
    base = {"user_id": user.id, "shift_id": shift_id, "group_id": group}

    if kind == "expense":
        cat = await session.get(ExpenseCategory, category_id) if category_id else None
        if not cat or not cat.is_active:
            raise HTTPException(422, "Xarajat turini tanlang")
        if vat:
            if (await store.get(session, "tax"))["regime"] != "vat":
                raise HTTPException(422, "Kirim QQS faqat QQS to'lovchi (umumbelgilangan) rejimda hisobga olinadi")
            if not 0 < vat < amount:
                raise HTTPException(422, "QQS summasi xarajat summasidan kichik bo'lsin")
        cash_move(session, method=method, amount=-amount, kind=kind, category_id=cat.id, note=note or cat.name, **base)
        await ledger.post(
            session,
            "cash",
            None,
            f"Xarajat: {cat.name}" + (f" (QQS {vat})" if vat else "") + f". {note}".rstrip(". "),
            # Hisob-faktura bilan olingan xizmat (ijara, kommunal): QQS 4410 ga — sotuv QQS idan ayiriladi
            [(cat.account, amount - vat, 0), ("4410", vat, 0), (acc, 0, amount)],
            user_id=user.id,
        )
    elif kind == "customer_payment":
        customer = await session.get(Customer, customer_id) if customer_id else None
        if not customer:
            raise HTTPException(422, "Mijozni tanlang")
        if amount > customer.debt:
            raise HTTPException(
                422, f"Mijoz qarzi {customer.debt:,} so'm — undan ko'p olib bo'lmaydi".replace(",", " ")
            )
        customer.debt -= amount
        if customer.debt <= 0:
            customer.debt_since = None
        # Terminal (karta) yoki Click/Payme orqali — pul avval yo'lda (5710), bank hisobiga to'g'ridan — 5110
        via = "transit" if method in ("card", "transfer") else None
        cash_move(
            session,
            method=method,
            amount=amount,
            kind=kind,
            customer_id=customer.id,
            note=note or customer.name,
            account=via,
            acquiring_rate=acquiring.rate_for(await store.get(session, "acquiring"), method) if via else None,
            **base,
        )
        await ledger.post(
            session,
            "cash",
            None,
            f"Qarz to'lovi: {customer.name}",
            [(TRANSIT if via else acc, amount, 0), ("4010", 0, amount)],
            user_id=user.id,
        )
    elif kind == "supplier_payment":
        supplier = await session.get(Supplier, supplier_id) if supplier_id else None
        if not supplier:
            raise HTTPException(422, "Yetkazib beruvchini tanlang")
        await supplier_payment(session, supplier, amount, method, user, note=note, group_id=group)
    elif kind == "bank_cash":
        if method != "bank":
            raise HTTPException(422, "Naqd pul bank hisobidan olinadi")
        cash_move(session, method="bank", amount=-amount, kind=kind, note=note or "Kassaga olindi", **base)
        cash_move(session, method="cash", amount=amount, kind=kind, note=note or "Bankdan olindi",
                  user_id=user.id, shift_id=shift.id if shift else None, group_id=group)
        await ledger.post(
            session, "cash", None, f"Bankdan kassaga. {note}".strip(". "),
            [(CASH, amount, 0), (BANK, 0, amount)], user_id=user.id,
        )
    elif kind == "encashment":
        if method != "cash":
            raise HTTPException(422, "Inkassatsiya — kassadagi naqd puldan")
        cash_move(session, method="cash", amount=-amount, kind=kind, note=note or "Bankka topshirildi", **base)
        cash_move(
            session, method="bank", amount=amount, kind=kind, note=note or "Kassadan", user_id=user.id, group_id=group
        )
        await ledger.post(
            session,
            "cash",
            None,
            "Inkassatsiya: kassadan hisob raqamga",
            [(BANK, amount, 0), (CASH, 0, amount)],
            user_id=user.id,
        )
    elif kind == "withdrawal":
        tax = await store.get(session, "tax")
        if tax.get("entity", "llc") == "llc":
            # MChJ: egasi olgan pul — dividend. Qo'lga berilgan summa (amount) soliq ushlangandan keyingisi:
            # e'lon: Dt 8710 — Kt 6610 (yalpi); to'lov: Dt 6610 — Kt 6416 (dividend solig'i) + Kt kassa/bank (qo'lga)
            rate = float(tax.get("dividendRate", 5.0))
            if not 0 <= rate < 100:
                raise HTTPException(422, "Dividend solig‘i 100% dan kichik bo‘lishi kerak")
            gross = gross_dividend(amount, rate)
            if gross > MAX_MONEY:
                raise HTTPException(422, "Yalpi dividend summasi juda katta")
            withheld = gross - amount
            cash_move(session, method=method, amount=-amount, kind=kind,
                      note=note or f"Dividend (yalpi {gross:,}, soliq {withheld:,})".replace(",", " "), **base)  # fmt: skip
            await ledger.post(session, "cash", None, f"Dividend e'lon qilindi (yalpi). {note}".strip(". "),
                              [("8710", gross, 0), ("6610", 0, gross)], user_id=user.id)  # fmt: skip
            await ledger.post(
                session,
                "cash",
                None,
                f"Dividend to'landi: qo'lga {amount}, dividend solig'i {withheld} ({rate:g}%)",
                [("6610", gross, 0), ("6416", 0, withheld), (acc, 0, amount)],
                user_id=user.id,
            )
        else:
            # YaTT: tadbirkorning shaxsiy ehtiyoji uchun olgan puli — soliq solinmaydi, kapitaldan kamayadi
            cash_move(session, method=method, amount=-amount, kind=kind, note=note or "Egasi oldi (YaTT)", **base)
            await ledger.post(
                session,
                "cash",
                None,
                f"Egasi oldi (YaTT, shaxsiy ehtiyoj). {note}".strip(". "),
                [("8710", amount, 0), (acc, 0, amount)],
                user_id=user.id,
            )
    elif kind == "deposit":
        cash_move(session, method=method, amount=amount, kind=kind, note=note or "Kassaga qo'shildi", **base)
        await ledger.post(
            session,
            "cash",
            None,
            f"Mablag' qo'shildi. {note}".strip(),
            # Egasining qo'shgan puli — kapitalga ulush (8330), foyda (8710) bilan aralashmaydi
            [(acc, amount, 0), ("8330", 0, amount)],
            user_id=user.id,
        )
    elif kind == "salary":
        emp = await session.get(Employee, employee_id) if employee_id else None
        if not emp:
            raise HTTPException(422, "Xodimni tanlang")
        if amount > max(emp.balance, 0):
            raise HTTPException(
                422,
                f"{emp.full_name}ga hisoblangan va to'lanmagan ish haqi {max(emp.balance, 0):,} so'm. "
                "Ortig'ini oldindan berish uchun «Avans» turini tanlang (keyingi oylikdan ushlanadi).".replace(
                    ",", " "
                ),
            )
        emp.balance -= amount
        cash_move(
            session, method=method, amount=-amount, kind=kind, employee_id=emp.id, note=note or emp.full_name, **base
        )
        await ledger.post(
            session,
            "cash",
            None,
            f"Ish haqi: {emp.full_name}",
            [("6710", amount, 0), (acc, 0, amount)],
            user_id=user.id,
        )
    elif kind == "tax":
        if tax_type not in TAX_ACCOUNTS:
            raise HTTPException(422, "Soliq turini tanlang")
        cash_move(session, method=method, amount=-amount, kind=kind, tax_type=tax_type, note=note, **base)
        await ledger.post(
            session,
            "cash",
            None,
            f"Soliq to'lovi ({tax_type}). {note}".strip(),
            [(TAX_ACCOUNTS[tax_type], amount, 0), (acc, 0, amount)],
            user_id=user.id,
        )
    elif kind == "other_income":
        cash_move(session, method=method, amount=amount, kind=kind, note=note, **base)
        await ledger.post(
            session,
            "cash",
            None,
            f"Boshqa daromad. {note}".strip(),
            [(acc, amount, 0), ("9390", 0, amount)],
            user_id=user.id,
        )
    elif kind in ("advance", "employee_loan", "employee_repay"):
        emp = await session.get(Employee, employee_id) if employee_id else None
        if not emp:
            raise HTTPException(422, "Xodimni tanlang")
        if kind == "employee_repay" and amount > emp.owed:
            raise HTTPException(
                422, f"Xodim qarzi {emp.owed:,} so'm — undan ko'p qabul qilib bo'lmaydi".replace(",", " ")
            )
        acc_code, sign, title = {
            "advance": ("4210", -1, "Avans"),
            "employee_loan": ("4710", -1, "Xodimga qarz"),
            "employee_repay": ("4710", 1, "Xodim qarzini qaytardi"),
        }[kind]
        if kind == "advance":
            emp.advance += amount
        else:
            emp.owed += -sign * amount
        cash_move(
            session,
            method=method,
            amount=sign * amount,
            kind=kind,
            employee_id=emp.id,
            note=note or emp.full_name,
            **base,
        )
        lines = [(acc_code, amount, 0), (acc, 0, amount)] if sign < 0 else [(acc, amount, 0), (acc_code, 0, amount)]
        await ledger.post(
            session, "cash", None, f"{title}: {emp.full_name}. {note}".strip(". "), lines, user_id=user.id
        )
    elif kind == "material":
        if account not in MATERIAL_ACCOUNTS:
            raise HTTPException(422, "Material yoki inventar hisobini tanlang (1010 / 1080)")
        cash_move(session, method=method, amount=-amount, kind=kind, note=note or MATERIAL_ACCOUNTS[account], **base)
        await ledger.post(session, "cash", None, f"{MATERIAL_ACCOUNTS[account]} sotib olindi. {note}".strip(". "),
                          [(account, amount, 0), (acc, 0, amount)], user_id=user.id)  # fmt: skip
    elif kind in ("debtor_out", "debtor_in", "claim_in"):
        code = "4860" if kind == "claim_in" else "4810"
        if kind != "debtor_out":
            have = (await bookkeeping.balances(session, None, [code])).get(code, 0)
            if amount > have:
                raise HTTPException(
                    422, f"{code} hisobida {max(have, 0):,} so'm bor — undan ko'p olib bo'lmaydi".replace(",", " ")
                )
        out = kind == "debtor_out"
        cash_move(
            session, method=method, amount=-amount if out else amount, kind=kind, note=note or KINDS[kind], **base
        )
        await ledger.post(session, "cash", None, f"{KINDS[kind]}. {note}".strip(". "),
                          [(code, amount, 0), (acc, 0, amount)] if out else [(acc, amount, 0), (code, 0, amount)],
                          user_id=user.id)  # fmt: skip
    if kind not in ("customer_payment", "deposit", "other_income", "employee_repay", "debtor_in", "claim_in"):
        await ensure_funds(session, method)
    return group


async def post_shift_difference(session: AsyncSession, shift: Shift, user: User) -> int:
    """Yopilgan smenadagi kassa farqini hisobga o'tkazadi — shundan keyin tizimdagi naqd pul sanalganiga mos keladi.

    Kamomad: Dt 5910 — Kt 5010 (keyin aybdorga yoki xarajatga); ortiqcha: Dt 5010 — Kt 9390. O'zi avtomatik o'tmaydi: kassir sanashda adashgan
    bo'lishi mumkin, shuning uchun ega/menejer/buxgalter tasdiqlaydi.
    """
    if shift.status != "closed":
        raise HTTPException(409, "Smena hali yopilmagan")
    if not shift.difference:
        raise HTTPException(409, "Bu smenada farq yo'q")
    if shift.difference_posted:
        raise HTTPException(409, "Bu smenaning farqi allaqachon hisobga o'tkazilgan")
    diff = shift.difference
    label = f"Smena №{shift.number}: {'kamomad' if diff < 0 else 'ortiqcha'}"
    # shift_id yo'q: smena yopilgan, uning kassa hisobi o'zgarmaydi
    cash_move(
        session,
        method="cash",
        amount=diff,
        kind="shift_diff",
        user_id=user.id,
        ref_type="shift",
        ref_id=shift.id,
        note=label,
    )
    if diff < 0:
        await ensure_funds(session, "cash")
    await ledger.post(
        session,
        "shift",
        shift.id,
        label,
        [(CASH, diff, 0), ("5910", max(-diff, 0), 0), ("9390", 0, max(diff, 0))],
        user_id=user.id,
    )
    if diff < 0:
        cashier = shift.user.full_name or shift.user.username if shift.user else ""
        await bookkeeping.add_shortage(session, "shift", shift.id, -diff, f"{label}. Kassir: {cashier}", user.id)
    shift.difference_posted = True
    return diff


# ================================================================ HISOBDAN CHIQARISH / QAYTARISH

WRITEOFF_REASONS = {
    "expired": "Muddati o'tgan",
    "damaged": "Singan / buzilgan",
    "lost": "Yo'qolgan",
    "internal": "Ichki ehtiyoj",
    "other": "Boshqa",
    "supplier_return": "Yetkazib beruvchiga qaytarish",
}
LOSS_REASONS = ("damaged", "lost")  # kamomad sifatida (5910) — aybdor aniqlanadi


async def create_writeoff(
    session: AsyncSession,
    user: User,
    reason: str,
    items: list[tuple[int, int]],
    *,
    supplier_id: int | None = None,
    amount: int | None = None,
    note: str = "",
) -> Writeoff:
    """items: [(batch_id, qty_base)]. supplier_return: yetkazib beruvchi qarzi kamayadi (summa — tannarx yoki kelishilgan)."""
    if reason not in WRITEOFF_REASONS:
        raise HTTPException(422, "Sabab noto'g'ri")
    if not items:
        raise HTTPException(422, "Tovar tanlanmagan")
    if len({batch_id for batch_id, _ in items}) != len(items):
        raise HTTPException(422, "Bir partiya bir necha marta kiritilgan. Miqdorni bitta qatorda yozing")
    if reason != "supplier_return" and (supplier_id or amount is not None):
        raise HTTPException(422, "Yetkazib beruvchi va kelishilgan summa faqat qaytarishda kerak")
    supplier = None
    if reason == "supplier_return":
        supplier = await session.get(Supplier, supplier_id) if supplier_id else None
        if not supplier:
            raise HTTPException(422, "Yetkazib beruvchini tanlang")
    w = Writeoff(
        number=await store.next_number(session, "writeoff", "H-", 5),
        reason=reason,
        supplier_id=supplier_id,
        note=note,
        user_id=user.id,
        lines=[],
    )
    session.add(w)
    await session.flush()
    # QQS rejimida soliq solinadigan faoliyatda ishlatilmagan (muddati o'tgan, singan, yo'qolgan) tovarning ilgari
    # hisobga olingan kirim QQSi tiklanadi (Soliq kodeksi 270-modda): Dt 9430 — Kt 6412
    restore_vat = not supplier and (await store.get(session, "tax"))["regime"] == "vat"
    total = vat = 0
    for batch_id, qty in items:
        batch = await session.get(Batch, batch_id, with_for_update=True)
        if not batch:
            raise HTTPException(404, "Partiya topilmadi")
        if supplier and batch.supplier_id is not None and supplier.id != batch.supplier_id:
            raise HTTPException(422, "Partiya boshqa yetkazib beruvchidan olingan")
        if qty <= 0 or qty > batch.qty_left:
            raise HTTPException(422, f"Partiyada {batch.qty_left} bor, {qty} chiqarib bo'lmaydi")
        before = batch.qty_left
        batch.qty_left -= qty
        cost = change_cost(batch, before, batch.qty_left)
        move(session, batch, -qty, -cost, "supplier_return" if supplier else "writeoff", "writeoff", w.id, user.id)
        w.lines.append(WriteoffLine(batch_id=batch.id, product_id=batch.product_id, qty=qty, cost=cost))
        total += cost
        if supplier or restore_vat:
            vat += await _input_vat(session, batch, qty)
    w.total_cost = total
    label = WRITEOFF_REASONS[reason]
    if supplier:
        # QQS bilan olingan tovar qaytarilsa, hisobga olingan kirim QQS (4410) ham qaytariladi
        credit_amount = amount if amount is not None else total + vat
        settle = bookkeeping.supplier_decrease(supplier, credit_amount)
        # Farq (kelishilgan summa − tannarx − QQS) boshqa daromad/xarajatga
        diff = credit_amount - total - vat
        await ledger.post(
            session,
            "writeoff",
            w.id,
            f"{label} {w.number}: {supplier.name}",
            [
                *settle,
                (GOODS, 0, total),
                ("4410", 0, vat),
                ("9390", 0, max(diff, 0)),
                ("9430", max(-diff, 0), 0),
            ],
            user_id=user.id,
        )
    elif reason in LOSS_REASONS:
        # Singan / yo'qolgan: aybdor aniqlanguncha kamomad (5910) — keyin xodimga, boshqa shaxsga yoki xarajatga
        await ledger.post(
            session,
            "writeoff",
            w.id,
            f"Hisobdan chiqarish {w.number}: {label} (kamomad)",
            [("5910", total, 0), (GOODS, 0, total)],
            user_id=user.id,
        )
        await bookkeeping.add_shortage(
            session, "writeoff", w.id, total, f"{w.number}: {label}. {note}".strip(". "), user.id
        )
    else:
        await ledger.post(
            session,
            "writeoff",
            w.id,
            f"Hisobdan chiqarish {w.number}: {label}",
            [("9430", total, 0), (GOODS, 0, total)],
            user_id=user.id,
        )
    if restore_vat and vat:
        await ledger.post(
            session,
            "writeoff",
            w.id,
            f"{w.number}: hisobdan chiqarilgan tovar bo'yicha kirim QQS tiklandi",
            [("9430", vat, 0), ("6412", 0, vat)],
            user_id=user.id,
        )
    return w


def gtin_variants(gtin: str) -> list[str]:
    """GTIN-14 → bazada saqlanishi mumkin bo'lgan ko'rinishlar: 14, 13 (EAN-13) va boshidagi nollarsiz."""
    return list(dict.fromkeys(x for x in (gtin, gtin[1:] if gtin.startswith("0") else "", gtin.lstrip("0")) if x))


async def _input_vat(session: AsyncSession, batch: Batch, qty: int) -> int:
    """Partiya kirimida hisobga olingan QQS ning shu miqdorga tegishli ulushi."""
    if not batch.purchase_line_id:
        return 0
    row = (
        await session.execute(
            select(PurchaseLine.qty, PurchaseLine.factor, PurchaseLine.total)
            .join(Purchase, Purchase.id == PurchaseLine.purchase_id)
            .where(PurchaseLine.id == batch.purchase_line_id, Purchase.kind == "purchase", Purchase.status == "posted")
        )
    ).first()
    whole = row.qty * row.factor if row else 0
    if not whole:
        return 0
    vat = max(0, row.total - value_of(whole, batch.unit_cost))
    # Alohida-alohida yaxlitlash qismlarga bo‘lingan chiqimda QQSni o‘zgartirardi.
    before = min(whole, batch.qty_left + qty)
    after = min(whole, batch.qty_left)
    return _share(vat, before, whole) - _share(vat, after, whole)


def valid_batch_source():
    """Qoldiqni oshirish uchun qo‘lda yaratilgan yoki o‘tkazilgan kirim partiyasi kerak."""
    return Batch.purchase_line_id.is_(None) | Batch.purchase_line_id.in_(
        select(PurchaseLine.id).join(Purchase, Purchase.id == PurchaseLine.purchase_id).where(Purchase.status == "posted")
    )


async def close_count(session: AsyncSession, count: StockCount, user: User) -> StockCount:
    if count.status != "open":
        raise HTTPException(409, "Inventarizatsiya yopilgan")
    if not any(line.counted is not None for line in count.lines):
        raise HTTPException(422, "Yakunlashdan oldin kamida bitta partiyani sanang")
    # Eski versiyada bekor qilingan kirim ham ochiq sanoqqa qo‘shilgan bo‘lishi mumkin.
    if await session.scalar(
        select(Batch.id)
        .join(StockCountLine, StockCountLine.batch_id == Batch.id)
        .where(StockCountLine.count_id == count.id, StockCountLine.counted > StockCountLine.expected, ~valid_batch_source())
        .limit(1)
    ):
        raise HTTPException(409, "Bekor qilingan kirim partiyasiga qoldiq qo‘shib bo‘lmaydi. Partiyani qayta tekshiring")
    shortage = surplus = 0
    for line in count.lines:
        if line.counted is None:
            continue
        batch = await session.get(Batch, line.batch_id, with_for_update=True)
        # `expected` — sanalgan paytdagi tizim qoldig'i. Shundan keyingi sotuv, kirim va qaytarishlar o'z kuchida qoladi:
        # faqat sanashda topilgan farq (sanalgan − tizimdagi) joriy qoldiqqa qo'llanadi.
        target = batch.qty_left + line.counted - line.expected
        if not 0 <= target <= MAX_STOCK:
            raise HTTPException(409, f"Partiya №{batch.id} qoldig‘i o‘zgardi. Qayta sanab, miqdorni yangilang")
        diff = target - batch.qty_left
        if diff == 0:
            line.posted_diff_cost = 0
            continue
        before = batch.qty_left
        batch.qty_left += diff
        cost = change_cost(batch, before, batch.qty_left)
        line.posted_diff_cost = cost if diff > 0 else -cost
        move(session, batch, diff, line.posted_diff_cost, "count", "count", count.id, user.id)
        if diff < 0:
            shortage += cost
        else:
            surplus += cost
    count.shortage_cost, count.surplus_cost = shortage, surplus
    count.status, count.closed_at = "closed", now()
    await ledger.post(
        session, "count", count.id, f"Inventarizatsiya {count.number}",
        [("5910", shortage, 0), (GOODS, 0, shortage), (GOODS, surplus, 0), ("9390", 0, surplus)], user_id=user.id,
    )  # fmt: skip
    await bookkeeping.add_shortage(session, "count", count.id, shortage, f"Inventarizatsiya {count.number}", user.id)
    return count


def expiry_days(d: date | None) -> int | None:
    return (d - today()).days if d else None


# ================================================================ TEZ KIRIM VA QOLDIQ TUZATISH

RECEIVE_SOURCES = ("opening", "supplier", "cash")


def withdrawal_text(p: Product) -> str:
    """Karantin (so'yish / sutgacha kutish) muddati — chek va kassa uchun qisqa matn."""
    parts = []
    if p.withdrawal_meat is not None:
        parts.append(f"go'sht {p.withdrawal_meat} kun")
    if p.withdrawal_milk is not None:
        parts.append(f"sut {p.withdrawal_milk} kun")
    return ", ".join(parts)


async def quick_receive(
    session: AsyncSession,
    product: Product,
    unit: ProductUnit,
    *,
    qty: int,
    cost: int,
    user: User,
    source: str = "opening",
    supplier_id: int | None = None,
    paid: int = 0,
    method: str = "cash",
    expiry: date | None = None,
    batch_no: str = "",
    sale_price: int | None = None,
) -> Purchase:
    """Bitta tovarni bir bosishda omborga qo'shish (ichida oddiy kirim hujjati yaratiladi va o'tkaziladi).

    source: opening — boshlang'ich qoldiq (dastlab bor tovar), supplier — yetkazib beruvchidan (qarz/to'lov),
    cash — naqd sotib olindi (pul kassadan chiqadi).
    """
    from app.store import next_number

    if source not in RECEIVE_SOURCES:
        raise HTTPException(422, "Kirim manbai noto'g'ri")
    if qty <= 0:
        raise HTTPException(422, "Miqdor 1 dan kam bo'lmasin")
    if cost < 0:
        raise HTTPException(422, "Tan narx manfiy bo'lmasin")
    if source == "supplier" and (not supplier_id or not await session.get(Supplier, supplier_id)):
        raise HTTPException(422, "Yetkazib beruvchini tanlang")
    p = Purchase(
        number=await next_number(session, "purchase", "K-"),
        kind="opening" if source == "opening" else "purchase",
        supplier_id=supplier_id if source == "supplier" else None,
        note="Tez kirim",
        user_id=user.id,
        lines=[
            PurchaseLine(
                product_id=product.id,
                unit_name=unit.name,
                factor=unit.factor,
                qty=qty,
                cost=cost,
                vat_rate=product.vat_rate,
                total=qty * cost,
                batch_no=batch_no,
                expiry=expiry,
                sale_price=sale_price,
            )
        ],
    )
    session.add(p)
    await session.flush()
    await session.refresh(p, ["supplier"])
    total = qty * cost
    if source == "cash":
        return await post_purchase(session, p, user, paid_now=total, pay_method=method)
    if source == "supplier":
        return await post_purchase(session, p, user, paid_now=paid, pay_method=method)
    return await post_purchase(session, p, user)


@dataclass
class Adjusted:
    before: int
    after: int
    cost: int  # qiymat o'zgarishi (musbat — ortdi, manfiy — kamaydi)


async def adjust_stock(
    session: AsyncSession, product: Product, new_qty: int, user: User, *, reason: str, unit_cost: float | None = None
) -> Adjusted:
    """Tovar qoldig'ini to'g'ridan-to'g'ri belgilash (asosiy birlikda).

    Kamaysa — muddati eng yaqin (avval muddati o'tgan) partiyalardan ayiriladi: Dt 5910 «Kamomad» — Kt 2900,
    kamomad yozuvi ochiladi va keyin aybdorga (4710) yoki xarajatga (9430) hal qilinadi.
    Ko'paysa (ortiqcha) — eng oxirgi partiyaga, o'sha partiya tannarxida qo'shiladi: Dt 2900 — Kt 9390.
    Qo'lda kiritilgan tannarx faqat tovarning birorta ham partiyasi bo'lmasa olinadi (foydani sun'iy oshirib bo'lmasin).
    Har bir o'zgarish ombor harakati va provodka bo'lib qoladi — hisob hech qachon "uzilmaydi".
    """
    if new_qty < 0:
        raise HTTPException(422, "Qoldiq manfiy bo'lmasin")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise HTTPException(422, "O'zgartirish sababini yozing")
    batches = list(
        await session.scalars(
            select(Batch)
            .where(Batch.product_id == product.id)
            .order_by(Batch.expiry.is_(None), Batch.expiry, Batch.received_at, Batch.id)
            .with_for_update()
        )
    )
    before = sum(b.qty_left for b in batches)
    diff = new_qty - before
    if diff == 0:
        raise HTTPException(409, "Qoldiq o'zgarmadi")
    cost = 0
    if diff < 0:
        left = -diff
        for b in batches:
            if left <= 0:
                break
            take = min(b.qty_left, left)
            if take <= 0:
                continue
            was = b.qty_left
            b.qty_left -= take
            left -= take
            c = change_cost(b, was, b.qty_left)
            cost -= c
            move(session, b, -take, -c, "adjust", "adjust", product.id, user.id)
    else:
        # Eng oxirgi kelgan partiyaga; muddati o'tganiga faqat boshqasi bo'lmasa (aks holda qo'shilgani sotilmas edi)
        batch = await session.scalar(
            select(Batch)
            .where(Batch.product_id == product.id, valid_batch_source())
            .order_by((Batch.expiry.is_(None) | (Batch.expiry >= today())).desc(), Batch.received_at.desc(), Batch.id.desc())
            .limit(1)
        )
        if batch is None:
            if unit_cost is None:
                raise HTTPException(422, "Bu tovar omborga hali kirmagan — tan narxini kiriting")
            batch = Batch(product_id=product.id, qty_in=0, qty_left=0, unit_cost=float(unit_cost), received_at=now())
            session.add(batch)
            await session.flush()
        was = batch.qty_left
        batch.qty_left += diff
        batch.qty_in += diff if batch.purchase_line_id is None else 0
        c = change_cost(batch, was, batch.qty_left)
        cost = c
        move(session, batch, diff, c, "adjust", "adjust", product.id, user.id)
    label = f"Qoldiq tuzatildi: {product.name} {before} → {new_qty} ({reason[:80]})"
    if cost < 0:
        await ledger.post(
            session, "adjust", product.id, label, [("5910", -cost, 0), (GOODS, 0, -cost)], user_id=user.id
        )
        await bookkeeping.add_shortage(session, "adjust", product.id, -cost, label, user.id)
    elif cost > 0:
        await ledger.post(session, "adjust", product.id, label, [(GOODS, cost, 0), ("9390", 0, cost)], user_id=user.id)
    return Adjusted(before, new_qty, cost)
