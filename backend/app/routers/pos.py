"""Kassa: tovar qidirish/skanerlash, sotuv, kechiktirilgan cheklar, qaytarish, bekor qilish, fiskal belgi."""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, or_, select

from app import fiscal, ops, store, xlsx
from app.audit import record
from app.db import now
from app.deps import Me, Session, UserDep, approver
from app.models import Barcode, Batch, HeldCart, Product, Sale, SaleReturn, User
from app.routers.catalog import product_out
from app.schemas import In, iso, period
from app.stock import quantities, sellable

router = APIRouter(prefix="/api/pos", tags=["pos"], dependencies=[UserDep])
sales_router = APIRouter(prefix="/api/sales", tags=["sales"], dependencies=[UserDep])


# ---------------------------------------------------------------- Qidiruv


async def _with_stock(session, products: list[Product]) -> list[dict]:
    q = await quantities(session, [p.id for p in products])
    return [product_out(p, q.get(p.id)) for p in products]


@router.get("/search")
async def search(session: Session, q: str = Query(min_length=1), limit: int = Query(20, le=50)):
    term = q.strip()
    like = f"%{term}%"
    rows = list(
        await session.scalars(
            select(Product)
            .where(
                Product.is_active.is_(True),
                or_(
                    Product.name.ilike(like),
                    Product.code.ilike(term),
                    Product.active_substance.ilike(like),
                    Product.manufacturer.ilike(like),
                ),
            )
            .order_by(Product.name.ilike(f"{term}%").desc(), Product.name)
            .limit(limit)
        )
    )
    return await _with_stock(session, rows)


@router.get("/scan")
async def scan_q(session: Session, code: str = Query(min_length=1, max_length=300)):
    """Kod query'da: markirovka (DataMatrix) kodida "/" bo'lishi mumkin — yo'l (path) uni buzadi."""
    return await scan(code, session)


@router.get("/scan/{code}")
async def scan(code: str, session: Session):
    """Shtrix-kod (yoki ichki kod). Javobda qaysi birlik ekani ham bor."""
    # Skanerlar GS1 ajratuvchisini (GS, \x1d) yuboradi — kod bo'yicha qidirishda xalaqit beradi
    code = code.replace(chr(29), "").strip()
    bc = await session.scalar(select(Barcode).where(Barcode.code == code))
    product = (
        await session.get(Product, bc.product_id)
        if bc
        else await session.scalar(select(Product).where(Product.code == code))
    )
    if not product or not product.is_active:
        # DataMatrix (markirovka) ichidan GTIN ni ajratish: 01 + 14 raqam
        if code.startswith("01") and len(code) > 16:
            gtin = code[2:16]
            bc = await session.scalar(select(Barcode).where(Barcode.code.in_([gtin, gtin.lstrip("0")])))
            product = await session.get(Product, bc.product_id) if bc else None
            if product:
                out = (await _with_stock(session, [product]))[0]
                return {"product": out, "unitId": bc.unit_id or _default_unit(product), "markingCode": code}
        raise HTTPException(404, f"«{code}» kodli tovar topilmadi")
    out = (await _with_stock(session, [product]))[0]
    return {
        "product": out,
        "unitId": (bc.unit_id if bc and bc.unit_id else _default_unit(product)),
        "markingCode": None,
    }


def _default_unit(p: Product) -> int | None:
    unit = next((u for u in p.units if u.is_default), None) or (p.units[0] if p.units else None)
    return unit.id if unit else None


@router.get("/analogs/{pid}")
async def analogs(pid: int, session: Session):
    """Xuddi shu ta'sir qiluvchi moddali, omborda bor tovarlar."""
    p = await session.get(Product, pid)
    if not p or not p.active_substance.strip():
        return []
    rows = list(
        await session.scalars(
            select(Product).where(
                Product.id != pid,
                Product.is_active.is_(True),
                func.lower(Product.active_substance) == p.active_substance.strip().lower(),
            )
        )
    )
    return [r for r in await _with_stock(session, rows) if r["stock"]["sellable"] > 0]


# ---------------------------------------------------------------- Sotuv


class CartLineIn(In):
    product_id: int
    unit_id: int
    qty: int = Field(gt=0, le=1_000_000)
    price: int | None = Field(default=None, ge=0)
    discount: int = Field(default=0, ge=0)
    marking_codes: list[str] = Field(default_factory=list)


class PaymentsIn(In):
    cash: int = Field(default=0, ge=0)
    card: int = Field(default=0, ge=0)
    transfer: int = Field(default=0, ge=0)
    credit: int = Field(default=0, ge=0)


class SaleIn(In):
    lines: list[CartLineIn]
    payments: PaymentsIn
    customer_id: int | None = None
    discount: int = Field(default=0, ge=0)
    discount_pct: float = Field(default=0, ge=0, le=100)
    note: str = Field(default="", max_length=500)
    approve_pin: str | None = None
    held_id: int | None = None
    client_ref: str | None = Field(default=None, max_length=40)


def sale_out(s: Sale, users: dict[int, str] | None = None) -> dict:
    return {
        "id": s.id,
        "number": s.number,
        "status": s.status,
        "createdAt": iso(s.created_at),
        "shiftId": s.shift_id,
        "cashier": (s.user.full_name or s.user.username) if s.user else None,
        "customerId": s.customer_id,
        "customer": s.customer.name if s.customer else None,
        "customerPhone": s.customer.phone if s.customer else None,
        "customerDebt": s.customer.debt if s.customer else None,
        "subtotal": s.subtotal,
        "discount": s.discount,
        "total": s.total,
        "vatTotal": s.vat_total,
        "costTotal": s.cost_total,
        "profit": s.total - s.cost_total,
        "paidCash": s.paid_cash,
        "receivedCash": s.received_cash,
        "change": s.change,
        "paidCard": s.paid_card,
        "paidTransfer": s.paid_transfer,
        "paidCredit": s.paid_credit,
        "returnedTotal": s.returned_total,
        "note": s.note,
        "approvedBy": (users or {}).get(s.approved_by or 0),
        "fiscal": {
            "status": s.fiscal_status,
            "number": s.fiscal_number,
            "sign": s.fiscal_sign,
            "qr": s.fiscal_qr,
            "error": s.fiscal_error,
        },
        "lines": [
            {
                "id": line.id,
                "productId": line.product_id,
                "name": line.name,
                "unitName": line.unit_name,
                "factor": line.factor,
                "qty": line.qty,
                "price": line.price,
                "discount": line.discount,
                "total": line.total,
                "vatRate": line.vat_rate,
                "vat": line.vat,
                "cost": line.cost,
                "ikpuCode": line.ikpu_code,
                "markingCodes": line.marking_codes or [],
                "returnedQty": line.returned_qty,
            }
            for line in s.lines
        ],
    }


async def _user_names(session) -> dict[int, str]:
    return {u.id: u.full_name or u.username for u in await session.scalars(select(User))}


async def _load(session, sid: int) -> Sale:
    s = await session.get(Sale, sid, populate_existing=True)
    if not s:
        raise HTTPException(404, "Chek topilmadi")
    return s


@router.post("/sales", status_code=201)
async def sell(data: SaleIn, session: Session, me: Me, request: Request):
    if data.client_ref:
        # Takroriy so'rov (tarmoq uzilib, kassir qayta bosdi) — yangi chek emas, avvalgisi qaytadi
        done = await session.scalar(select(Sale).where(Sale.client_ref == data.client_ref))
        if done:
            return sale_out(done, await _user_names(session))
    approved = (
        await approver(session, me, data.approve_pin, "Ruxsat")
        if data.approve_pin
        else (me if me.role in ("owner", "manager") else None)
    )
    sale = await ops.create_sale(
        session,
        me,
        [
            ops.CartLine(
                product_id=x.product_id,
                unit_id=x.unit_id,
                qty=x.qty,
                price=x.price,
                discount=x.discount,
                marking_codes=x.marking_codes,
            )
            for x in data.lines
        ],
        ops.Payments(**data.payments.model_dump()),
        customer_id=data.customer_id,
        discount=data.discount,
        discount_pct=data.discount_pct,
        note=data.note,
        approved_by=approved,
    )
    sale.client_ref = data.client_ref or None
    if data.held_id:
        held = await session.get(HeldCart, data.held_id)
        if held:
            await session.delete(held)
    record(
        session,
        request,
        "sale.create",
        sale.number,
        {"total": sale.total, "credit": sale.paid_credit} if sale.paid_credit else {"total": sale.total},
    )
    await session.commit()

    # API rejimida sotuv avtomatik fiskal serverga yuboriladi. Xato bo'lsa sotuv baribir saqlangan —
    # chek "xato" holatida qoladi va keyin «Qayta yuborish» bilan yuboriladi.
    await _send_sale(session, sale)
    return sale_out(await _load(session, sale.id), await _user_names(session))


# ---------------------------------------------------------------- Fiskal chek (ERA / onlayn-NKM)


def _apply(obj: Sale | SaleReturn, result: fiscal.FiscalResult) -> None:
    obj.fiscal_status = "done" if result.ok else "error"
    obj.fiscal_error = "" if result.ok else result.error[:400]
    if result.ok:
        obj.fiscal_number, obj.fiscal_sign, obj.fiscal_qr = result.number, result.sign, result.qr


async def _send_sale(session, sale: Sale) -> None:
    dev = fiscal.device(await store.get(session, "fiscal"))
    if dev.mode != "api" or sale.fiscal_status == "done":
        return
    pharmacy = await store.get(session, "pharmacy")
    await session.commit()  # tashqi so'rov paytida baza qulfi ushlab turilmasin
    result = await dev.register_sale(sale, pharmacy)
    if result:
        _apply(sale, result)
        await session.commit()


async def _send_return(session, ret: SaleReturn) -> None:
    dev = fiscal.device(await store.get(session, "fiscal"))
    if dev.mode != "api" or ret.fiscal_status not in ("pending", "error"):
        return
    pharmacy = await store.get(session, "pharmacy")
    sale = ret.sale
    await session.commit()
    result = await dev.register_return(ret, sale, pharmacy)
    if result:
        _apply(ret, result)
        await session.commit()


class FiscalIn(In):
    scan: str = Field(default="", max_length=600)  # ERA chekidagi QR (skaner) yoki chek raqami
    number: str = Field(default="", max_length=80)
    sign: str = Field(default="", max_length=120)
    qr: str = Field(default="", max_length=400)
    force: bool = False  # vaqt bo'yicha ogohlantirishni kassir tasdiqladi


# ERA cheki hujjatdan shuncha oldin urilgan bo'lsa — ehtimol boshqa (oldingi xaridor) cheki
FISCAL_EARLY = timedelta(minutes=30)


async def _fiscal_fields(session, data: FiscalIn, model, own_id: int, created_at) -> tuple[str, str, str]:
    number, sign, qr = data.number.strip(), data.sign.strip(), data.qr.strip()
    if data.scan:
        parsed = fiscal.parse_ofd_qr(data.scan)
        if not parsed:
            raise HTTPException(
                422, "QR-kod tanilmadi. ERA chekidagi QR-kodni skanerlang yoki chek raqamini (faqat raqam) yozing"
            )
        number, sign, qr = parsed.number, parsed.sign or sign, parsed.url or qr
        fm_id = str((await store.get(session, "fiscal")).get("fmId") or "").strip().upper()
        if fm_id and parsed.terminal and parsed.terminal.upper() != fm_id:
            raise HTTPException(
                409,
                f"Bu chek boshqa kassa apparatiniki (FM {parsed.terminal}). Aptekaning apparati: {fm_id}. "
                "Apparat almashgan bo'lsa — Sozlamalar → Fiskal apparat → FM ID ni yangilang",
            )
        if parsed.time and created_at and parsed.time < created_at - FISCAL_EARLY and not data.force:
            raise HTTPException(
                428,
                f"Bu ERA cheki {parsed.time:%d.%m.%Y %H:%M} da urilgan — hujjatdan ({created_at:%d.%m.%Y %H:%M}) "
                "ancha oldin. Boshqa xaridorning cheki emasmi? Baribir biriktirasizmi?",
            )
    if not number:
        raise HTTPException(422, "Fiskal chek raqamini kiriting yoki QR-kodni skanerlang")
    # Bitta fiskal chek ikki marta biriktirilmasin (QR yoki imzo bo'yicha)
    dup_cond = []
    if qr:
        dup_cond.append(model.fiscal_qr == qr)
    if sign:
        dup_cond.append(model.fiscal_sign == sign)
    if dup_cond:
        dup = await session.scalar(select(model).where(or_(*dup_cond), model.id != own_id).limit(1))
        if dup:
            raise HTTPException(409, f"Bu fiskal chek allaqachon {dup.number} raqamli hujjatga biriktirilgan")
    return number, sign, qr


@router.post("/sales/{sid}/fiscal")
async def mark_fiscal(sid: int, data: FiscalIn, session: Session, request: Request):
    """Qo'lda rejim: ERA terminalida urilgan fiskal chekni sotuvga biriktirish (QR skaner yoki raqam)."""
    s = await _load(session, sid)
    if s.status == "void":
        raise HTTPException(409, "Bekor qilingan chekka fiskal chek biriktirilmaydi")
    number, sign, qr = await _fiscal_fields(session, data, Sale, s.id, s.created_at)
    s.fiscal_status, s.fiscal_number, s.fiscal_sign, s.fiscal_qr, s.fiscal_error = "done", number, sign, qr, ""
    record(session, request, "sale.fiscal", s.number, {"fiscal": number, "sign": sign})
    await session.commit()
    return sale_out(await _load(session, sid), await _user_names(session))


@router.post("/sales/{sid}/fiscal/send")
async def send_fiscal(sid: int, session: Session):
    """API rejimida: yuborilmagan/xato bo'lgan chekni fiskal serverga qayta yuborish."""
    s = await _load(session, sid)
    if (await store.get(session, "fiscal"))["mode"] != "api":
        raise HTTPException(409, "Fiskal integratsiya (API) yoqilmagan")
    if s.status == "void":
        raise HTTPException(409, "Bekor qilingan chek yuborilmaydi")
    await _send_sale(session, s)
    return sale_out(await _load(session, sid), await _user_names(session))


async def _load_return(session, rid: int) -> SaleReturn:
    r = await session.get(SaleReturn, rid, populate_existing=True)
    if not r:
        raise HTTPException(404, "Qaytarish topilmadi")
    return r


@router.post("/returns/{rid}/fiscal")
async def mark_return_fiscal(rid: int, data: FiscalIn, session: Session, request: Request):
    """ERA'da "Xaridni qaytarish" bilan urilgan chekni qaytarishga biriktirish."""
    r = await _load_return(session, rid)
    number, sign, qr = await _fiscal_fields(session, data, SaleReturn, r.id, r.created_at)
    r.fiscal_status, r.fiscal_number, r.fiscal_sign, r.fiscal_qr, r.fiscal_error = "done", number, sign, qr, ""
    record(session, request, "return.fiscal", r.number, {"fiscal": number, "sign": sign})
    await session.commit()
    return return_out(await _load_return(session, rid))


@router.post("/returns/{rid}/fiscal/send")
async def send_return_fiscal(rid: int, session: Session):
    r = await _load_return(session, rid)
    if (await store.get(session, "fiscal"))["mode"] != "api":
        raise HTTPException(409, "Fiskal integratsiya (API) yoqilmagan")
    await _send_return(session, r)
    return return_out(await _load_return(session, rid))


@router.post("/returns/{rid}/fiscal/skip")
async def skip_return_fiscal(rid: int, session: Session, me: Me, request: Request):
    """Asl chek fiskal apparatda urilmagan bo'lsa — qaytarishni fiskal talab qilmaydigan qilib belgilash."""
    r = await _load_return(session, rid)
    if me.role not in ("owner", "manager"):
        raise HTTPException(403, "Faqat ega yoki menejer")
    r.fiscal_status, r.fiscal_error = "none", ""
    record(session, request, "return.fiscal", r.number, {"skip": True})
    await session.commit()
    return return_out(await _load_return(session, rid))


# ---------------------------------------------------------------- Kechiktirilgan cheklar


class HeldIn(In):
    label: str = Field(default="", max_length=80)
    payload: dict


@router.get("/held")
async def held_list(session: Session):
    rows = await session.scalars(select(HeldCart).order_by(HeldCart.id.desc()))
    return [{"id": h.id, "label": h.label, "payload": h.payload, "createdAt": iso(h.created_at)} for h in rows]


@router.post("/held", status_code=201)
async def held_create(data: HeldIn, session: Session, me: Me):
    if len(str(data.payload)) > 100_000:
        raise HTTPException(413, "Juda katta")
    h = HeldCart(label=data.label, payload=data.payload, user_id=me.id)
    session.add(h)
    await session.commit()
    return {"id": h.id, "label": h.label, "payload": h.payload, "createdAt": iso(h.created_at)}


@router.delete("/held/{hid}", status_code=204)
async def held_delete(hid: int, session: Session):
    h = await session.get(HeldCart, hid)
    if h:
        await session.delete(h)
        await session.commit()


# ---------------------------------------------------------------- Qaytarish / bekor qilish


class ReturnLineIn(In):
    line_id: int
    qty: int = Field(gt=0)


class ReturnIn(In):
    lines: list[ReturnLineIn] | None = None
    method: str = "cash"
    reason: str = Field(default="", max_length=300)
    approve_pin: str | None = None


@router.post("/sales/{sid}/return")
async def sale_return(sid: int, data: ReturnIn, session: Session, me: Me, request: Request):
    sale = await _load(session, sid)
    ok = await approver(session, me, data.approve_pin, "Qaytarish")
    days = int((await store.get(session, "pos"))["returnDays"] or 0)
    if days and sale.created_at < now() - timedelta(days=days) and me.role != "owner":
        raise HTTPException(403, f"Qaytarish muddati ({days} kun) o'tgan — faqat ega qaytara oladi")
    ret = await ops.create_return(
        session,
        sale,
        me,
        [(x.line_id, x.qty) for x in data.lines] if data.lines else None,
        data.method,
        data.reason,
        approved_by=ok,
    )
    record(
        session,
        request,
        "sale.return",
        sale.number,
        {"return": ret.number, "total": ret.total, "method": ret.method, "approvedBy": ok.username},
    )
    await session.commit()
    await _send_return(session, ret)
    return {"return": return_out(ret), "sale": sale_out(await _load(session, sid), await _user_names(session))}


@router.post("/sales/{sid}/void")
async def sale_void(sid: int, data: ReturnIn, session: Session, me: Me, request: Request):
    """Chekni to'liq bekor qilish: faqat shu smena ichida va qaytarilmagan chek uchun."""
    sale = await _load(session, sid)
    ok = await approver(session, me, data.approve_pin, "Chekni bekor qilish")
    shift = await ops.open_shift(session)
    if not shift or sale.shift_id != shift.id:
        raise HTTPException(
            409, "Faqat joriy smenadagi chekni bekor qilish mumkin. Boshqa holatda qaytarishdan foydalaning"
        )
    if sale.returned_total:
        raise HTTPException(409, "Chekda qaytarish bor — bekor qilib bo'lmaydi")
    method = (
        "credit" if sale.paid_credit and not (sale.paid_cash or sale.paid_card or sale.paid_transfer) else data.method
    )
    if sale.paid_card and not sale.paid_cash and not sale.paid_transfer and not sale.paid_credit:
        method = "card"
    ret = await ops.create_return(
        session, sale, me, None, method, data.reason or "Bekor qilindi", approved_by=ok, void=True
    )
    record(
        session,
        request,
        "sale.void",
        sale.number,
        {"total": ret.total, "approvedBy": ok.username, "reason": data.reason},
    )
    await session.commit()
    await _send_return(session, ret)
    return sale_out(await _load(session, sid), await _user_names(session))


def return_out(r: SaleReturn) -> dict:
    return {
        "id": r.id,
        "number": r.number,
        "saleId": r.sale_id,
        "saleNumber": r.sale.number if r.sale else None,
        "createdAt": iso(r.created_at),
        "total": r.total,
        "method": r.method,
        "isVoid": r.is_void,
        "reason": r.reason,
        "fiscal": {
            "status": r.fiscal_status,
            "number": r.fiscal_number,
            "sign": r.fiscal_sign,
            "qr": r.fiscal_qr,
            "error": r.fiscal_error,
        },
        "lines": [
            {
                "lineId": line.line_id,
                "name": line.name,
                "unitName": line.unit_name,
                "qty": line.qty,
                "total": line.total,
            }
            for line in r.lines
        ],
    }


# ---------------------------------------------------------------- Cheklar tarixi


@sales_router.get("")
async def sales(
    session: Session,
    me: Me,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    q: str | None = None,
    status: str | None = None,
    shift_id: int | None = Query(None, alias="shiftId"),
    customer_id: int | None = Query(None, alias="customerId"),
    payment: str | None = None,  # cash|card|transfer|credit
    fiscal_filter: str | None = Query(None, alias="fiscal"),  # pending — fiskal chek urilmagan/xato
    lines: bool = False,  # qatorlar bilan (smenadagi barcha cheklarni chop etish uchun)
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=500),
    format: str = "json",
):
    wide = bool(shift_id) or fiscal_filter == "pending"
    start, end, d1, d2 = period(date_from, date_to, 1 if not wide else 3650)
    stmt = select(Sale)
    if fiscal_filter == "pending":
        # Sana berilmagan bo'lsa — barcha davr: eski urilmagan cheklar ham ko'rinsin
        stmt = stmt.where(Sale.fiscal_status.in_(("pending", "error")), Sale.status != "void")
    if date_from or date_to or not wide:
        stmt = stmt.where(Sale.created_at >= start, Sale.created_at < end)
    if shift_id:
        stmt = stmt.where(Sale.shift_id == shift_id)
    if me.role == "cashier":  # kassir faqat yaqin kunlardagi cheklarni ko'radi (qaytarish uchun)
        stmt = stmt.where(
            Sale.created_at >= now() - timedelta(days=int((await store.get(session, "pos"))["returnDays"] or 14))
        )
    if q:
        stmt = stmt.where(or_(Sale.number.ilike(f"%{q}%"), Sale.fiscal_number.ilike(f"%{q}%")))
    if status:
        stmt = stmt.where(Sale.status == status)
    if customer_id:
        stmt = stmt.where(Sale.customer_id == customer_id)
    col = {
        "cash": Sale.paid_cash,
        "card": Sale.paid_card,
        "transfer": Sale.paid_transfer,
        "credit": Sale.paid_credit,
    }.get(payment or "")
    if col is not None:
        stmt = stmt.where(col > 0)
    sub = stmt.subquery()
    agg = (
        await session.execute(
            select(
                func.count(), func.coalesce(func.sum(sub.c.total), 0), func.coalesce(func.sum(sub.c.returned_total), 0)
            )
        )
    ).one()
    users = await _user_names(session)
    if format == "xlsx":
        rows = list(await session.scalars(stmt.order_by(Sale.id)))
        data = xlsx.workbook(
            "Cheklar",
            [
                "Chek",
                "Sana",
                "Kassir",
                "Mijoz",
                "Summa",
                "Chegirma",
                "Naqd",
                "Karta",
                "O'tkazma",
                "Nasiya",
                "Qaytarilgan",
                "Holat",
                "Fiskal №",
            ],
            [
                [
                    s.number,
                    s.created_at,
                    users.get(s.user_id or 0, ""),
                    s.customer.name if s.customer else "",
                    s.total,
                    s.discount,
                    s.paid_cash,
                    s.paid_card,
                    s.paid_transfer,
                    s.paid_credit,
                    s.returned_total,
                    s.status,
                    s.fiscal_number,
                ]
                for s in rows
            ],
            subtitle=f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}",
            totals=[
                "Jami",
                "",
                "",
                "",
                sum(s.total for s in rows),
                sum(s.discount for s in rows),
                sum(s.paid_cash for s in rows),
                sum(s.paid_card for s in rows),
                sum(s.paid_transfer for s in rows),
                sum(s.paid_credit for s in rows),
                sum(s.returned_total for s in rows),
            ],
        )
        return xlsx.response(data, f"cheklar-{d1}-{d2}.xlsx")
    rows = await session.scalars(stmt.order_by(Sale.id.desc()).offset((page - 1) * size).limit(size))
    items = []
    for s in rows:
        o = sale_out(s, users)
        o["linesCount"] = len(o["lines"] if lines else o.pop("lines"))
        items.append(o)
    return {"total": agg[0], "sum": agg[1], "returned": agg[2], "items": items}


@sales_router.get("/by-number/{number}")
async def sale_by_number(number: str, session: Session):
    s = await session.scalar(select(Sale).where(or_(Sale.number == number, Sale.number == number.zfill(7))))
    if not s:
        raise HTTPException(404, "Chek topilmadi")
    return sale_out(s, await _user_names(session))


@sales_router.get("/returns")
async def returns(
    session: Session,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    fiscal_filter: str | None = Query(None, alias="fiscal"),
):
    stmt = select(SaleReturn)
    if fiscal_filter == "pending":
        stmt = stmt.where(SaleReturn.fiscal_status.in_(("pending", "error")))
    if date_from or date_to or fiscal_filter != "pending":
        start, end, _, _ = period(date_from, date_to, 30)
        stmt = stmt.where(SaleReturn.created_at >= start, SaleReturn.created_at < end)
    rows = await session.scalars(stmt.order_by(SaleReturn.id.desc()).limit(1000))
    return [return_out(r) for r in rows]


@sales_router.get("/{sid}")
async def sale_get(sid: int, session: Session):
    s = await _load(session, sid)
    out = sale_out(s, await _user_names(session))
    out["returns"] = [
        return_out(r)
        for r in await session.scalars(select(SaleReturn).where(SaleReturn.sale_id == sid).order_by(SaleReturn.id))
    ]
    out["fiscalPayload"] = fiscal.receipt_payload(s, await store.get(session, "pharmacy"))
    return out


@router.get("/batches/{pid}")
async def product_batches(pid: int, session: Session):
    """Kassada: tovarning sotiladigan partiyalari (muddati bilan)."""
    rows = await session.scalars(
        select(Batch).where(Batch.product_id == pid, sellable()).order_by(Batch.expiry.is_(None), Batch.expiry)
    )
    return [{"id": b.id, "batchNo": b.batch_no, "expiry": iso(b.expiry), "qtyLeft": b.qty_left} for b in rows]
