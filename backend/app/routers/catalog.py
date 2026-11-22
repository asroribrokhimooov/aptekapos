"""Katalog: kategoriyalar, tovarlar, birliklar, shtrix-kodlar, Excel import/eksport."""

from datetime import date, datetime

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from pydantic import Field, field_validator
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import selectinload

from app import ops, store, xlsx
from app.audit import record
from app.deps import Me, Session, UserDep
from app.models import Barcode, Batch, Category, Product, ProductUnit, SaleLine
from app.schemas import In, iso
from app.stock import quantities

router = APIRouter(prefix="/api", tags=["catalog"], dependencies=[UserDep])


# ---------------------------------------------------------------- Kategoriyalar


class CategoryIn(In):
    name: str = Field(min_length=1, max_length=120)
    position: int = 0


@router.get("/categories")
async def categories(session: Session):
    counts = dict(
        (
            await session.execute(
                select(Product.category_id, func.count())
                .where(Product.is_active.is_(True))
                .group_by(Product.category_id)
            )
        ).all()
    )
    rows = await session.scalars(select(Category).order_by(Category.position, Category.name))
    return [{"id": c.id, "name": c.name, "position": c.position, "productsCount": counts.get(c.id, 0)} for c in rows]


@router.post("/categories", status_code=201)
async def category_create(data: CategoryIn, session: Session):
    if await session.scalar(select(Category).where(func.lower(Category.name) == data.name.lower())):
        raise HTTPException(409, "Bunday kategoriya bor")
    c = Category(name=data.name, position=data.position)
    session.add(c)
    await session.commit()
    return {"id": c.id, "name": c.name, "position": c.position, "productsCount": 0}


@router.patch("/categories/{cid}")
async def category_update(cid: int, data: CategoryIn, session: Session):
    c = await session.get(Category, cid)
    if not c:
        raise HTTPException(404, "Kategoriya topilmadi")
    c.name, c.position = data.name, data.position
    await session.commit()
    return {"id": c.id, "name": c.name, "position": c.position}


@router.delete("/categories/{cid}", status_code=204)
async def category_delete(cid: int, session: Session):
    c = await session.get(Category, cid)
    if c:
        await session.delete(c)
        await session.commit()


# ---------------------------------------------------------------- Tovarlar


class UnitIn(In):
    id: int | None = None
    name: str = Field(min_length=1, max_length=30)
    factor: int = Field(ge=1, le=1_000_000)
    price: int = Field(ge=0)
    is_default: bool = False


class BarcodeIn(In):
    code: str = Field(min_length=1, max_length=64)
    unit: str | None = None  # birlik nomi; bo'sh — standart birlik


class ProductIn(In):
    name: str = Field(min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=40)
    category_id: int | None = None
    manufacturer: str = ""
    active_substance: str = ""
    animals: list[str] = Field(default_factory=list)
    base_unit: str = Field(default="dona", min_length=1, max_length=20)
    ikpu_code: str = Field(default="", max_length=20)
    package_code: str = Field(default="", max_length=20)
    vat_rate: int = Field(default=0, ge=0, le=30)
    marked: bool = False
    prescription: bool = False
    storage: str = ""
    min_stock: int = Field(default=0, ge=0)
    note: str = ""
    is_active: bool = True
    units: list[UnitIn] = Field(default_factory=list)
    barcodes: list[BarcodeIn] = Field(default_factory=list)
    receive: "ReceiveIn | None" = None  # yaratishda darhol omborga qo'shish

    @field_validator("code")
    @classmethod
    def _empty_code(cls, v):
        return v or None


class ReceiveIn(In):
    """Tez kirim: miqdor va tan narx tanlangan birlikda (ko'rsatilmasa — asosiy sotuv birligi)."""

    unit_id: int | None = None
    unit_name: str | None = None
    qty: int = Field(ge=1, le=10_000_000)
    cost: int = Field(ge=0)
    sale_price: int | None = Field(default=None, ge=0)
    expiry: date | None = None
    batch_no: str = Field(default="", max_length=60)
    source: str = "opening"  # opening|supplier|cash
    supplier_id: int | None = None
    paid: int = Field(default=0, ge=0)
    method: str = "cash"


class AdjustIn(In):
    qty: int = Field(ge=0, le=100_000_000)  # yangi qoldiq, asosiy birlikda
    reason: str = Field(min_length=3, max_length=200)
    unit_cost: float | None = Field(default=None, ge=0)  # partiya yo'q bo'lsa — 1 asosiy birlik tan narxi


ProductIn.model_rebuild()

FIELD_LABELS = {
    "name": "Nomi",
    "code": "Kod",
    "category_id": "Kategoriya",
    "manufacturer": "Ishlab chiqaruvchi",
    "active_substance": "Ta'sir etuvchi modda",
    "base_unit": "Asosiy birlik",
    "ikpu_code": "IKPU",
    "vat_rate": "QQS %",
    "marked": "Markirovka",
    "prescription": "Retsept bilan",
    "min_stock": "Minimal qoldiq",
    "is_active": "Faol",
}


def _snapshot(p: Product) -> dict:
    snap = {f: getattr(p, f) for f in FIELD_LABELS}
    for u in p.units:
        snap[f"price:{u.name}"] = u.price
    snap["barcodes"] = ", ".join(sorted(b.code for b in p.barcodes))
    return snap


def _changes(before: dict, after: dict) -> list[dict]:
    out = []
    for key in dict.fromkeys([*before, *after]):
        a, b = before.get(key), after.get(key)
        if a == b:
            continue
        if key.startswith("price:"):
            label = f"Sotuv narxi ({key[6:]})"
        elif key == "barcodes":
            label = "Shtrix-kodlar"
        else:
            label = FIELD_LABELS.get(key, key)
        out.append({"field": label, "from": a, "to": b})
    return out


def unit_out(u: ProductUnit) -> dict:
    return {"id": u.id, "name": u.name, "factor": u.factor, "price": u.price, "isDefault": u.is_default}


def product_out(p: Product, stock: dict | None = None, last_cost: float | None = None) -> dict:
    s = stock or {"total": 0, "sellable": 0, "expired": 0, "value": 0, "nearestExpiry": None}
    unit_names = {u.id: u.name for u in p.units}
    return {
        "id": p.id,
        "name": p.name,
        "code": p.code,
        "categoryId": p.category_id,
        "category": p.category.name if p.category else None,
        "manufacturer": p.manufacturer,
        "activeSubstance": p.active_substance,
        "animals": p.animals or [],
        "baseUnit": p.base_unit,
        "ikpuCode": p.ikpu_code,
        "packageCode": p.package_code,
        "vatRate": p.vat_rate,
        "marked": p.marked,
        "prescription": p.prescription,
        "storage": p.storage,
        "minStock": p.min_stock,
        "note": p.note,
        "isActive": p.is_active,
        "units": [unit_out(u) for u in p.units],
        "barcodes": [{"id": b.id, "code": b.code, "unit": unit_names.get(b.unit_id)} for b in p.barcodes],
        "stock": {**s, "nearestExpiry": iso(s["nearestExpiry"])},
        "lowStock": p.min_stock > 0 and s["sellable"] < p.min_stock,
        "lastCost": last_cost,
        "updatedAt": iso(p.updated_at),
    }


async def _last_costs(session, ids: list[int]) -> dict[int, float]:
    if not ids:
        return {}
    sub = (
        select(Batch.product_id, func.max(Batch.id).label("bid"))
        .where(Batch.product_id.in_(ids))
        .group_by(Batch.product_id)
        .subquery()
    )
    rows = await session.execute(select(Batch.product_id, Batch.unit_cost).join(sub, Batch.id == sub.c.bid))
    return {pid: cost for pid, cost in rows.all()}


async def load_product(session, pid: int) -> Product:
    p = await session.scalar(
        select(Product)
        .where(Product.id == pid)
        .options(selectinload(Product.units), selectinload(Product.barcodes))
        .execution_options(populate_existing=True)
    )
    if not p:
        raise HTTPException(404, "Tovar topilmadi")
    return p


async def full_out(session, p: Product) -> dict:
    q = await quantities(session, [p.id])
    lc = await _last_costs(session, [p.id])
    return product_out(p, q.get(p.id), lc.get(p.id))


async def _apply(session, p: Product, data: ProductIn) -> None:
    if data.code and await session.scalar(
        select(Product.id).where(Product.code == data.code, Product.id != (p.id or 0))
    ):
        raise HTTPException(409, f"«{data.code}» kodi boshqa tovarda bor")
    for field in (
        "name", "code", "category_id", "manufacturer", "active_substance", "animals", "base_unit", "ikpu_code",
        "package_code", "vat_rate", "marked", "prescription", "storage", "min_stock", "note", "is_active",
    ):  # fmt: skip
        setattr(p, field, getattr(data, field))

    units = list(data.units)
    if not any(u.factor == 1 for u in units):
        units.insert(0, UnitIn(name=data.base_unit, factor=1, price=0))
    factors = [u.factor for u in units]
    if len(set(factors)) != len(factors):
        raise HTTPException(422, "Bir xil koeffitsiyentli ikki birlik bo'lishi mumkin emas")
    names = [u.name.lower() for u in units]
    if len(set(names)) != len(names):
        raise HTTPException(422, "Birlik nomlari takrorlanmasin")
    if not any(u.is_default for u in units):
        units[0].is_default = True
    default_seen = False
    existing = {u.id: u for u in p.units} if p.id else {}
    keep: list[ProductUnit] = []
    for u in sorted(units, key=lambda x: x.factor):
        is_default = u.is_default and not default_seen
        default_seen = default_seen or is_default
        row = existing.pop(u.id, None) if u.id else None
        if row is None:
            row = ProductUnit(name=u.name, factor=u.factor, price=u.price, is_default=is_default)
        else:
            row.name, row.factor, row.price, row.is_default = u.name, u.factor, u.price, is_default
        if u.factor == 1:
            row.name = data.base_unit
        keep.append(row)
    p.units = keep
    await session.flush()

    by_name = {u.name.lower(): u for u in p.units}
    codes = [b.code for b in data.barcodes]
    if len(set(codes)) != len(codes):
        raise HTTPException(422, "Shtrix-kodlar takrorlanmasin")
    if codes:
        taken = await session.scalar(select(Barcode.code).where(Barcode.code.in_(codes), Barcode.product_id != p.id))
        if taken:
            raise HTTPException(409, f"«{taken}» shtrix-kodi boshqa tovarga biriktirilgan")
    old = {b.code: b for b in p.barcodes}
    new_list = []
    for b in data.barcodes:
        unit = by_name.get((b.unit or "").lower())
        row = old.pop(b.code, None) or Barcode(code=b.code)
        row.unit_id = unit.id if unit else None
        new_list.append(row)
    p.barcodes = new_list


@router.get("/products")
async def products(
    session: Session,
    q: str | None = None,
    category_id: int | None = Query(None, alias="categoryId"),
    animal: str | None = None,
    status: str = "active",  # active|inactive|all
    filter: str | None = None,  # low|expired|out|instock
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=500),
):
    stmt = select(Product)
    if status == "active":
        stmt = stmt.where(Product.is_active.is_(True))
    elif status == "inactive":
        stmt = stmt.where(Product.is_active.is_(False))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(like),
                Product.code.ilike(like),
                Product.active_substance.ilike(like),
                Product.manufacturer.ilike(like),
                exists().where(Barcode.product_id == Product.id, Barcode.code == q.strip()),
            )
        )
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    rows = list(await session.scalars(stmt.order_by(Product.name)))
    if animal:
        rows = [p for p in rows if animal in (p.animals or [])]
    stock = await quantities(session, [p.id for p in rows])
    if filter:
        empty = {"total": 0, "sellable": 0, "expired": 0}

        def keep(p: Product) -> bool:
            s = stock.get(p.id, empty)
            return {
                "low": p.min_stock > 0 and s["sellable"] < p.min_stock,
                "expired": s["expired"] > 0,
                "out": s["sellable"] == 0,
                "instock": s["sellable"] > 0,
            }.get(filter, True)

        rows = [p for p in rows if keep(p)]
    total = len(rows)
    rows = rows[(page - 1) * size : page * size]
    costs = await _last_costs(session, [p.id for p in rows])
    return {"total": total, "items": [product_out(p, stock.get(p.id), costs.get(p.id)) for p in rows]}


@router.get("/products/{pid}")
async def product_get(pid: int, session: Session):
    return await full_out(session, await load_product(session, pid))


@router.post("/products", status_code=201)
async def product_create(data: ProductIn, session: Session, request: Request):
    p = Product(name=data.name)
    session.add(p)
    await session.flush()
    await session.refresh(p, ["units", "barcodes"])
    await _apply(session, p, data)
    await session.flush()
    p = await load_product(session, p.id)
    details: dict = {"productId": p.id, "prices": {u.name: u.price for u in p.units}}
    if data.receive:
        purchase = await _receive(session, p, data.receive, request)
        details["received"] = {"qty": data.receive.qty, "cost": data.receive.cost, "doc": purchase.number}
    record(session, request, "product.create", p.name, details)
    await session.commit()
    return await full_out(session, await load_product(session, p.id))


def _pick_unit(p: Product, unit_id: int | None, unit_name: str | None) -> ProductUnit:
    if unit_id:
        unit = next((u for u in p.units if u.id == unit_id), None)
    elif unit_name:
        unit = next((u for u in p.units if u.name.lower() == unit_name.lower()), None)
    else:
        unit = next((u for u in p.units if u.is_default), None) or p.units[0]
    if unit is None:
        raise HTTPException(422, "Birlik topilmadi")
    return unit


async def _receive(session, p: Product, data: ReceiveIn, request: Request):
    unit = _pick_unit(p, data.unit_id, data.unit_name)
    return await ops.quick_receive(
        session,
        p,
        unit,
        qty=data.qty,
        cost=data.cost,
        user=request.state.user,
        source=data.source,
        supplier_id=data.supplier_id,
        paid=data.paid,
        method=data.method,
        expiry=data.expiry,
        batch_no=data.batch_no,
        sale_price=data.sale_price,
    )


@router.post("/products/{pid}/receive")
async def product_receive(pid: int, data: ReceiveIn, session: Session, request: Request):
    """Mavjud tovarga tez kirim: bir oynada miqdor, tan narx, sotuv narxi va muddat."""
    p = await load_product(session, pid)
    unit = _pick_unit(p, data.unit_id, data.unit_name)
    before = (await quantities(session, [pid])).get(pid, {}).get("total", 0)
    old_price = unit.price
    purchase = await _receive(session, p, data, request)
    record(
        session,
        request,
        "stock.receive",
        p.name,
        {
            "productId": p.id,
            "doc": purchase.number,
            "qty": data.qty,
            "unit": unit.name,
            "cost": data.cost,
            "total": data.qty * data.cost,
            "before": before,
            "after": before + data.qty * unit.factor,
            "baseUnit": p.base_unit,
            **(
                {"price": {"from": old_price, "to": data.sale_price}}
                if data.sale_price and data.sale_price != old_price
                else {}
            ),
        },
    )
    await session.commit()
    return await full_out(session, await load_product(session, pid))


@router.post("/products/{pid}/adjust")
async def product_adjust(pid: int, data: AdjustIn, session: Session, request: Request):
    """Qoldiqni qo'lda tuzatish: sabab majburiy, jurnalga «kim, qachon, nechtadan nechtaga» bo'lib yoziladi."""
    p = await load_product(session, pid)
    res = await ops.adjust_stock(session, p, data.qty, request.state.user, reason=data.reason, unit_cost=data.unit_cost)
    record(
        session,
        request,
        "stock.adjust",
        p.name,
        {
            "productId": p.id,
            "before": res.before,
            "after": res.after,
            "baseUnit": p.base_unit,
            "cost": res.cost,
            "reason": data.reason,
        },
    )
    await session.commit()
    return await full_out(session, await load_product(session, pid))


@router.get("/products/{pid}/history")
async def product_history(pid: int, session: Session, limit: int = Query(100, ge=1, le=500)):
    """Tovar bo'yicha kim, qachon, nimani o'zgartirgani (jurnal) va ombor harakatlari."""
    from app.audit import ACTION_LABELS
    from app.models import AuditLog, StockMove, User
    from app.routers.inventory import MOVE_LABELS

    p = await load_product(session, pid)
    logs = await session.scalars(
        select(AuditLog)
        .where(AuditLog.details["productId"].as_integer() == pid)
        .order_by(AuditLog.id.desc())
        .limit(limit)
    )
    users = {u.id: u.full_name or u.username for u in await session.scalars(select(User))}
    moves = await session.scalars(
        select(StockMove).where(StockMove.product_id == pid).order_by(StockMove.id.desc()).limit(limit)
    )
    return {
        "product": p.name,
        "baseUnit": p.base_unit,
        "log": [
            {
                "id": r.id,
                "createdAt": iso(r.created_at),
                "actor": r.actor,
                "action": r.action,
                "label": ACTION_LABELS.get(r.action, r.action),
                "details": r.details,
            }
            for r in logs
        ],
        "moves": [
            {
                "id": m.id,
                "createdAt": iso(m.created_at),
                "kind": m.kind,
                "label": MOVE_LABELS.get(m.kind, m.kind),
                "qty": m.qty,
                "cost": m.cost,
                "user": users.get(m.user_id or 0, "—"),
                "refType": m.ref_type,
                "refId": m.ref_id,
            }
            for m in moves
        ],
    }


@router.put("/products/{pid}")
async def product_update(pid: int, data: ProductIn, session: Session, request: Request):
    p = await load_product(session, pid)
    before = _snapshot(p)
    await _apply(session, p, data)
    await session.flush()
    p = await load_product(session, pid)
    changes = _changes(before, _snapshot(p))
    if changes:
        record(session, request, "product.update", p.name, {"productId": p.id, "changes": changes})
    await session.commit()
    return await full_out(session, await load_product(session, pid))


@router.delete("/products/{pid}")
async def product_delete(pid: int, session: Session, request: Request):
    p = await load_product(session, pid)
    used = await session.scalar(select(Batch.id).where(Batch.product_id == pid).limit(1)) or await session.scalar(
        select(SaleLine.id).where(SaleLine.product_id == pid).limit(1)
    )
    if used:
        p.is_active = False
        result = {"deleted": False, "archived": True}
    else:
        await session.delete(p)
        result = {"deleted": True, "archived": False}
    record(session, request, "product.update", p.name, result)
    await session.commit()
    return result


# ---------------------------------------------------------------- Excel

IMPORT_COLUMNS = [
    "Nomi", "Kod", "Shtrix-kod", "Kategoriya", "Ishlab chiqaruvchi", "Ta'sir qiluvchi modda", "Hayvonlar",
    "Asosiy birlik", "Narx (asosiy birlik)", "Qadoq nomi", "Qadoqdagi soni", "Narx (qadoq)",
    "IKPU", "Qadoq kodi", "QQS %", "Min qoldiq", "Qoldiq", "Kirim narxi (asosiy birlik)", "Yaroqlilik muddati", "Partiya",
]  # fmt: skip


def _num(v, default=0) -> float:
    if v is None or str(v).strip() == "":
        return default
    try:
        return float(str(v).replace(" ", "").replace(",", "."))
    except ValueError:
        return default


def _date(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%m.%Y", "%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


@router.get("/products-template.xlsx")
async def import_template():
    example = [
        "Ivermek 1% 50 ml", "IV-50", "4780000000017", "Parazitga qarshi", "Nita-Farm", "Ivermektin", "qoramol, qo'y",
        "ml", 900, "flakon", 50, 42000, "03004001001000000", "1503", 0, 5, 500, 650, "31.12.2027", "A-123",
    ]  # fmt: skip
    return xlsx.response(xlsx.workbook("Tovarlar", IMPORT_COLUMNS, [example]), "tovarlar-shablon.xlsx")


@router.post("/products/import")
async def products_import(session: Session, request: Request, me: Me, file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "Fayl 10 MB dan katta")
    try:
        rows = xlsx.read_rows(data)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, "Excel faylni o'qib bo'lmadi (.xlsx formatida bo'lsin)") from e
    cfg = await store.get(session, "tax")
    cats = {c.name.lower(): c for c in await session.scalars(select(Category))}
    created = updated = 0
    errors: list[str] = []
    opening: list[dict] = []
    for i, r in enumerate(rows, start=2):
        g = lambda *keys: next((r[k] for k in keys if r.get(k) not in (None, "")), None)  # noqa: E731, B023
        name = str(g("nomi", "name") or "").strip()
        if not name:
            errors.append(f"{i}-qator: nomi yo'q")
            continue
        code = str(g("kod") or "").strip() or None
        barcode = str(g("shtrix-kod", "barcode") or "").strip()
        if barcode.endswith(".0"):
            barcode = barcode[:-2]
        product = None
        if barcode:
            product = await session.scalar(select(Product).join(Barcode).where(Barcode.code == barcode))
        if product is None and code:
            product = await session.scalar(select(Product).where(Product.code == code))
        if product is None:
            product = await session.scalar(select(Product).where(func.lower(Product.name) == name.lower()))
        cat_name = str(g("kategoriya") or "").strip()
        cat = None
        if cat_name:
            cat = cats.get(cat_name.lower())
            if not cat:
                cat = Category(name=cat_name)
                session.add(cat)
                await session.flush()
                cats[cat_name.lower()] = cat
        base_unit = str(g("asosiy birlik") or "dona").strip()
        units = [UnitIn(name=base_unit, factor=1, price=int(_num(g("narx (asosiy birlik)", "narx"))), is_default=True)]
        pack, pack_n = str(g("qadoq nomi") or "").strip(), int(_num(g("qadoqdagi soni")))
        if pack and pack_n > 1:
            units.append(UnitIn(name=pack, factor=pack_n, price=int(_num(g("narx (qadoq)")))))
        payload = ProductIn(
            name=name,
            code=code,
            category_id=cat.id if cat else None,
            manufacturer=str(g("ishlab chiqaruvchi") or ""),
            active_substance=str(g("ta'sir qiluvchi modda", "modda") or ""),
            animals=[a.strip() for a in str(g("hayvonlar") or "").split(",") if a.strip()],
            base_unit=base_unit,
            ikpu_code=str(g("ikpu") or "").replace(".0", ""),
            package_code=str(g("qadoq kodi") or "").replace(".0", ""),
            vat_rate=int(_num(g("qqs %"), cfg["vatRate"] if cfg["regime"] == "vat" else 0)),
            min_stock=int(_num(g("min qoldiq"))),
            units=units,
            barcodes=[BarcodeIn(code=barcode)] if barcode else [],
        )
        try:
            async with session.begin_nested():
                if product is None:
                    product = Product(name=name)
                    session.add(product)
                    await session.flush()
                    await session.refresh(product, ["units", "barcodes"])
                    created += 1
                else:
                    await session.refresh(product, ["units", "barcodes"])
                    old_barcodes = [BarcodeIn(code=b.code) for b in product.barcodes if b.code != barcode]
                    payload.barcodes = old_barcodes + payload.barcodes
                    payload.units = [
                        UnitIn(id=u.id, name=u.name, factor=u.factor, price=u.price, is_default=u.is_default)
                        for u in product.units
                        if u.factor not in {x.factor for x in units}
                    ] + units
                    updated += 1
                await _apply(session, product, payload)
        except HTTPException as e:
            errors.append(f"{i}-qator ({name}): {e.detail}")
            continue
        qty = int(_num(g("qoldiq")))
        if qty > 0:
            opening.append(
                {
                    "product_id": product.id,
                    "unit_name": base_unit,
                    "factor": 1,
                    "qty": qty,
                    "cost": int(_num(g("kirim narxi (asosiy birlik)", "kirim narxi"))),
                    "expiry": _date(g("yaroqlilik muddati", "muddati")),
                    "batch_no": str(g("partiya") or ""),
                }
            )
    purchase_number = None
    if opening:
        p = await ops.create_opening_purchase(session, opening, me, note=f"Excel import: {file.filename}")
        purchase_number = p.number
    record(
        session,
        request,
        "product.import",
        file.filename,
        {"created": created, "updated": updated, "errors": len(errors)},
    )
    await session.commit()
    return {"created": created, "updated": updated, "errors": errors[:50], "openingPurchase": purchase_number}


@router.get("/products-export.xlsx")
async def products_export(session: Session):
    rows = list(await session.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.name)))
    stock = await quantities(session, [p.id for p in rows])
    costs = await _last_costs(session, [p.id for p in rows])
    out = []
    for p in rows:
        base = next((u for u in p.units if u.factor == 1), None)
        pack = next((u for u in sorted(p.units, key=lambda u: -u.factor) if u.factor > 1), None)
        s = stock.get(p.id, {"sellable": 0, "nearestExpiry": None})
        out.append(
            [
                p.name, p.code or "", p.barcodes[0].code if p.barcodes else "", p.category.name if p.category else "",
                p.manufacturer, p.active_substance, ", ".join(p.animals or []), p.base_unit, base.price if base else 0,
                pack.name if pack else "", pack.factor if pack else "", pack.price if pack else "",
                p.ikpu_code, p.package_code, p.vat_rate, p.min_stock, s["sellable"], round(costs.get(p.id, 0), 2),
                s["nearestExpiry"], "",
            ]
        )  # fmt: skip
    return xlsx.response(xlsx.workbook("Tovarlar", IMPORT_COLUMNS, out), "tovarlar.xlsx")
