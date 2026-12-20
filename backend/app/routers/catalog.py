"""Katalog: kategoriyalar, tovarlar, birliklar, shtrix-kodlar, Excel import/eksport."""

import asyncio
import json
import math
import re
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from pydantic import Field, ValidationError, field_validator, model_validator
from sqlalchemy import Text, cast, exists, func, or_, select
from sqlalchemy.orm import selectinload

from app import ops, store, tabular, xlsx
from app.audit import record
from app.db import search_words
from app.deps import COSTS, Me, Session, UserDep, revalidate
from app.models import (
    AuditLog,
    Barcode,
    Batch,
    Category,
    Product,
    ProductImage,
    ProductUnit,
    PurchaseLine,
    SaleLine,
    StockCountLine,
    StockMove,
    Supplier,
    User,
    WriteoffLine,
)
from app.schemas import MAX_PRICE, Day, Id, In, Money, Note, PayMethod, Price, iso
from app.stock import levels, quantities

router = APIRouter(prefix="/api", tags=["catalog"], dependencies=[UserDep])


# ---------------------------------------------------------------- Kategoriyalar


class CategoryIn(In):
    name: str = Field(min_length=1, max_length=120)
    position: int = Field(default=0, ge=0, le=100_000)


async def _category_free(session, name: str, exclude: int = 0) -> None:
    if await session.scalar(
        select(Category.id).where(func.lower(Category.name) == name.lower(), Category.id != exclude)
    ):
        raise HTTPException(409, "Bunday kategoriya bor")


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
async def category_create(data: CategoryIn, session: Session, request: Request):
    await _category_free(session, data.name)
    c = Category(name=data.name, position=data.position)
    session.add(c)
    record(session, request, "category.create", c.name)
    await session.commit()
    return {"id": c.id, "name": c.name, "position": c.position, "productsCount": 0}


@router.patch("/categories/{cid}")
async def category_update(cid: int, data: CategoryIn, session: Session, request: Request):
    c = await session.get(Category, cid)
    if not c:
        raise HTTPException(404, "Kategoriya topilmadi")
    await _category_free(session, data.name, cid)
    if c.name != data.name:
        record(
            session,
            request,
            "category.update",
            data.name,
            {"changes": [{"field": "Nomi", "from": c.name, "to": data.name}]},
        )
    c.name, c.position = data.name, data.position
    await session.commit()
    return {"id": c.id, "name": c.name, "position": c.position}


@router.delete("/categories/{cid}", status_code=204)
async def category_delete(cid: int, session: Session, request: Request):
    c = await session.get(Category, cid)
    if c:
        record(session, request, "category.delete", c.name)
        await session.delete(c)
        await session.commit()


# ---------------------------------------------------------------- Tovarlar


APOSTROPHES = str.maketrans({"'": "ʻ", "’": "ʻ", "‘": "ʻ", "`": "ʻ", "ʼ": "ʻ"})
ANIMAL_ALIASES = {
    "qoʻy": "qoʻy-echki", "echki": "qoʻy-echki", "qoʻy echki": "qoʻy-echki", "qoʻy-echkilar": "qoʻy-echki",
    "sigir": "qoramol", "mol": "qoramol", "buzoq": "qoramol", "qoramollar": "qoramol",
    "tovuq": "parranda", "parrandalar": "parranda", "kuchuk": "it", "itlar": "it", "mushuklar": "mushuk",
    "otlar": "ot", "quyonlar": "quyon", "baliqlar": "baliq", "asalarilar": "asalari",
}  # fmt: skip


def normalize_animals(items: list[str]) -> list[str]:
    """«Qo'y», «qoʻy-echki», «QOʻY» — bitta nom: filtr va hisobotlarda hayvon turi bo'linib ketmasin."""
    out: list[str] = []
    for raw in items:
        a = " ".join(raw.translate(APOSTROPHES).lower().split())
        a = ANIMAL_ALIASES.get(a, a)
        if a and a not in out:
            out.append(a)
    return out


class UnitIn(In):
    id: Id | None = None
    name: str = Field(min_length=1, max_length=30)
    factor: int = Field(ge=1, le=1_000_000)
    price: Price
    is_default: bool = False


class BarcodeIn(In):
    code: str = Field(min_length=1, max_length=64)
    unit: str | None = None  # birlik nomi; bo'sh — standart birlik


class ProductIn(In):
    name: str = Field(min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=40)
    category_id: Id | None = None
    manufacturer: str = Field(default="", max_length=160)
    active_substance: str = Field(default="", max_length=200)
    animals: list[Annotated[str, Field(max_length=40)]] = Field(default_factory=list, max_length=30)
    base_unit: str = Field(default="dona", min_length=1, max_length=20)
    ikpu_code: str = Field(default="", max_length=20)
    package_code: str = Field(default="", max_length=20)
    vat_rate: int = Field(default=0, ge=0, le=30)
    marked: bool = False
    prescription: bool = False
    storage: str = Field(default="", max_length=120)
    min_stock: int = Field(default=0, ge=0, le=100_000_000)
    note: Note = ""
    is_active: bool = True
    registration_no: str = Field(default="", max_length=60)
    country: str = Field(default="", max_length=60)
    dosage_form: str = Field(default="", max_length=60)
    storage_min: int | None = Field(default=None, ge=-80, le=60)
    storage_max: int | None = Field(default=None, ge=-80, le=60)
    withdrawal_meat: int | None = Field(default=None, ge=0, le=3650)
    withdrawal_milk: int | None = Field(default=None, ge=0, le=3650)
    non_returnable: bool = False
    units: list[UnitIn] = Field(default_factory=list, max_length=20)
    barcodes: list[BarcodeIn] = Field(default_factory=list, max_length=100)
    receive: "ReceiveIn | None" = None  # yaratishda darhol omborga qo'shish
    allow_duplicate: bool = False  # shu nomli tovar bor bo'lsa ham yaratish (foydalanuvchi tasdiqlagan)

    @field_validator("code")
    @classmethod
    def _empty_code(cls, v):
        return v or None

    @field_validator("animals")
    @classmethod
    def _animals(cls, v: list[str]) -> list[str]:
        return normalize_animals(v)

    @model_validator(mode="after")
    def _storage_range(self):
        if self.storage_min is not None and self.storage_max is not None and self.storage_min > self.storage_max:
            raise ValueError("Saqlash harorati: eng kami eng ko'pidan katta bo'lmasin")
        return self

    @field_validator("ikpu_code")
    @classmethod
    def _ikpu(cls, v: str) -> str:
        v = "".join(v.split())
        if v and not (v.isdigit() and len(v) == 17):
            raise ValueError("IKPU (MXIK) kodi 17 ta raqamdan iborat bo'lsin (tasnif.soliq.uz)")
        return v

    @field_validator("package_code")
    @classmethod
    def _package(cls, v: str) -> str:
        v = "".join(v.split())
        if v and not v.isdigit():
            raise ValueError("Qadoq kodi faqat raqamlardan iborat bo'lsin")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Tovar nomini yozing")
        return v


class ReceiveIn(In):
    """Tez kirim: miqdor va tan narx tanlangan birlikda (ko'rsatilmasa — asosiy sotuv birligi)."""

    unit_id: Id | None = None
    unit_name: str | None = Field(default=None, max_length=30)
    qty: int = Field(ge=1, le=10_000_000)
    cost: Price
    sale_price: Price | None = None
    expiry: Day | None = None
    batch_no: str = Field(default="", max_length=60)
    source: Literal["opening", "supplier", "cash"] = "opening"
    supplier_id: Id | None = None
    paid: Money = 0
    method: PayMethod = "cash"


class AdjustIn(In):
    qty: int = Field(ge=0, le=100_000_000)  # yangi qoldiq, asosiy birlikda
    reason: str = Field(min_length=3, max_length=200)
    unit_cost: float | None = Field(default=None, ge=0, le=MAX_PRICE)  # partiya yo'q bo'lsa — 1 asosiy birlik tan narxi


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
    "storage": "Saqlash sharoiti",
    "package_code": "Qadoq kodi",
    "is_active": "Faol",
    "registration_no": "Ro'yxatdan o'tganlik guvohnomasi",
    "country": "Ishlab chiqarilgan mamlakat",
    "dosage_form": "Dori shakli",
    "storage_min": "Saqlash harorati (min)",
    "storage_max": "Saqlash harorati (max)",
    "withdrawal_meat": "Go'sht uchun kutish muddati",
    "withdrawal_milk": "Sut uchun kutish muddati",
    "non_returnable": "Qaytarilmaydi",
}


def _snapshot(p: Product) -> dict:
    snap = {f: getattr(p, f) for f in FIELD_LABELS if f != "category_id"}
    snap["category_id"] = p.category.name if p.category else None
    for u in p.units:
        snap[f"price:{u.name}"] = u.price
        snap[f"factor:{u.name}"] = u.factor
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
        elif key.startswith("factor:"):
            label = f"Qadoqdagi soni ({key[7:]})"
        elif key == "barcodes":
            label = "Shtrix-kodlar"
        else:
            label = FIELD_LABELS.get(key, key)
        out.append({"field": label, "from": a, "to": b})
    return out


def unit_out(u: ProductUnit) -> dict:
    return {"id": u.id, "name": u.name, "factor": u.factor, "price": u.price, "isDefault": u.is_default}


IMAGE_MIME = {"image/webp": b"RIFF", "image/jpeg": bytes([0xFF, 0xD8, 0xFF]), "image/png": bytes([0x89]) + b"PNG"}
IMAGE_LIMITS = {"thumb": 80_000, "full": 600_000}  # bayt (base64 dan oldin)


def _image(data_url: str, kind: str) -> str:
    """data:image/...;base64,... — turi va hajmini tekshiradi (SVG/HTML qabul qilinmaydi)."""
    import base64
    import binascii

    head, _, b64 = data_url.partition(",")
    mime = head.removeprefix("data:").removesuffix(";base64")
    if not head.startswith("data:") or not head.endswith(";base64") or mime not in IMAGE_MIME:
        raise HTTPException(422, "Rasm WebP, JPEG yoki PNG boʻlsin")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Rasm fayli buzilgan") from None
    if not raw.startswith(IMAGE_MIME[mime]) or (mime == "image/webp" and raw[8:12] != b"WEBP"):
        raise HTTPException(422, "Rasm fayli turi mos emas")
    if len(raw) > IMAGE_LIMITS[kind]:
        raise HTTPException(413, "Rasm juda katta")
    return f"data:{mime};base64,{base64.b64encode(raw).decode()}"


async def _thumbs(session, ids: list[int], *, full: bool = False) -> dict[int, str]:
    """full=True — katta kartalar (setka ko'rinishi) uchun to'liq rasm; aks holda kichik nusxa."""
    if not ids:
        return {}
    col = ProductImage.full if full else ProductImage.thumb
    rows = await session.execute(select(ProductImage.product_id, col).where(ProductImage.product_id.in_(ids)))
    return dict(rows.all())


def product_out(p: Product, stock: dict | None = None, last_cost: float | None = None, *, costs: bool = True) -> dict:
    """costs=False — tannarx va ombor qiymati ko'rsatilmaydi (kassir)."""
    s = dict(stock or {"total": 0, "sellable": 0, "expired": 0, "value": 0, "nearestExpiry": None})
    if not costs:
        s.pop("value", None)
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
        "registrationNo": p.registration_no or "",
        "country": p.country or "",
        "dosageForm": p.dosage_form or "",
        "storageMin": p.storage_min,
        "storageMax": p.storage_max,
        "withdrawalMeat": p.withdrawal_meat,
        "withdrawalMilk": p.withdrawal_milk,
        "nonReturnable": bool(p.non_returnable),
        "minStock": p.min_stock,
        "note": p.note,
        "isActive": p.is_active,
        "units": [unit_out(u) for u in p.units],
        "barcodes": [{"id": b.id, "code": b.code, "unit": unit_names.get(b.unit_id)} for b in p.barcodes],
        "stock": {**s, "nearestExpiry": iso(s["nearestExpiry"])},
        "lowStock": p.min_stock > 0 and s["sellable"] < p.min_stock,
        "lastCost": last_cost if costs else None,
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


async def full_out(session, p: Product, me: User) -> dict:
    q = await quantities(session, [p.id])
    lc = await _last_costs(session, [p.id])
    out = product_out(p, q.get(p.id), lc.get(p.id), costs=me.role in COSTS)
    out["hasMoves"] = await _has_stock_history(session, p.id)  # asosiy birlik va koeffitsiyentlar qulflanadi
    img = await session.get(ProductImage, p.id)
    out["thumb"] = img.thumb if img else None
    out["image"] = img.full if img else None
    out["createdAt"] = iso(p.created_at)
    return out


VAT_RATES = {0, 6, 12}  # QQSsiz, soddalashtirilgan QQS (6%), umumiy QQS (12%)


async def _has_stock_history(session, pid: int | None) -> bool:
    return bool(pid) and bool(await session.scalar(select(Batch.id).where(Batch.product_id == pid).limit(1)))


async def _apply(session, p: Product, data: ProductIn, *, creating: bool = False) -> None:
    if data.vat_rate not in VAT_RATES and (creating or data.vat_rate != p.vat_rate):
        raise HTTPException(422, "QQS stavkasi 0, 6 yoki 12% bo'lsin")
    renamed = creating or data.name.lower() != (p.name or "").lower()
    if (
        renamed
        and not data.allow_duplicate
        and await session.scalar(
            select(Product.id).where(
                func.lower(Product.name) == data.name.lower(), Product.id != (p.id or 0), Product.is_active.is_(True)
            )
        )
    ):
        raise HTTPException(409, f"«{data.name}» nomli tovar allaqachon bor — qoldiq ikkiga bo'linib ketmasin")
    if not creating and await _has_stock_history(session, p.id):
        # Qoldiq asosiy birlikda saqlanadi: birlik yoki koeffitsient almashsa, mavjud qoldiq va narxlar ma'nosi buziladi
        if data.base_unit != p.base_unit:
            raise HTTPException(422, "Omborda harakati bor tovarning asosiy birligini o'zgartirib bo'lmaydi")
        old_factors = {u.id: u.factor for u in p.units}
        for u in data.units:
            if u.id in old_factors and old_factors[u.id] != u.factor:
                raise HTTPException(
                    422, f"«{u.name}» birligining koeffitsiyentini o'zgartirib bo'lmaydi: omborda harakati bor"
                )
    if data.code and await session.scalar(
        select(Product.id).where(func.lower(Product.code) == data.code.lower(), Product.id != (p.id or 0))
    ):
        raise HTTPException(409, f"«{data.code}» kodi boshqa tovarda bor")
    if data.category_id and data.category_id != p.category_id:
        p.category = await session.get(Category, data.category_id)
        if p.category is None:
            raise HTTPException(404, "Kategoriya topilmadi")
    if p.id and data.base_unit != p.base_unit and not data.units:
        raise HTTPException(422, "Birliklar ro'yxati bo'sh")
    for field in (
        "name", "code", "category_id", "manufacturer", "active_substance", "animals", "base_unit", "ikpu_code",
        "package_code", "vat_rate", "marked", "prescription", "storage", "min_stock", "note", "is_active",
        "registration_no", "country", "dosage_form", "storage_min", "storage_max", "withdrawal_meat",
        "withdrawal_milk", "non_returnable",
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


def _filtered_products(q, category_id, animal, status, filter):
    stmt = select(Product)
    if status == "active":
        stmt = stmt.where(Product.is_active.is_(True))
    elif status == "inactive":
        stmt = stmt.where(Product.is_active.is_(False))
    if q and q.strip():
        stmt = stmt.where(
            or_(
                search_words(Product.search_text, q),
                exists().where(Barcode.product_id == Product.id, Barcode.code == q.strip()),
            )
        )
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if animal and (norm := normalize_animals([animal])):
        stmt = stmt.where(
            cast(Product.animals, Text).contains(json.dumps(norm[0], ensure_ascii=False), autoescape=True)
        )
    if filter in ("low", "expired", "out", "instock"):
        lv = levels()
        stmt = stmt.outerjoin(lv, lv.c.product_id == Product.id)
        have = func.coalesce(lv.c.sellable, 0)
        stmt = {
            "low": lambda: stmt.where(Product.min_stock > 0, have < Product.min_stock),
            "expired": lambda: stmt.where(func.coalesce(lv.c.expired, 0) > 0),
            "out": lambda: stmt.where(have == 0),
            "instock": lambda: stmt.where(have > 0),
        }[filter]()
    return stmt


@router.get("/products")
async def products(
    session: Session,
    me: Me,
    q: str | None = Query(None, max_length=200),
    category_id: int | None = Query(None, alias="categoryId"),
    animal: str | None = Query(None, max_length=40),
    status: str = "active",  # active|inactive|all
    filter: str | None = None,  # low|expired|out|instock
    page: int = Query(1, ge=1, le=1_000_000),
    size: int = Query(50, ge=1, le=500),
    images: str = Query("thumb", pattern="^(thumb|full|none)$"),
    sort: str = Query("name", pattern="^(name|new|stock|cheap|expensive)$"),
):
    stmt = _filtered_products(q, category_id, animal, status, filter)
    order = [Product.search_text, Product.id]
    if sort == "new":
        order = [Product.id.desc()]
    if filter == "quick":
        # Narxi bor, sotishga yetadigan birlikni aynan kassadagi tartibda tanlaymiz.
        lv = levels()
        stmt = stmt.join(lv, lv.c.product_id == Product.id).where(Product.is_active.is_(True))
        price = (
            select(ProductUnit.price)
            .where(ProductUnit.product_id == Product.id, ProductUnit.price > 0, ProductUnit.factor <= lv.c.sellable)
            .order_by(ProductUnit.is_default.desc(), ProductUnit.factor, ProductUnit.id)
            .correlate(Product, lv).limit(1).scalar_subquery()
        )
        stmt = stmt.where(price.is_not(None))
        if sort == "stock":
            order.insert(0, lv.c.sellable.desc())
        if sort in ("cheap", "expensive"):
            order.insert(0, price.desc() if sort == "expensive" else price)
    total = await session.scalar(select(func.count()).select_from(stmt.with_only_columns(Product.id).subquery()))
    rows = list(await session.scalars(stmt.order_by(*order).offset((page - 1) * size).limit(size)))
    ids = [p.id for p in rows]
    stock = await quantities(session, ids)
    show = me.role in COSTS
    costs = await _last_costs(session, ids) if show else {}
    thumbs = {} if images == "none" else await _thumbs(session, ids, full=images == "full")
    return {
        "total": total,
        "items": [
            {**product_out(p, stock.get(p.id), costs.get(p.id), costs=show), "thumb": thumbs.get(p.id)} for p in rows
        ],
    }


@router.get("/products/{pid}")
async def product_get(pid: int, session: Session, me: Me):
    return await full_out(session, await load_product(session, pid), me)


@router.post("/products", status_code=201)
async def product_create(data: ProductIn, session: Session, request: Request, me: Me):
    p = Product(name=data.name)
    session.add(p)
    await session.flush()
    await session.refresh(p, ["units", "barcodes"])
    await _apply(session, p, data, creating=True)
    await session.flush()
    p = await load_product(session, p.id)
    details: dict = {"productId": p.id, "prices": {u.name: u.price for u in p.units}}
    if data.receive:
        purchase = await _receive(session, p, data.receive, request)
        details["received"] = {"qty": data.receive.qty, "cost": data.receive.cost, "doc": purchase.number}
    record(session, request, "product.create", p.name, details)
    await session.commit()
    return await full_out(session, await load_product(session, p.id), me)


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
    if data.source == "supplier" and data.supplier_id and not await session.get(Supplier, data.supplier_id):
        raise HTTPException(404, "Yetkazib beruvchi topilmadi")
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
async def product_receive(pid: int, data: ReceiveIn, session: Session, request: Request, me: Me):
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
    return await full_out(session, await load_product(session, pid), me)


@router.post("/products/{pid}/adjust")
async def product_adjust(pid: int, data: AdjustIn, session: Session, request: Request, me: Me):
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
    return await full_out(session, await load_product(session, pid), me)


# Tafsilotida "productId" yoziladigan amallar (faqat shular orasidan qidiriladi — jurnal katta bo'lsa ham tez)
PRODUCT_ACTIONS = ("product.create", "product.update", "product.delete", "stock.receive", "stock.adjust")


@router.get("/products/{pid}/history")
async def product_history(pid: int, session: Session, me: Me, limit: int = Query(100, ge=1, le=500)):
    """Tovar bo'yicha kim, qachon, nimani o'zgartirgani (jurnal) va ombor harakatlari."""
    from app.audit import ACTION_LABELS
    from app.routers.inventory import MOVE_LABELS

    if me.role not in COSTS:  # tarixda tannarxlar bor
        raise HTTPException(403, "Tovar tarixi sizga ochiq emas")
    p = await load_product(session, pid)
    logs = await session.scalars(
        select(AuditLog)
        .where(AuditLog.action.in_(PRODUCT_ACTIONS), AuditLog.details["productId"].as_integer() == pid)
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
async def product_update(pid: int, data: ProductIn, session: Session, request: Request, me: Me):
    p = await load_product(session, pid)
    before = _snapshot(p)
    await _apply(session, p, data)
    await session.flush()
    p = await load_product(session, pid)
    changes = _changes(before, _snapshot(p))
    if changes:
        record(session, request, "product.update", p.name, {"productId": p.id, "changes": changes})
    await session.commit()
    return await full_out(session, await load_product(session, pid), me)


class ImageIn(In):
    thumb: str = Field(max_length=120_000)
    full: str = Field(max_length=850_000)


@router.put("/products/{pid}/image")
async def product_image_set(pid: int, data: ImageIn, session: Session, me: Me, request: Request):
    p = await load_product(session, pid)
    thumb, full = _image(data.thumb, "thumb"), _image(data.full, "full")
    img = await session.get(ProductImage, pid)
    if img:
        img.thumb, img.full = thumb, full
    else:
        session.add(ProductImage(product_id=pid, thumb=thumb, full=full))
    record(session, request, "product.image", p.name, {"productId": pid})
    await session.commit()
    return await full_out(session, p, me)


@router.delete("/products/{pid}/image")
async def product_image_delete(pid: int, session: Session, me: Me, request: Request):
    p = await load_product(session, pid)
    img = await session.get(ProductImage, pid)
    if img:
        await session.delete(img)
        record(session, request, "product.image", p.name, {"productId": pid, "removed": True})
        await session.commit()
    return await full_out(session, p, me)


@router.delete("/products/{pid}")
async def product_delete(pid: int, session: Session, request: Request):
    """Hech qayerda ishlatilmagan tovar o'chiriladi; aks holda arxivga olinadi (hujjatlar buzilmasin)."""
    p = await load_product(session, pid)
    used = False
    for model in (Batch, SaleLine, PurchaseLine, StockCountLine, WriteoffLine):
        if await session.scalar(select(model.id).where(model.product_id == pid).limit(1)):
            used = True
            break
    if used:
        p.is_active = False
        result = {"deleted": False, "archived": True}
    else:
        await session.delete(p)
        result = {"deleted": True, "archived": False}
    record(session, request, "product.delete", p.name, {"productId": pid, **result})
    await session.commit()
    return result


# ---------------------------------------------------------------- Excel

IMPORT_COLUMNS = [
    "Nomi", "Kod", "Shtrix-kod", "Kategoriya", "Ishlab chiqaruvchi", "Ta'sir qiluvchi modda", "Hayvonlar",
    "Asosiy birlik", "Narx (asosiy birlik)", "Qadoq nomi", "Qadoqdagi soni", "Narx (qadoq)",
    "IKPU", "Qadoq kodi", "QQS %", "Min qoldiq", "Qoldiq", "Kirim narxi (asosiy birlik)", "Yaroqlilik muddati", "Partiya",
    "Mamlakat", "Dori shakli", "Guvohnoma", "Saqlash", "Minimal harorat", "Maksimal harorat",
    "Go‘sht kutish kunlari", "Sut kutish kunlari", "Markirovka", "Retsept", "Qaytarilmaydi", "Izoh", "Faol",
    "Standart birlik", "Qo‘shimcha birliklar", "Shtrix-kod birliklari",
]  # fmt: skip

# Shablonda namunaviy qator yo'q (adashib bazaga import bo'lib qolmasin) — format sarlavha izohlarida yoziladi
IMPORT_NOTES = {
    "Nomi": "Majburiy ustun.",
    "Shtrix-kod": "Matn formatida. Bir nechta kodni nuqtali vergul bilan ajrating.",
    "Standart birlik": "Kassada birinchi tanlanadigan birlik nomi.",
    "Markirovka": "Ha yoki yo‘q. Retsept, Qaytarilmaydi va Faol ustunlari ham shu shaklda.",
    "Qo‘shimcha birliklar": 'JSON ro‘yxati, masalan [{"name":"blok","factor":100,"price":50000}].',
    "Shtrix-kod birliklari": 'JSON lug‘ati, masalan {"00123":"quti"}.',
    "Hayvonlar": "Vergul bilan: qoramol, qo'y, parranda.",
    "Asosiy birlik": "Eng kichik sotiladigan birlik: dona, ml, tabletka.",
    "Narx (asosiy birlik)": "Bitta asosiy birlikning sotish narxi, so'm.",
    "Qadoq nomi": "Ixtiyoriy: flakon, quti.",
    "Qadoqdagi soni": "Bitta qadoqda nechta asosiy birlik bor.",
    "IKPU": "17 xonali MXIK kodi (tasnif.soliq.uz).",
    "Qoldiq": "Hozirgi qoldiq, asosiy birlikda.",
    "Kirim narxi (asosiy birlik)": "Bitta asosiy birlikning tan narxi, so'm.",
    "Yaroqlilik muddati": "kk.oo.yyyy ko'rinishida.",
}

MAX_IMPORT_FILE = 10 * 1024 * 1024

# Ustunni tanish: shablon nomi (kichik harfda) → boshqa fayllarda uchraydigan sarlavhalar (o'zbek, rus, ingliz)
COLUMN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "nomi": ("nomi", "nom", "nomlanishi", "tovar nomi", "tovar", "tovarlar", "mahsulot", "mahsulot nomi", "preparat",
             "dori", "dori nomi", "наименование", "название", "товар", "номенклатура", "препарат", "name",
             "product", "product name", "item", "item name", "title", "description"),
    "kod": ("kod", "artikul", "ichki kod", "код", "артикул", "code", "sku", "article", "item code"),
    "shtrix-kod": ("shtrix-kod", "shtrix kod", "shtrixkod", "shtrix", "barcode", "bar code", "штрихкод",
                   "штрих-код", "штрих код", "ean", "ean13", "gtin"),
    "kategoriya": ("kategoriya", "guruh", "turkum", "категория", "группа", "category", "group"),
    "ishlab chiqaruvchi": ("ishlab chiqaruvchi", "firma", "brend", "zavod", "производитель", "изготовитель",
                           "бренд", "manufacturer", "brand", "vendor", "maker"),
    "ta'sir qiluvchi modda": ("ta'sir qiluvchi modda", "ta'sir etuvchi modda", "modda", "tarkibi", "tarkib",
                              "действующее вещество", "мнн", "состав", "substance", "active substance",
                              "composition"),
    "hayvonlar": ("hayvonlar", "hayvon", "животные", "вид животных", "animals", "species"),
    "asosiy birlik": ("asosiy birlik", "birlik", "o'lchov birligi", "o'lchov", "ед. изм.", "ед.изм.", "ед изм",
                      "единица", "единица измерения", "ед", "base unit", "unit", "uom", "measure"),
    "narx (asosiy birlik)": ("narx (asosiy birlik)", "narx", "narxi", "sotish narxi", "sotuv narxi", "chakana narx",
                             "chakana narxi", "цена", "цена продажи", "розничная цена", "продажная цена",
                             "цена розн", "price", "sale price", "retail price", "selling price"),
    "qadoq nomi": ("qadoq nomi", "qadoq", "упаковка", "pack", "package"),
    "qadoqdagi soni": ("qadoqdagi soni", "qadoqda", "в упаковке", "кол-во в упаковке", "pack size", "per pack"),
    "narx (qadoq)": ("narx (qadoq)", "qadoq narxi", "цена упаковки", "pack price"),
    "ikpu": ("ikpu", "mxik", "ikpu code", "ikpu kodi", "mxik kodi", "ikpu (mxik)", "икпу", "мхик"),
    "qadoq kodi": ("qadoq kodi", "код упаковки", "package code"),
    "qqs %": ("qqs %", "qqs", "vat rate", "ндс", "ндс %", "vat", "vat %"),
    "min qoldiq": ("min qoldiq", "minimal qoldiq", "мин остаток", "минимальный остаток", "min stock"),
    "qoldiq": ("qoldiq", "miqdor", "miqdori", "soni", "количество", "остаток", "кол-во", "qty", "quantity",
               "stock", "on hand"),
    "kirim narxi (asosiy birlik)": ("kirim narxi (asosiy birlik)", "kirim narxi", "tan narx", "tan narxi", "tannarx",
                                    "olish narxi", "xarid narxi", "закупочная цена", "цена закупки",
                                    "себестоимость", "приходная цена", "cost", "purchase price", "cost price",
                                    "buy price"),
    "yaroqlilik muddati": ("yaroqlilik muddati", "muddati", "yaroqlilik", "amal qilish muddati", "срок годности",
                           "годен до", "срок", "expiry", "expiry date", "exp", "exp date", "best before"),
    "partiya": ("partiya", "partiya raqami", "seriya", "партия", "серия", "batch", "lot", "series", "batch no"),
    "mamlakat": ("davlat", "ishlab chiqarilgan mamlakat", "country", "страна", "страна производства"),
    "dori shakli": ("shakli", "dosage form", "лекарственная форма", "форма выпуска"),
    "guvohnoma": ("ro'yxat raqami", "sertifikat", "registration no", "регистрационный номер"),
    "saqlash": ("saqlash sharoiti", "storage", "условия хранения"),
    "minimal harorat": ("min harorat", "storage min", "мин температура"),
    "maksimal harorat": ("max harorat", "storage max", "макс температура"),
    "go‘sht kutish kunlari": ("go'sht", "withdrawal meat", "go'sht uchun kutish muddati"),
    "sut kutish kunlari": ("sut", "withdrawal milk", "sut uchun kutish muddati"),
    "markirovka": ("marked", "маркировка"),
    "retsept": ("retsept bilan", "prescription", "рецепт", "по рецепту"),
    "qaytarilmaydi": ("non returnable", "невозвратный"),
    "izoh": ("eslatma", "note", "notes", "примечание"),
    "faol": ("active", "is active", "активный"),
    "standart birlik": ("default unit", "основная единица"),
    "qo‘shimcha birliklar": ("units", "extra units"),
    "shtrix-kod birliklari": ("barcode units",),
}  # fmt: skip
_SYNONYMS: dict[str, list[str]] = {}  # _norm_header dan o'tgan ko'rinishi (pastda to'ldiriladi)
TOTAL_ROWS = {"jami", "итого", "всего", "total", "jami:", "итого:"}


def _norm_header(v) -> str:
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(v or "")).lower()
    for ch in "ʻʼ`’‘":
        s = s.replace(ch, "'")
    s = s.replace("*", " ").replace("№", " ").replace("_", " ")
    return " ".join(s.split()).strip(" :.")


def _header_score(header: str, key: str) -> int:
    if not header:
        return 0
    bare = " ".join(re.sub(r"\(.*?\)", " ", header).split())
    best = 0
    for syn in _SYNONYMS[key]:
        if header == syn:
            return 1000 + len(syn)
        if bare == syn:
            best = max(best, 500 + len(syn))
        elif len(syn) >= 4 and re.search(rf"(^|[^\w']){re.escape(syn)}($|[^\w'])", header):
            best = max(best, len(syn))
    return best


_SYNONYMS.update({k: [_norm_header(x) for x in (k, *v)] for k, v in COLUMN_SYNONYMS.items()})


def _map_columns(header: list) -> dict[int, str]:
    pairs = sorted(
        (
            (sc, i, key)
            for i, h in enumerate(header)
            for key in COLUMN_SYNONYMS
            if (sc := _header_score(_norm_header(h), key))
        ),
        reverse=True,
    )
    used_cols: set[int] = set()
    out: dict[int, str] = {}
    for _sc, i, key in pairs:
        if i in used_cols or key in out.values():
            continue
        out[i] = key
        used_cols.add(i)
    return out


def _is_num(v) -> bool:
    if isinstance(v, int | float) and not isinstance(v, bool):
        return True
    t = "".join(str(v).split()).replace(",", ".").replace("'", "")
    return bool(t) and bool(re.fullmatch(r"-?\d+(\.\d+)?", t))


def _filled(v) -> bool:
    return v is not None and str(v).strip() != ""


def read_import(data: bytes, filename: str) -> tuple[list[dict], dict[str, str], list[str]]:
    """Istalgan jadval faylidan tovar qatorlari. Sarlavha qatorini va ustunlarni o'zi topadi.
    Qaytaradi: qatorlar ({"#": qator raqami, "nomi": ..., ...}), tanilgan ustunlar, e'tiborsiz qolgan ustunlar."""
    sheets = tabular.read(data, filename)
    labels = {k.lower(): k for k in IMPORT_COLUMNS}
    out, mapping, ignored = [], {}, []
    for sn, sheet in enumerate(sheets, 1):
        nonempty = [(i, r) for i, r in enumerate(sheet) if any(_filled(v) for v in r)]
        if not nonempty:
            continue
        prefix = f"{sn}-varaq · " if len(sheets) > 1 else ""
        candidates = []
        for idx, row in nonempty[:30]:
            cols = _map_columns(row)
            exact = sum(_norm_header(row[i]) in _SYNONYMS[k] for i, k in cols.items())
            if "nomi" in cols.values() and (exact or len(cols) >= 2):
                candidates.append((exact, len(cols), -idx, cols))
        hidx = -1
        if candidates:
            _, _, neg, cols = max(candidates)
            hidx = -neg
        elif len(sheets) == 1:
            body = [r for _, r in nonempty[:200]]
            width = max(map(len, body))
            text_cols = [i for i in range(width) if sum(
                i < len(r) and _filled(r[i]) and not _is_num(r[i]) for r in body
            ) >= len(body) * 0.6]
            nums = [i for i in range(width) if sum(
                i < len(r) and _is_num(r[i]) for r in body
            ) >= len(body) * 0.6]
            if not text_cols:
                continue
            cols = {text_cols[0]: "nomi"}
            if len(nums) == 1:
                cols[nums[0]] = "narx (asosiy birlik)"
        else:
            ignored.append(prefix + "Nomi ustuni topilmadi, varaq olinmadi")
            continue
        header = sheet[hidx] if hidx >= 0 else []
        for i, k in sorted(cols.items()):
            mapping[prefix + labels[k]] = str(header[i]).strip() if i < len(header) else f"{i + 1}-ustun"
        width = max(len(r) for _, r in nonempty)
        for i in range(width):
            if i not in cols and any(n >= hidx and i < len(r) and _filled(r[i]) for n, r in nonempty):
                ignored.append(prefix + (str(header[i]) if i < len(header) and _filled(header[i]) else f"{i+1}-ustun"))
        for idx, row in nonempty:
            if idx <= hidx:
                continue
            rec = {"#": (prefix + str(idx + 1) if prefix else idx + 1), **{k: row[i] for i, k in cols.items() if i < len(row)}}
            if _norm_header(rec.get("nomi")) in TOTAL_ROWS:
                continue
            if header and all(i < len(row) and _norm_header(row[i]) == _norm_header(header[i]) for i in cols):
                continue
            out.append(rec)
            if len(out) > xlsx.MAX_IMPORT_ROWS:
                raise xlsx.BadFile(f"Bitta faylda {xlsx.MAX_IMPORT_ROWS} tadan koʻp qator boʻlmasin")
    return out, mapping, ignored


class RowError(ValueError):
    """Excel qatoridagi xato — qator o'tkazib yuboriladi, sababi ro'yxatda ko'rsatiladi."""


def _text(v) -> str:
    """Katak matni. Excel sonlari (1503.0) butun ko'rinishda, NBSP va ortiqcha bo'shliqlarsiz."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e18:
        v = int(v)
    return " ".join(str(v).split())


def _num(v, label: str) -> float | None:
    """Son (bo'sh katak — None). Yozilgan, lekin son bo'lmagan qiymat jim 0 ga aylanmaydi — xato sifatida chiqadi."""
    if v is None:
        return None
    if isinstance(v, bool):
        raise RowError(f"«{label}» son bo‘lishi kerak")
    if isinstance(v, int | float):
        out = float(v)
    else:
        s = "".join(str(v).lower().split()).translate(APOSTROPHES).replace("ʻ", "")
        for tail in ("som", "сум", "uzs", "%"):
            s = s.removesuffix(tail.replace("'", ""))
        if not s:
            return None
        if re.fullmatch(r"[+-]?[1-9]\d{0,2}[.,]\d{3}", s):
            raise RowError(f"«{label}» noaniq ({s}). Minglikni bo‘sh joy bilan yozing yoki sonni ajratmang")
        if "," in s and "." in s:  # 1,234.50 yoki 1.234,50
            group, decimal = (".", ",") if s.rindex(",") > s.rindex(".") else (",", ".")
            if not re.fullmatch(rf"[+-]?\d{{1,3}}(?:{re.escape(group)}\d{{3}})+{re.escape(decimal)}\d+", s):
                raise RowError(f"«{label}» son formati noto‘g‘ri")
            s = s.replace(group, "")
        elif re.fullmatch(r"[+-]?\d{1,3}([.,])\d{3}(?:\1\d{3})+", s):
            s = s.replace(".", "").replace(",", "")
        try:
            out = float(s.replace(",", "."))
        except ValueError as e:
            raise RowError(f"«{label}» son emas: {_text(v)[:30]}") from e
    if not math.isfinite(out) or abs(out) > 1e15:
        raise RowError(f"«{label}» qiymati juda katta")
    return out


def _int(v, label: str) -> int | None:
    n = _num(v, label)
    if n is not None and not n.is_integer():
        raise RowError(f"«{label}» butun son bo‘lishi kerak. Qiymatni asosiy birlikda kiriting")
    return None if n is None else int(n)


def _flag(v, old, label):
    if v is None:
        return bool(old)
    text = _norm_header(v)
    if v == 1 or text in {"ha", "1", "да", "yes", "true", "+"}:
        return True
    if text in {"yo'q", "yoq", "нет", "no", "false", "-"} or v == 0 or text == "0":
        return False
    raise RowError(f"«{label}» uchun ha yoki yo‘q yozing")


def _structured(value, kind, label):
    if value is None:
        return kind()
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise RowError(f"«{label}» JSON shaklida emas") from exc
    if not isinstance(value, kind):
        raise RowError(f"«{label}» formati noto‘g‘ri")
    return value


def _date(v, label: str = "Yaroqlilik muddati") -> date | None:
    if v is None or _text(v) == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _text(v)
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%y", "%m.%Y", "%m/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise RowError(f"«{label}» sana emas: {s[:30]} (namuna: 31.12.2027)")


@router.get("/products-template.xlsx")
async def import_template():
    return await xlsx.download("tovarlar-shablon.xlsx", "Tovarlar", IMPORT_COLUMNS, [], notes=IMPORT_NOTES)


def _cells(row: dict):
    def get(*keys: str):
        return next((row[k] for k in keys if row.get(k) is not None and _text(row[k]) != ""), None)

    return get


def _import_units(product: Product | None, g) -> list[UnitIn]:
    """Qator bo'yicha birliklar. Mavjud tovarda: bo'sh katak — eski qiymat qoladi, boshqa birliklarga tegilmaydi."""
    base_name = _text(g("asosiy birlik"))
    base_price = _int(g("narx (asosiy birlik)", "narx"), "Narx (asosiy birlik)")
    pack_name = _text(g("qadoq nomi"))
    pack_n = _int(g("qadoqdagi soni"), "Qadoqdagi soni")
    pack_price = _int(g("narx (qadoq)"), "Narx (qadoq)")
    units = [
        UnitIn(id=u.id, name=u.name, factor=u.factor, price=u.price, is_default=u.is_default)
        for u in (product.units if product else [])
    ]
    base = next((u for u in units if u.factor == 1), None)
    if base is None:
        base = UnitIn(name=base_name or (product.base_unit if product else "dona"), factor=1, price=0, is_default=True)
        units.insert(0, base)
    if base_name:
        base.name = base_name
    if base_price is not None:
        base.price = base_price
    if pack_n is None and (pack_name or pack_price is not None):
        matches = [u for u in units if u.factor > 1 and (not pack_name or u.name.lower() == pack_name.lower())]
        if len(matches) != 1:
            raise RowError("Qadoqdagi sonini yozing")
        pack_n = matches[0].factor
    if pack_n is not None and pack_n <= 1:
        raise RowError("Qadoqdagi soni 1 dan katta bo‘lsin")
    if pack_n and pack_n > 1:
        pack = next((u for u in units if u.factor == pack_n), None)
        if pack is None:
            if not pack_name:
                raise RowError("«Qadoq nomi» yozilmagan")
            pack = UnitIn(name=pack_name, factor=pack_n, price=0)
            units.append(pack)
        elif pack_name:
            pack.name = pack_name
        if pack_price is not None:
            pack.price = pack_price
    for item in _structured(g("qo‘shimcha birliklar"), list, "Qo‘shimcha birliklar"):
        unit = UnitIn.model_validate(item)
        if unit.factor == 1 or unit.factor == pack_n:
            raise RowError("Qo‘shimcha birlik koeffitsiyenti takrorlangan")
        current = next((u for u in units if u.factor == unit.factor), None)
        if current:
            current.name, current.price = unit.name, unit.price
        else:
            unit.id = None
            units.append(unit)
    default = _text(g("standart birlik")).lower()
    if default:
        for u in units:
            u.is_default = u.name.lower() == default
        if not any(u.is_default for u in units):
            raise RowError("Standart birlik ro‘yxatda yo‘q")
    return [UnitIn.model_validate(u.model_dump()) for u in units]  # chegaralar qayta tekshiriladi


async def _find_product(session, name: str, code: str, codes: list[str]) -> Product | None:
    # Kuchli identifikatorlar bir-biriga zid bo‘lsa, boshqa tovarni qayta yozmaymiz.
    ids = set(await session.scalars(select(Barcode.product_id).where(Barcode.code.in_(codes)))) if codes else set()
    if code:
        ids.update(await session.scalars(select(Product.id).where(func.lower(Product.code) == code.lower())))
    if len(ids) > 1:
        raise RowError("Kod va shtrix-kodlar boshqa-boshqa tovarlarga tegishli")
    if ids:
        product = await session.get(Product, ids.pop())
        if code and product.code and product.code.lower() != code.lower():
            raise RowError("Shtrix-kod boshqa ichki kodga tegishli")
        return product
    matches = list(await session.scalars(select(Product).where(func.lower(Product.name) == name.lower())))
    if code:
        matches = [p for p in matches if not p.code]
    if codes:
        matches = [p for p in matches if not p.barcodes]
    if len(matches) > 1:
        raise RowError("Bir nomda bir nechta tovar bor. Kod yoki shtrix-kodni ko‘rsating")
    return matches[0] if matches else None


@router.post("/products/import/preview")
@router.post("/products/import")
async def products_import(
    session: Session, request: Request, me: Me, file: UploadFile = File(...), preview: bool = False,
):
    """Excel'dan tovarlar. Mavjud tovarda faqat to'ldirilgan kataklar yangilanadi; qoldiq faqat omborga hali
    kirmagan tovarga boshlang'ich qoldiq bo'lib yoziladi (eksport qilingan fayl qayta yuklansa, ombor ikki barobar
    bo'lib ketmaydi)."""
    preview = preview or request.url.path.rstrip("/").endswith("/preview")
    data = await file.read(MAX_IMPORT_FILE + 1)
    if len(data) > MAX_IMPORT_FILE:
        raise HTTPException(413, "Fayl 10 MB dan katta")
    await session.commit()  # katta fayl o'qilayotganda baza qulfi ushlab turilmaydi
    try:
        rows, mapping, ignored = await asyncio.to_thread(read_import, data, file.filename or "")
    except xlsx.BadFile as e:
        raise HTTPException(422, str(e)) from e
    if not rows:
        raise HTTPException(422, "Faylda tovarlar roʻyxati topilmadi: tovar nomlari yozilgan ustun boʻlsin")
    me = await revalidate(session, me)
    cfg = await store.get(session, "tax")
    default_vat = int(cfg["vatRate"]) if cfg["regime"] in ("vat", "vat_simple") else 0
    cats = {c.name.lower(): c for c in await session.scalars(select(Category))}
    stocked = set(await session.scalars(select(Batch.product_id).distinct()))
    created = updated = skipped_stock = 0
    errors: list[str] = []
    opening: list[dict] = []
    pending_base: dict[int, str] = {}
    warnings = []
    seen_batches = set()
    for r in rows:
        i = r["#"]
        g = _cells(r)
        name = _text(g("nomi", "name"))
        if not name:
            errors.append(f"{i}-qator: nomi yo'q")
            continue
        try:
            code = _text(g("kod"))
            codes = [c.strip() for c in re.split(r"[,;|]", _text(g("shtrix-kod"))) if c.strip()]
            if len(codes) > 100:
                raise RowError("Bitta tovarda 100 tadan ko‘p shtrix-kod bor")
            product = await _find_product(session, name, code, codes)
            qty = _int(g("qoldiq"), "Qoldiq") or 0
            cost_cell = g("kirim narxi (asosiy birlik)")
            cost = _num(cost_cell, "Kirim narxi") or 0
            batch_no = _text(g("partiya"))
            if len(batch_no) > 60:
                raise RowError("Partiya raqami 60 belgidan uzun")
            if qty and (not product or product.id not in stocked) and cost != int(cost):
                raise RowError("Boshlang‘ich kirim narxini butun so‘mda kiriting")
            expiry = _date(g("yaroqlilik muddati", "muddati"))
            if qty < 0 or cost < 0:
                raise RowError("Qoldiq va kirim narxi manfiy bo'lmasin")
            if qty > 100_000_000 or cost > MAX_PRICE:
                raise RowError("Qoldiq yoki kirim narxi juda katta")

            if qty * cost > ops.MAX_MONEY:
                raise RowError("Qoldiq qiymati ruxsat etilgan summadan oshdi")
            async with session.begin_nested():
                is_new = product is None
                if product is None:
                    product = Product(name=name)
                    session.add(product)
                    await session.flush()
                await session.refresh(product, ["units", "barcodes", "category"])
                units = _import_units(None if is_new else product, g)
                unit_names = {u.id: u.name for u in units if u.id}
                by_code = {b.code: unit_names.get(b.unit_id) for b in product.barcodes}
                links = _structured(g("shtrix-kod birliklari"), dict, "Shtrix-kod birliklari")
                for barcode in codes:
                    by_code.setdefault(barcode, None)
                for barcode, unit in links.items():
                    if barcode not in by_code or unit not in {u.name for u in units}:
                        raise RowError("Shtrix-kod yoki unga biriktirilgan birlik topilmadi")
                    by_code[barcode] = unit
                barcodes = [BarcodeIn(code=b, unit=u) for b, u in by_code.items()]
                cat_name, category_id = _text(g("kategoriya")), product.category_id
                if cat_name:
                    cat = cats.get(cat_name.lower())
                    if cat is None:
                        cat = Category(name=CategoryIn(name=cat_name).name)
                        session.add(cat)
                        await session.flush()
                    category_id = cat.id

                def keep(value, old):
                    return old if value in (None, "") else value

                animals = g("hayvonlar")
                if not isinstance(animals, list):
                    animals = [a.strip() for a in re.split(r"[,;|]", _text(animals)) if a.strip()]
                ikpu = _text(g("ikpu"))
                if isinstance(g("ikpu"), (float, int)) and len(ikpu) > 15:
                    raise RowError("IKPU raqamini aniqlik yo‘qolmasligi uchun Excelda matn shaklida kiriting")
                if ikpu.isdigit() and 15 <= len(ikpu) < 17:  # Excel boshidagi nollarni tashlab yuborgan
                    ikpu = ikpu.zfill(17)
                vat = _int(g("qqs %"), "QQS %")
                payload = ProductIn(
                    name=name,
                    code=keep(code, product.code),
                    category_id=category_id,
                    manufacturer=keep(_text(g("ishlab chiqaruvchi")), product.manufacturer or ""),
                    active_substance=keep(
                        _text(g("ta'sir qiluvchi modda", "ta'sir etuvchi modda", "modda")),
                        product.active_substance or "",
                    ),
                    animals=animals or product.animals or [],
                    base_unit=next(u.name for u in units if u.factor == 1),
                    ikpu_code=keep(ikpu, product.ikpu_code or ""),
                    package_code=keep(_text(g("qadoq kodi")), product.package_code or ""),
                    vat_rate=vat if vat is not None else (default_vat if is_new else product.vat_rate),
                    marked=_flag(g("markirovka"), product.marked, "Markirovka"),
                    prescription=_flag(g("retsept"), product.prescription, "Retsept"),
                    storage=keep(_text(g("saqlash")), product.storage or ""),
                    min_stock=keep(_int(g("min qoldiq"), "Min qoldiq"), product.min_stock or 0),
                    note=keep(_text(g("izoh")), product.note or ""),
                    is_active=_flag(g("faol"), True if is_new else product.is_active, "Faol"),
                    registration_no=keep(_text(g("guvohnoma")), product.registration_no or ""),
                    country=keep(_text(g("mamlakat")), product.country or ""),
                    dosage_form=keep(_text(g("dori shakli")), product.dosage_form or ""),
                    storage_min=keep(_int(g("minimal harorat"), "Minimal harorat"), product.storage_min),
                    storage_max=keep(_int(g("maksimal harorat"), "Maksimal harorat"), product.storage_max),
                    withdrawal_meat=keep(_int(g("go‘sht kutish kunlari"), "Go‘sht"), product.withdrawal_meat),
                    withdrawal_milk=keep(_int(g("sut kutish kunlari"), "Sut"), product.withdrawal_milk),
                    non_returnable=_flag(g("qaytarilmaydi"), product.non_returnable, "Qaytarilmaydi"),
                    allow_duplicate=True,  # import nom bo'yicha mavjud tovarni topadi; topilmasa — yangi
                    units=units,
                    barcodes=barcodes,
                )
                if product.id in pending_base and pending_base[product.id] != payload.base_unit:
                    raise RowError("Avvalgi qatordan asosiy birlik farq qiladi")
                batch_key = (product.id, batch_no, expiry, qty, cost)
                if qty and batch_key in seen_batches:
                    raise RowError("Aynan shu qoldiq takrorlangan. Partiya raqami va miqdorini tekshiring")
                await _apply(session, product, payload, creating=is_new)
                await session.flush()
            if cat_name:
                cats[cat_name.lower()] = cat
            created, updated = created + is_new, updated + (not is_new)
        except HTTPException as e:
            errors.append(f"{i}-qator ({name[:60]}): {e.detail}")
            continue
        except RowError as e:
            errors.append(f"{i}-qator ({name[:60]}): {e}")
            continue
        except ValidationError as e:
            first = e.errors()[0]
            field = ".".join(str(x) for x in first["loc"])
            errors.append(f"{i}-qator ({name[:60]}): {field} — {first['msg']}")
            continue
        if is_new and not any(u.price for u in units):
            warnings.append(f"{i}-qator · {name}: sotish narxi 0. Kassada sotishdan oldin narxni tekshiring")
        if qty > 0 and product.id in stocked:
            skipped_stock += 1
            warnings.append(f"{i}-qator · {name}: ombor tarixi bor, qoldiq o‘zgarmadi. Yangi partiyani Kirimlar orqali kiriting")
        elif qty > 0:
            seen_batches.add(batch_key)
            pending_base[product.id] = payload.base_unit
            if cost_cell is None:
                warnings.append(f"{i}-qator · {name}: kirim narxi yo‘q, tannarx 0 bo‘ladi")
            opening.append(
                {
                    "product_id": product.id,
                    "unit_name": payload.base_unit,
                    "factor": 1,
                    "qty": qty,
                    "cost": int(cost),
                    "expiry": expiry,
                    "batch_no": batch_no,
                }
            )
        elif cost_cell is not None or expiry or batch_no:
            warnings.append(f"{i}-qator · {name}: qoldiqsiz partiya, muddat va kirim narxi saqlanmaydi")
    purchase_number = None
    if opening:
        p = await ops.create_opening_purchase(session, opening, me, note=f"Excel import: {file.filename}"[:300])
        purchase_number = p.number
    record(
        session,
        request,
        "product.import",
        (file.filename or "Excel")[:120],
        {"created": created, "updated": updated, "errors": len(errors), "doc": purchase_number},
    )
    if preview:
        await session.rollback()
    else:
        await session.commit()
    return {
        "preview": preview,
        "rows": len(rows),
        "stockRows": len(opening),
        "warnings": warnings,
        "created": created,
        "updated": updated,
        "errors": errors,
        "errorsTotal": len(errors),
        "openingPurchase": purchase_number,
        "stockSkipped": skipped_stock,
        "columns": mapping,
        "ignored": ignored,
    }


@router.get("/products-export.xlsx")
async def products_export(
    session: Session,
    q: str | None = Query(None, max_length=200),
    category_id: int | None = Query(None, alias="categoryId"),
    animal: str | None = Query(None, max_length=40),
    status: str = "active",
    filter: str | None = None,
):
    stmt = _filtered_products(q, category_id, animal, status, filter)
    rows = list(await session.scalars(stmt.order_by(Product.search_text, Product.id)))
    stock, costs = {}, {}
    for start in range(0, len(rows), 500):
        ids = [row.id for row in rows[start : start + 500]]
        stock.update(await quantities(session, ids))
        costs.update(await _last_costs(session, ids))
    out = []
    for p in rows:
        base = next((u for u in p.units if u.factor == 1), None)
        pack = next((u for u in sorted(p.units, key=lambda u: -u.factor) if u.factor > 1), None)
        s = stock.get(p.id, {"sellable": 0, "nearestExpiry": None})
        out.append(
            [
                p.name, p.code or "", "; ".join(b.code for b in p.barcodes), p.category.name if p.category else "",
                p.manufacturer, p.active_substance, ", ".join(p.animals or []), p.base_unit, base.price if base else 0,
                pack.name if pack else "", pack.factor if pack else "", pack.price if pack else "",
                p.ikpu_code, p.package_code, p.vat_rate, p.min_stock, s["sellable"], round(costs.get(p.id, 0), 2),
                s["nearestExpiry"], "",
                p.country, p.dosage_form, p.registration_no, p.storage, p.storage_min, p.storage_max,
                p.withdrawal_meat, p.withdrawal_milk, int(p.marked), int(p.prescription), int(p.non_returnable), p.note,
                int(p.is_active), next((u.name for u in p.units if u.is_default), p.base_unit),
                json.dumps([{"name": u.name, "factor": u.factor, "price": u.price}
                            for u in p.units if u.factor > 1 and u != pack], ensure_ascii=False) if len(p.units) > 2 else "",
                json.dumps({b.code: u.name for b in p.barcodes for u in p.units if b.unit_id == u.id},
                           ensure_ascii=False) if any(b.unit_id for b in p.barcodes) else "",
            ]
        )  # fmt: skip
    return await xlsx.download("tovarlar.xlsx", "Tovarlar", IMPORT_COLUMNS, out)
