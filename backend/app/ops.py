"""Asosiy operatsiyalar: kirim, sotuv, qaytarish, hisobdan chiqarish, inventarizatsiya, pul harakati.

Har bir funksiya sessiyaga yozadi va provodka qiladi; commit'ni chaqiruvchi endpoint qiladi
(shunda xato bo'lsa hammasi birga bekor bo'ladi).
"""

import math
import uuid
from dataclasses import dataclass, field
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import ledger, notify, store
from app.db import now, today
from app.ledger import BANK, CASH, money_account, split_vat
from app.models import (
    Batch,
    CashMovement,
    Customer,
    Employee,
    ExpenseCategory,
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
    Supplier,
    User,
    Writeoff,
    WriteoffLine,
)
from app.stock import allocate, change_cost, move


def _share(total: int, part: int, whole: int) -> int:
    """total ning part/whole ulushi (butun so'm, yarmi yuqoriga) — jamlangan hisob uchun."""
    return (2 * total * part + whole) // (2 * whole) if whole else 0


def round_price(value: float, step: int) -> int:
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
    **extra,
) -> None:
    if not amount:
        return
    session.add(
        CashMovement(
            account="cash" if method == "cash" else "bank",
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


ACCOUNT_NAMES = {"cash": "Kassada (naqd)", "bank": "Bank hisobida (karta/o'tkazma)"}


def _sum(v: int) -> str:
    return f"{v:,}".replace(",", " ")


async def ensure_funds(session: AsyncSession, method: str) -> None:
    """Pul chiqimidan keyin qoldiq manfiy bo'lib qolmasligi shart: yo'q pulni sarflab bo'lmaydi."""
    account = "cash" if method == "cash" else "bank"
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
    tax = await store.get(session, "tax")
    stock_cfg = await store.get(session, "stock")
    vat_mode = tax["regime"] == "vat"
    total = vat_total = net_total = 0
    for line in p.lines:
        if line.qty <= 0 or line.cost < 0:
            raise HTTPException(422, "Miqdor va narx musbat bo'lishi kerak")
        line.total = line.qty * line.cost
        line_vat = split_vat(line.total, line.vat_rate) if vat_mode else 0
        net = line.total - line_vat
        total += line.total
        vat_total += line_vat
        net_total += net
        qty_base = line.qty * line.factor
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
        session.add(batch)
        await session.flush()
        move(session, batch, qty_base, net, p.kind if p.kind == "opening" else "purchase", "purchase", p.id, user.id)
        await _update_prices(session, line, stock_cfg)
    p.total, p.vat_total = total, vat_total
    p.status, p.posted_at = "posted", now()

    who = p.supplier.name if p.supplier else ("Boshlang'ich qoldiq" if p.kind == "opening" else "Yetkazib beruvchisiz")
    if p.kind == "opening":
        await ledger.post(
            session,
            "purchase",
            p.id,
            f"Boshlang'ich qoldiq {p.number}",
            [("2900", net_total, 0), ("4410", vat_total, 0), ("8710", 0, total)],
            user_id=user.id,
        )
    elif p.supplier_id:
        await ledger.post(
            session,
            "purchase",
            p.id,
            f"Kirim {p.number}: {who}",
            [("2900", net_total, 0), ("4410", vat_total, 0), ("6010", 0, total)],
            user_id=user.id,
        )
        supplier = await session.get(Supplier, p.supplier_id)
        supplier.debt += total
        if paid_now:
            await supplier_payment(
                session,
                supplier,
                min(paid_now, total),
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
            [("2900", net_total, 0), ("4410", vat_total, 0), (account, 0, total)],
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


async def _update_prices(session: AsyncSession, line: PurchaseLine, cfg: dict) -> None:
    """Yangi sotuv narxi berilgan bo'lsa — shu birlikka; narxi 0 bo'lgan birliklarga ustama bilan avtomatik."""
    units = list(await session.scalars(select(ProductUnit).where(ProductUnit.product_id == line.product_id)))
    step = int(cfg.get("priceRound") or 1)
    base_price = None
    if line.sale_price:
        for u in units:
            if u.factor == line.factor:
                u.price = line.sale_price
        base_price = line.sale_price / line.factor
    else:
        markup = float(cfg.get("defaultMarkupPct") or 0)
        base_price = line.cost / line.factor * (1 + markup / 100)
    for u in units:
        if u.price == 0:
            u.price = round_price(base_price * u.factor, step)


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
    if any(b.qty_left != b.qty_in for b in batches):
        raise HTTPException(
            409,
            "Bu kirimdagi tovar sotilgan yoki harakatlangan — bekor qilib bo'lmaydi. Yetkazib beruvchiga qaytarishdan foydalaning",
        )
    net_total = 0
    for b in batches:
        cost = change_cost(b, b.qty_left, 0)
        net_total += cost
        move(session, b, -b.qty_left, -cost, "cancel", "purchase", p.id, user.id)
        b.qty_left = 0
    vat = p.total - net_total
    if p.kind == "opening":
        credit = "8710"
    elif p.supplier_id:
        credit = "6010"
        supplier = await session.get(Supplier, p.supplier_id)
        supplier.debt -= p.total
    else:
        # Pul qaysi usulda to'langan bo'lsa (naqd/karta/o'tkazma) — o'sha hisobga qaytadi
        paid = await session.scalar(
            select(CashMovement).where(
                CashMovement.ref_type == "purchase", CashMovement.ref_id == p.id, CashMovement.amount < 0
            )
        )
        method = paid.method if paid else "cash"
        credit = money_account(method)
        shift = await open_shift(session)
        cash_move(
            session,
            method=method,
            amount=p.total,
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
        [(credit, p.total, 0), ("2900", 0, net_total), ("4410", 0, vat)],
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
    discount: int = 0,
    discount_pct: float = 0,
    note: str = "",
    approved_by: User | None = None,
) -> Sale:
    if not lines:
        raise HTTPException(422, "Savat bo'sh")
    shift = await require_shift(session)
    pos = await store.get(session, "pos")
    tax = await store.get(session, "tax")
    vat_mode = tax["regime"] == "vat"
    privileged = approved_by is not None

    customer = await session.get(Customer, customer_id) if customer_id else None
    if customer_id and not customer:
        raise HTTPException(404, "Mijoz topilmadi")

    sale = Sale(
        number=await store.next_number(session, "sale", "", 7),
        shift_id=shift.id,
        user_id=user.id,
        customer_id=customer_id,
        note=note,
        lines=[],
    )
    built: list[tuple[SaleLine, Product, int]] = []
    subtotal = line_discounts = 0
    for cl in lines:
        product = await session.get(Product, cl.product_id)
        if not product or not product.is_active:
            raise HTTPException(404, "Tovar topilmadi yoki faol emas")
        unit = next((u for u in product.units if u.id == cl.unit_id), None)
        if not unit:
            raise HTTPException(422, f"«{product.name}»: birlik noto'g'ri")
        if cl.qty <= 0:
            raise HTTPException(422, f"«{product.name}»: miqdor musbat bo'lishi kerak")
        price = unit.price
        if cl.price is not None and cl.price != unit.price:
            if not (pos["allowPriceEdit"] or privileged):
                raise HTTPException(403, "Narxni o'zgartirish uchun ega yoki menejer ruxsati kerak")
            price = cl.price
        if price <= 0:
            raise HTTPException(422, f"«{product.name}» ({unit.name}) uchun narx belgilanmagan")
        gross = price * cl.qty
        if cl.discount < 0 or cl.discount > gross:
            raise HTTPException(422, f"«{product.name}»: chegirma noto'g'ri")
        codes = [c.strip() for c in cl.marking_codes if c.strip()]
        if product.marked and pos["markingRequired"]:
            biggest = max(u.factor for u in product.units)
            need = cl.qty if unit.factor == biggest else 1
            if len(codes) < need:
                raise HTTPException(422, f"«{product.name}»: markirovka kodi skanerlanmagan ({len(codes)}/{need})")
        if len(set(codes)) != len(codes):
            raise HTTPException(422, "Bir xil markirovka kodi ikki marta skanerlangan")
        line = SaleLine(
            product_id=product.id,
            name=product.name,
            unit_name=unit.name,
            factor=unit.factor,
            qty=cl.qty,
            price=price,
            discount=cl.discount,
            total=gross - cl.discount,
            vat_rate=product.vat_rate if vat_mode else 0,
            ikpu_code=product.ikpu_code,
            package_code=product.package_code,
            marking_codes=codes,
            batches=[],
        )
        subtotal += gross
        line_discounts += cl.discount
        built.append((line, product, unit.factor))

    # Chek chegirmasi (summa yoki foiz) qatorlarga mutanosib taqsimlanadi
    after_lines = subtotal - line_discounts
    if customer and customer.discount_pct and not discount and not discount_pct:
        discount_pct = customer.discount_pct
    extra = discount + (round(after_lines * discount_pct / 100) if discount_pct else 0)
    if extra < 0 or extra > after_lines:
        raise HTTPException(422, "Chegirma noto'g'ri")
    total_discount = line_discounts + extra
    if subtotal and total_discount and not privileged:
        limit = float(pos["cashierMaxDiscountPct"] or 0)
        if customer and customer.discount_pct:
            limit = max(limit, customer.discount_pct)
        if total_discount * 100 > subtotal * limit + 1e-9:
            raise HTTPException(403, f"Chegirma {limit:g}% dan oshdi — ega yoki menejer ruxsati kerak")
    if extra:
        remaining = extra
        for i, (line, _, _) in enumerate(built):
            share = remaining if i == len(built) - 1 else round(extra * line.total / after_lines) if after_lines else 0
            share = min(share, line.total)
            line.discount += share
            line.total -= share
            remaining -= share

    total = sum(line.total for line, _, _ in built)
    # To'lovlar
    if min(payments.cash, payments.card, payments.transfer, payments.credit) < 0:
        raise HTTPException(422, "To'lov summasi manfiy bo'lishi mumkin emas")
    non_cash = payments.card + payments.transfer + payments.credit
    if non_cash > total:
        raise HTTPException(422, "Karta/o'tkazma/nasiya summasi chek summasidan oshmasin")
    if payments.cash + non_cash < total:
        raise HTTPException(422, f"To'lov yetarli emas: {total - payments.cash - non_cash} so'm kam")
    change = payments.cash + non_cash - total
    cash_net = payments.cash - change
    if payments.credit:
        if not customer:
            raise HTTPException(422, "Nasiyaga sotish uchun mijozni tanlang")
        cfg = await store.get(session, "customers")
        limit = customer.credit_limit or cfg["defaultCreditLimit"]
        if limit and customer.debt + payments.credit > limit and not privileged:
            raise HTTPException(403, f"Mijozning qarz limiti ({limit:,} so'm) oshadi — ruxsat kerak".replace(",", " "))

    sale.subtotal, sale.discount, sale.total = subtotal, total_discount, total
    sale.paid_cash, sale.received_cash, sale.change = cash_net, payments.cash, change
    sale.paid_card, sale.paid_transfer, sale.paid_credit = payments.card, payments.transfer, payments.credit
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
    sale.fiscal_status = "none" if fiscal_cfg["mode"] == "off" else "pending"

    # Pul harakati
    common = {
        "shift_id": shift.id,
        "user_id": user.id,
        "ref_type": "sale",
        "ref_id": sale.id,
        "note": f"Chek {sale.number}",
    }
    cash_move(session, method="cash", amount=cash_net, kind="sale", **common)
    cash_move(session, method="card", amount=payments.card, kind="sale", **common)
    cash_move(session, method="transfer", amount=payments.transfer, kind="sale", **common)
    if payments.credit:
        if customer.debt <= 0:
            customer.debt_since = today()
        customer.debt += payments.credit

    # Provodkalar: Dt 5010/5110/4010 — Kt 9020 (+ Kt 6410 QQS); Dt 9120 — Kt 2900
    await ledger.post(
        session,
        "sale",
        sale.id,
        f"Sotuv, chek {sale.number}",
        [
            (CASH, cash_net, 0),
            (BANK, payments.card + payments.transfer, 0),
            ("4010", payments.credit, 0),
            ("9020", 0, total - vat_total),
            ("6410", 0, vat_total),
            ("9120", cost_total, 0),
            ("2900", 0, cost_total),
        ],
        user_id=user.id,
    )
    return sale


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
    """items: [(sale_line_id, qty)]; None — hammasi. Pul `method` orqali qaytariladi (credit — qarzdan ayiriladi)."""
    if sale.status in ("void", "returned"):
        raise HTTPException(409, "Bu chek to'liq qaytarilgan yoki bekor qilingan")
    if method not in ("cash", "card", "transfer", "credit"):
        raise HTTPException(422, "Qaytarish usuli noto'g'ri")
    shift = await require_shift(session) if method == "cash" else await open_shift(session)
    by_id = {line.id: line for line in sale.lines}
    if items is None:
        items = [(line.id, line.qty - line.returned_qty) for line in sale.lines if line.qty > line.returned_qty]
    if not items:
        raise HTTPException(422, "Qaytariladigan tovar tanlanmagan")
    ret = SaleReturn(
        number=await store.next_number(session, "return", "V-", 6),
        sale_id=sale.id,
        shift_id=shift.id if shift else None,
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
        # Jamlangan ulush farqi: bir necha qismli qaytarish yig'indisi har doim qator summasiga teng chiqadi
        amount = _share(line.total, line.returned_qty + qty, line.qty) - _share(line.total, line.returned_qty, line.qty)
        vat = split_vat(amount, line.vat_rate)
        base_left = qty * line.factor
        cost = 0
        for lb in sorted(line.batches, key=lambda x: -x.id):
            if base_left <= 0:
                break
            back = min(lb.qty - lb.returned, base_left)
            if back <= 0:
                continue
            batch = await session.get(Batch, lb.batch_id)
            before = batch.qty_left
            batch.qty_left += back
            lb.returned += back
            base_left -= back
            c = change_cost(batch, before, batch.qty_left)
            cost += c
            move(session, batch, back, c, "return", "return", ret.id, user.id)
        line.returned_qty += qty
        if line.marking_codes:
            # Hali qaytarilmagan kodlardan (oldingi qisman qaytarishda belgilanganlarini qayta olmaslik)
            sold = list(
                await session.scalars(
                    select(MarkingCode).where(MarkingCode.code.in_(line.marking_codes), MarkingCode.status == "sold")
                )
            )
            order = {c: i for i, c in enumerate(line.marking_codes)}
            sold.sort(key=lambda m: order.get(m.code, 0))
            for mc in sold if line.returned_qty >= line.qty else sold[:qty]:
                mc.status = "returned"
        ret.lines.append(
            SaleReturnLine(
                line_id=line.id, name=line.name, unit_name=line.unit_name, qty=qty, total=amount, vat=vat, cost=cost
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

    if method == "credit":
        if not sale.customer_id:
            raise HTTPException(422, "Chekda mijoz yo'q — nasiyadan ayirib bo'lmaydi")
        customer = await session.get(Customer, sale.customer_id)
        customer.debt -= total
        if customer.debt <= 0:
            customer.debt_since = None
        money = "4010"
    else:
        money = money_account(method)
        cash_move(
            session,
            method=method,
            amount=-total,
            kind="refund",
            shift_id=shift.id if shift else None,
            user_id=user.id,
            ref_type="return",
            ref_id=ret.id,
            note=f"Qaytarish {ret.number} (chek {sale.number})",
        )
        await ensure_funds(session, method)
    await ledger.post(
        session,
        "return",
        ret.id,
        f"{'Bekor qilish' if void else 'Qaytarish'} {ret.number}, chek {sale.number}",
        [
            ("9040", total - vat_total, 0),
            ("6410", vat_total, 0),
            (money, 0, total),
            ("2900", cost_total, 0),
            ("9120", 0, cost_total),
        ],
        user_id=user.id,
    )
    cfg = await store.get(session, "notify")
    if (void and cfg["onVoid"]) or (cfg["bigReturn"] and total >= cfg["bigReturn"]):
        who = user.full_name or user.username
        title = "❌ Chek bekor qilindi" if void else "↩️ Katta qaytarish"
        notify.send(
            f"<b>{title}</b>\nChek: {sale.number}\nSumma: {notify.money(total)}\nKassir: {who}\nSabab: {reason or '—'}"
        )
    return ret


# ================================================================ PUL OPERATSIYALARI

KINDS = {
    "expense": "Xarajat",
    "customer_payment": "Mijoz qarzini to'ladi",
    "supplier_payment": "Yetkazib beruvchiga to'lov",
    "encashment": "Inkassatsiya (kassadan bankka)",
    "withdrawal": "Egasi oldi",
    "deposit": "Kassaga pul qo'shildi",
    "salary": "Ish haqi to'lovi",
    "tax": "Soliq to'lovi",
    "other_income": "Boshqa daromad",
}
TAX_ACCOUNTS = {
    "turnover": "6410",
    "vat": "6410",
    "profit": "6410",
    "pit": "6410",
    "social": "6520",
    "property": "6410",
    "land": "6410",
    "other": "6410",
}


async def supplier_payment(
    session,
    supplier: Supplier,
    amount: int,
    method: str,
    user: User,
    *,
    note: str = "",
    ref: tuple[str, int] | None = None,
) -> None:
    shift = await open_shift(session)
    supplier.debt -= amount
    cash_move(
        session, method=method, amount=-amount, kind="supplier_payment", shift_id=shift.id if shift and method == "cash" else None,
        user_id=user.id, supplier_id=supplier.id, note=note or supplier.name, ref_type=ref[0] if ref else "", ref_id=ref[1] if ref else None,
    )  # fmt: skip
    await ensure_funds(session, method)
    await ledger.post(
        session,
        "cash",
        None,
        f"To'lov: {supplier.name}",
        [("6010", amount, 0), (money_account(method), 0, amount)],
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
    note: str = "",
) -> str:
    if kind not in KINDS:
        raise HTTPException(422, "Operatsiya turi noto'g'ri")
    if amount <= 0:
        raise HTTPException(422, "Summa musbat bo'lishi kerak")
    if method not in ("cash", "card", "transfer", "bank"):
        raise HTTPException(422, "To'lov usuli noto'g'ri")
    if user.role == "cashier" and kind not in ("expense", "customer_payment", "deposit"):
        raise HTTPException(403, "Kassir faqat xarajat, mijoz to'lovi va kassaga qo'shishni kirita oladi")
    shift = await open_shift(session)
    if method == "cash" and user.role == "cashier" and not shift:
        raise HTTPException(409, "Smena ochilmagan")
    shift_id = shift.id if shift and method == "cash" else None
    acc = money_account(method)
    group = str(uuid.uuid4())
    base = {"user_id": user.id, "shift_id": shift_id, "group_id": group}

    if kind == "expense":
        cat = await session.get(ExpenseCategory, category_id) if category_id else None
        if not cat:
            raise HTTPException(422, "Xarajat turini tanlang")
        cash_move(session, method=method, amount=-amount, kind=kind, category_id=cat.id, note=note or cat.name, **base)
        await ledger.post(
            session,
            "cash",
            None,
            f"Xarajat: {cat.name}. {note}".strip(),
            [(cat.account, amount, 0), (acc, 0, amount)],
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
        cash_move(
            session,
            method=method,
            amount=amount,
            kind=kind,
            customer_id=customer.id,
            note=note or customer.name,
            **base,
        )
        await ledger.post(
            session,
            "cash",
            None,
            f"Qarz to'lovi: {customer.name}",
            [(acc, amount, 0), ("4010", 0, amount)],
            user_id=user.id,
        )
    elif kind == "supplier_payment":
        supplier = await session.get(Supplier, supplier_id) if supplier_id else None
        if not supplier:
            raise HTTPException(422, "Yetkazib beruvchini tanlang")
        await supplier_payment(session, supplier, amount, method, user, note=note)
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
        cash_move(session, method=method, amount=-amount, kind=kind, note=note or "Egasi oldi", **base)
        await ledger.post(
            session,
            "cash",
            None,
            f"Egasi oldi. {note}".strip(),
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
            [(acc, amount, 0), ("8710", 0, amount)],
            user_id=user.id,
        )
    elif kind == "salary":
        emp = await session.get(Employee, employee_id) if employee_id else None
        if not emp:
            raise HTTPException(422, "Xodimni tanlang")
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
    if kind not in ("customer_payment", "deposit", "other_income"):
        await ensure_funds(session, method)
    return group


# ================================================================ HISOBDAN CHIQARISH / QAYTARISH

WRITEOFF_REASONS = {
    "expired": "Muddati o'tgan",
    "damaged": "Singan / buzilgan",
    "lost": "Yo'qolgan",
    "internal": "Ichki ehtiyoj",
    "other": "Boshqa",
    "supplier_return": "Yetkazib beruvchiga qaytarish",
}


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
    total = 0
    for batch_id, qty in items:
        batch = await session.get(Batch, batch_id, with_for_update=True)
        if not batch:
            raise HTTPException(404, "Partiya topilmadi")
        if qty <= 0 or qty > batch.qty_left:
            raise HTTPException(422, f"Partiyada {batch.qty_left} bor, {qty} chiqarib bo'lmaydi")
        before = batch.qty_left
        batch.qty_left -= qty
        cost = change_cost(batch, before, batch.qty_left)
        move(session, batch, -qty, -cost, "supplier_return" if supplier else "writeoff", "writeoff", w.id, user.id)
        w.lines.append(WriteoffLine(batch_id=batch.id, product_id=batch.product_id, qty=qty, cost=cost))
        total += cost
    w.total_cost = total
    label = WRITEOFF_REASONS[reason]
    if supplier:
        credit_amount = amount if amount is not None else total
        supplier.debt -= credit_amount
        # Farq (kelishilgan summa - tannarx) boshqa daromad/xarajatga
        diff = credit_amount - total
        await ledger.post(
            session, "writeoff", w.id, f"{label} {w.number}: {supplier.name}",
            [("6010", credit_amount, 0), ("2900", 0, total), ("9390", 0, max(diff, 0)), ("9430", max(-diff, 0), 0)], user_id=user.id,
        )  # fmt: skip
    else:
        await ledger.post(
            session,
            "writeoff",
            w.id,
            f"Hisobdan chiqarish {w.number}: {label}",
            [("9430", total, 0), ("2900", 0, total)],
            user_id=user.id,
        )
    return w


async def close_count(session: AsyncSession, count: StockCount, user: User) -> StockCount:
    if count.status != "open":
        raise HTTPException(409, "Inventarizatsiya yopilgan")
    shortage = surplus = 0
    for line in count.lines:
        if line.counted is None:
            continue
        batch = await session.get(Batch, line.batch_id, with_for_update=True)
        # Inventarizatsiya davomida sotuv bo'lgan bo'lsa — farqni joriy qoldiqqa nisbatan hisoblaymiz
        sold_since = line.expected - batch.qty_left
        target = max(0, line.counted - max(0, sold_since))
        diff = target - batch.qty_left
        if diff == 0:
            continue
        before = batch.qty_left
        batch.qty_left += diff
        cost = change_cost(batch, before, batch.qty_left)
        move(session, batch, diff, cost if diff > 0 else -cost, "count", "count", count.id, user.id)
        if diff < 0:
            shortage += cost
        else:
            surplus += cost
    count.shortage_cost, count.surplus_cost = shortage, surplus
    count.status, count.closed_at = "closed", now()
    await ledger.post(
        session, "count", count.id, f"Inventarizatsiya {count.number}",
        [("9430", shortage, 0), ("2900", 0, shortage), ("2900", surplus, 0), ("9390", 0, surplus)], user_id=user.id,
    )  # fmt: skip
    if shortage and (await store.get(session, "notify"))["onShiftDiff"]:
        notify.send(
            f"<b>📋 Inventarizatsiya {count.number}</b>\nKamomad: {notify.money(shortage)}\nOrtiqcha: {notify.money(surplus)}"
        )
    return count


def expiry_days(d: date | None) -> int | None:
    return (d - today()).days if d else None


# ================================================================ TEZ KIRIM VA QOLDIQ TUZATISH

RECEIVE_SOURCES = ("opening", "supplier", "cash")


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
    if source == "supplier" and not supplier_id:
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
        return await post_purchase(session, p, user, paid_now=max(0, min(paid, total)), pay_method=method)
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

    Kamaysa — muddati eng yaqin (avval muddati o'tgan) partiyalardan ayiriladi: Dt 9430 — Kt 2900.
    Ko'paysa — eng oxirgi partiyaga qo'shiladi (partiya bo'lmasa yangisi ochiladi): Dt 2900 — Kt 9390.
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
        batch = max(batches, key=lambda b: (b.received_at, b.id)) if batches else None
        if batch is None or (unit_cost is not None and unit_cost != batch.unit_cost):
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
            session, "adjust", product.id, label, [("9430", -cost, 0), ("2900", 0, -cost)], user_id=user.id
        )
    elif cost > 0:
        await ledger.post(session, "adjust", product.id, label, [("2900", cost, 0), ("9390", 0, cost)], user_id=user.id)
    return Adjusted(before, new_qty, cost)
