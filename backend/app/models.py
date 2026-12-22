"""Ma'lumotlar modeli.

Qoidalar:
- Pul — butun so'm (int). Tannarx birligi (unit_cost) — float, natijalar so'mga yaxlitlanadi.
- Miqdor — mahsulotning ASOSIY birligida butun son (tabletka, ml, g, dona). Qadoq birliklari `ProductUnit.factor` orqali.
- Qoldiq partiyada (`Batch.qty_left`) saqlanadi; mahsulot qoldig'i — partiyalar yig'indisi.
- Har bir pul/tovar harakati buxgalteriya jurnaliga (`JournalEntry`) avtomatik provodka bo'lib tushadi.
"""

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy import Integer as _Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base, fold, now

# Summa va Telegram ID 2,1 milliarddan oshishi mumkin: Postgres'da 64 bitli, SQLite'da INTEGER (u doim 64 bit)
Integer = BigInteger().with_variant(_Integer(), "sqlite")

# ---------------------------------------------------------------- Xodimlar va tizim


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    pin_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), default="")
    role: Mapped[str] = mapped_column(String(20), default="cashier")  # owner|manager|accountant|storekeeper|cashier
    phone: Mapped[str] = mapped_column(String(30), default="")
    telegram_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    notify: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    # Login va parolni foydalanuvchining o'zi yaratganmi (Telegram orqali birinchi kirish / parolni tiklash).
    # Yo'q bo'lsa — Telegram orqali kirgandan keyin panel ochilishidan oldin login va parol yaratish so'raladi.
    credentials_set: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuthSession(Base):
    """Kirish sessiyasi (qurilma): profilda ro'yxati ko'rinadi va har birini alohida yopish mumkin.
    Token ichida ``sid`` bo'ladi; yopilgan (revoked) yoki eski ``ver`` dagi sessiya tokeni qabul qilinmaydi."""

    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    ip: Mapped[str] = mapped_column(String(64), default="")
    device: Mapped[str] = mapped_column(String(160), default="")
    kind: Mapped[str] = mapped_column(String(12), default="password")  # password|pin|telegram|reset|setup
    remember: Mapped[bool] = mapped_column(Boolean, default=False)
    ver: Mapped[int] = mapped_column(Integer, default=0)  # foydalanuvchining token_version'i (parol almashsa eskiradi)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON, nullable=True)


class Counter(Base):
    """Hujjat raqamlari ketma-ketligi (chek, kirim, ...)."""

    __tablename__ = "counters"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(60), default="tizim")
    action: Mapped[str] = mapped_column(String(60), index=True)
    target: Mapped[str | None] = mapped_column(String(120), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)


# ---------------------------------------------------------------- Katalog


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    position: Mapped[int] = mapped_column(Integer, default=0)


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    code: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)  # ichki qisqa kod / artikul
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)
    manufacturer: Mapped[str] = mapped_column(String(160), default="")
    active_substance: Mapped[str] = mapped_column(String(200), default="", index=True)
    animals: Mapped[list] = mapped_column(JSON, default=list)
    base_unit: Mapped[str] = mapped_column(String(20), default="dona")
    # Fiskal chek uchun
    ikpu_code: Mapped[str] = mapped_column(String(20), default="")
    package_code: Mapped[str] = mapped_column(String(20), default="")
    vat_rate: Mapped[int] = mapped_column(Integer, default=0)
    marked: Mapped[bool] = mapped_column(Boolean, default=False)  # "Asl belgisi" markirovkasi
    prescription: Mapped[bool] = mapped_column(Boolean, default=False)
    storage: Mapped[str] = mapped_column(String(120), default="")
    min_stock: Mapped[int] = mapped_column(Integer, default=0)  # asosiy birlikda
    note: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Veterinariya preparati: davlat ro'yxati, kelib chiqishi, shakli, saqlash harorati
    registration_no: Mapped[str] = mapped_column(String(60), default="")
    country: Mapped[str] = mapped_column(String(60), default="")
    dosage_form: Mapped[str] = mapped_column(String(60), default="")
    storage_min: Mapped[int | None] = mapped_column(Integer, nullable=True)  # °C
    storage_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Oziq-ovqat uchun boqiladigan hayvon: so'yishgacha / sutni iste'mol qilishgacha kutish (karantin), kun
    withdrawal_meat: Mapped[int | None] = mapped_column(Integer, nullable=True)
    withdrawal_milk: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Sifatli holda qaytarib olinmaydigan tovar (dori vositalari): qaytarishni faqat ega/menejer tasdiqlaydi
    non_returnable: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    # Qidiruv va saralash uchun: nom, kod, modda, ishlab chiqaruvchi — bir xil yozuvda (kichik harf, bir xil apostrof)
    search_text: Mapped[str] = mapped_column(Text, default="")

    category: Mapped[Category | None] = relationship(lazy="selectin")
    units: Mapped[list["ProductUnit"]] = relationship(
        back_populates="product", lazy="selectin", cascade="all, delete-orphan", order_by="ProductUnit.factor"
    )
    barcodes: Mapped[list["Barcode"]] = relationship(lazy="selectin", cascade="all, delete-orphan")


@event.listens_for(Product, "before_insert")
@event.listens_for(Product, "before_update")
def _fill_search_text(_mapper, _connection, p: Product) -> None:
    p.search_text = fold("\n".join(x for x in (p.name, p.code, p.active_substance, p.manufacturer) if x))


class ProductImage(Base):
    """Tovar rasmi (brauzerda kichraytirilgan WebP/JPEG, data URL): thumb — ro'yxat uchun, full — tafsilot uchun.
    Alohida jadvalda: tovarlar ro'yxati so'rovi og'irlashmasin."""

    __tablename__ = "product_images"

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    thumb: Mapped[str] = mapped_column(Text)
    full: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class ProductUnit(Base):
    """Sotuv birligi: asosiy birlik (factor=1) va qadoqlar (blister=10, quti=100)."""

    __tablename__ = "product_units"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(30))
    factor: Mapped[int] = mapped_column(Integer, default=1)
    price: Mapped[int] = mapped_column(Integer, default=0)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)

    product: Mapped[Product] = relationship(back_populates="units")


class Barcode(Base):
    __tablename__ = "barcodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    unit_id: Mapped[int | None] = mapped_column(ForeignKey("product_units.id", ondelete="SET NULL"), nullable=True)


# ---------------------------------------------------------------- Kontragentlar


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    phone: Mapped[str] = mapped_column(String(40), default="")
    inn: Mapped[str] = mapped_column(String(20), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    debt: Mapped[int] = mapped_column(Integer, default=0)  # biz unga qarzmiz (+)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    phone: Mapped[str] = mapped_column(String(40), default="", index=True)
    address: Mapped[str] = mapped_column(String(200), default="")  # manzil / ferma
    animals: Mapped[list] = mapped_column(JSON, default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    discount_pct: Mapped[int] = mapped_column(Integer, default=0)
    credit_limit: Mapped[int] = mapped_column(Integer, default=0)  # 0 — cheklanmagan
    debt: Mapped[int] = mapped_column(Integer, default=0)  # u bizga qarz (+)
    debt_since: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Employee(Base):
    """Ish haqi oluvchi xodim (tizimga kirishi shart emas)."""

    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(160))
    position: Mapped[str] = mapped_column(String(80), default="")
    salary: Mapped[int] = mapped_column(Integer, default=0)  # oylik (gross)
    pinfl: Mapped[str] = mapped_column(String(20), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    balance: Mapped[int] = mapped_column(Integer, default=0)  # hisoblangan, lekin to'lanmagan (+)
    advance: Mapped[int] = mapped_column(Integer, default=0)  # berilgan, hali ish haqidan ushlanmagan avans (4210)
    owed: Mapped[int] = mapped_column(Integer, default=0)  # xodimning bizga qarzi: berilgan qarz, kamomad (4710)
    hired_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Ish haqi xarajati qaysi hisobga: 9410 — savdo (sotish) xodimi, 9420 — ma'muriy xodim
    expense_account: Mapped[str] = mapped_column(String(8), default="9420")


# ---------------------------------------------------------------- Ombor


class Purchase(Base):
    """Kirim (prixod). kind: purchase — yetkazib beruvchidan, opening — boshlang'ich qoldiq."""

    __tablename__ = "purchases"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    kind: Mapped[str] = mapped_column(String(12), default="purchase")
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft|posted|cancelled
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True, index=True)
    doc_number: Mapped[str] = mapped_column(String(60), default="")
    doc_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    total: Mapped[int] = mapped_column(Integer, default=0)
    vat_total: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Elektron hisob-faktura (ESF: Didox / Faktura.uz / soliq.uz): kirim QQS faqat tasdiqlangan ESF bo'yicha olinadi
    esf_number: Mapped[str] = mapped_column(String(60), default="")
    esf_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    esf_status: Mapped[str] = mapped_column(String(12), default="none")  # none|pending|confirmed|rejected

    supplier: Mapped[Supplier | None] = relationship(lazy="selectin")
    lines: Mapped[list["PurchaseLine"]] = relationship(
        back_populates="purchase", lazy="selectin", cascade="all, delete-orphan", order_by="PurchaseLine.id"
    )


class PurchaseLine(Base):
    __tablename__ = "purchase_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    unit_name: Mapped[str] = mapped_column(String(30))
    factor: Mapped[int] = mapped_column(Integer, default=1)
    qty: Mapped[int] = mapped_column(Integer)  # birlikda
    cost: Mapped[int] = mapped_column(Integer)  # 1 birlik narxi (QQS bilan)
    vat_rate: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    batch_no: Mapped[str] = mapped_column(String(60), default="")
    expiry: Mapped[date | None] = mapped_column(Date, nullable=True)
    sale_price: Mapped[int | None] = mapped_column(Integer, nullable=True)  # shu birlik uchun yangi sotuv narxi

    purchase: Mapped[Purchase] = relationship(back_populates="lines")
    product: Mapped[Product] = relationship(lazy="selectin")


class Batch(Base):
    __tablename__ = "batches"
    __table_args__ = (
        # Qoldig'i bor partiyalar: har qidiruv, sotuv va ombor hisobotida ishlatiladi (tugaganlari ko'p bo'lsa ham tez)
        Index(
            "ix_batches_in_stock",
            "product_id",
            "expiry",
            "qty_left",
            "unit_cost",
            sqlite_where=text("qty_left > 0"),
            postgresql_where=text("qty_left > 0"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    purchase_line_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_lines.id"), nullable=True, index=True)
    supplier_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    batch_no: Mapped[str] = mapped_column(String(60), default="")
    expiry: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    qty_in: Mapped[int] = mapped_column(Integer)
    qty_left: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[float] = mapped_column(Float)  # 1 asosiy birlik tannarxi (QQSsiz)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    product: Mapped[Product] = relationship(lazy="selectin")


class StockMove(Base):
    """Har bir tovar harakati: +kirim / -chiqim (asosiy birlikda)."""

    __tablename__ = "stock_moves"
    __table_args__ = (Index("ix_stock_moves_batch_qty", "batch_id", "qty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), index=True)
    kind: Mapped[str] = mapped_column(
        String(20), index=True
    )  # purchase|opening|sale|return|writeoff|count|supplier_return|cancel
    qty: Mapped[int] = mapped_column(Integer)
    cost: Mapped[int] = mapped_column(Integer)  # harakat tannarxi (ishorasi qty bilan bir xil)
    ref_type: Mapped[str] = mapped_column(String(20), default="")
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Writeoff(Base):
    """Hisobdan chiqarish yoki yetkazib beruvchiga qaytarish."""

    __tablename__ = "writeoffs"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    reason: Mapped[str] = mapped_column(String(20))  # expired|damaged|lost|internal|other|supplier_return
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    total_cost: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    lines: Mapped[list["WriteoffLine"]] = relationship(lazy="selectin", cascade="all, delete-orphan")
    supplier: Mapped[Supplier | None] = relationship(lazy="selectin")


class WriteoffLine(Base):
    __tablename__ = "writeoff_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    writeoff_id: Mapped[int] = mapped_column(ForeignKey("writeoffs.id", ondelete="CASCADE"), index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    qty: Mapped[int] = mapped_column(Integer)  # asosiy birlikda
    cost: Mapped[int] = mapped_column(Integer)
    product: Mapped[Product] = relationship(lazy="selectin")
    batch: Mapped[Batch] = relationship(lazy="selectin")


class StockCount(Base):
    """Inventarizatsiya."""

    __tablename__ = "stock_counts"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open|closed|cancelled
    scope: Mapped[str] = mapped_column(String(120), default="Hammasi")
    note: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(Integer, default=0)
    shortage_cost: Mapped[int] = mapped_column(Integer, default=0)
    surplus_cost: Mapped[int] = mapped_column(Integer, default=0)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lines: Mapped[list["StockCountLine"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="StockCountLine.id"
    )


class StockCountLine(Base):
    __tablename__ = "stock_count_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    count_id: Mapped[int] = mapped_column(ForeignKey("stock_counts.id", ondelete="CASCADE"), index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    expected: Mapped[int] = mapped_column(Integer)
    counted: Mapped[int | None] = mapped_column(Integer, nullable=True)
    posted_diff_cost: Mapped[int | None] = mapped_column(Integer, nullable=True)
    product: Mapped[Product] = relationship(lazy="selectin")
    batch: Mapped[Batch] = relationship(lazy="selectin")


# ---------------------------------------------------------------- Kassa va savdo


class Shift(Base):
    __tablename__ = "shifts"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(Integer, unique=True)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open|closed
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    closed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    opening_cash: Mapped[int] = mapped_column(Integer, default=0)
    expected_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    counted_cash: Mapped[int | None] = mapped_column(Integer, nullable=True)
    difference: Mapped[int | None] = mapped_column(Integer, nullable=True)
    difference_posted: Mapped[bool] = mapped_column(Boolean, default=False)  # farq buxgalteriyaga o'tkazilgan
    note: Mapped[str] = mapped_column(Text, default="")

    user: Mapped[User] = relationship(lazy="selectin", foreign_keys=[user_id])


class Sale(Base):
    __tablename__ = "sales"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="completed")  # completed|returned|partial_return|void
    shift_id: Mapped[int | None] = mapped_column(ForeignKey("shifts.id"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    subtotal: Mapped[int] = mapped_column(Integer, default=0)  # chegirmagacha
    discount: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    vat_total: Mapped[int] = mapped_column(Integer, default=0)
    cost_total: Mapped[int] = mapped_column(Integer, default=0)
    paid_cash: Mapped[int] = mapped_column(Integer, default=0)  # qaytim ayirilgan holda
    paid_card: Mapped[int] = mapped_column(Integer, default=0)
    paid_transfer: Mapped[int] = mapped_column(Integer, default=0)  # Click / Payme / o'tkazma
    paid_credit: Mapped[int] = mapped_column(Integer, default=0)  # nasiya
    # Hisoblangan bank komissiyasi. Eski cheklarga bugungi foiz qo‘llanmaydi.
    acquiring: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    received_cash: Mapped[int] = mapped_column(Integer, default=0)
    change: Mapped[int] = mapped_column(Integer, default=0)
    returned_total: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Retseptli preparat sotilganda: veterinar, retsept raqami va sanasi, hayvon egasi, hayvon (retseptlar jurnali)
    prescription: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Kassa oynasining bir martalik kaliti: javob yo'qolib qayta yuborilsa, ikkinchi chek yaratilmaydi
    request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    client_ref: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True, index=True)
    # Fiskal
    fiscal_status: Mapped[str] = mapped_column(String(12), default="none", index=True)  # none|pending|done|error
    fiscal_number: Mapped[str] = mapped_column(String(80), default="")
    fiscal_sign: Mapped[str] = mapped_column(String(120), default="")
    fiscal_qr: Mapped[str] = mapped_column(String(400), default="")
    fiscal_error: Mapped[str] = mapped_column(String(400), default="")

    user: Mapped[User | None] = relationship(lazy="selectin")
    customer: Mapped[Customer | None] = relationship(lazy="selectin")
    lines: Mapped[list["SaleLine"]] = relationship(
        back_populates="sale", lazy="selectin", cascade="all, delete-orphan", order_by="SaleLine.id"
    )


class SaleLine(Base):
    __tablename__ = "sale_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    unit_name: Mapped[str] = mapped_column(String(30))
    factor: Mapped[int] = mapped_column(Integer, default=1)
    qty: Mapped[int] = mapped_column(Integer)
    price: Mapped[int] = mapped_column(Integer)
    discount: Mapped[int] = mapped_column(Integer, default=0)  # qator + chekdan tushgan ulush
    total: Mapped[int] = mapped_column(Integer)
    vat_rate: Mapped[int] = mapped_column(Integer, default=0)
    vat: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[int] = mapped_column(Integer, default=0)
    ikpu_code: Mapped[str] = mapped_column(String(20), default="")
    package_code: Mapped[str] = mapped_column(String(20), default="")
    marking_codes: Mapped[list] = mapped_column(JSON, default=list)
    # Sotuv paytidagi karantin muddati (chekda chiqadi): «go'sht 28 kun, sut 4 kun»
    withdrawal: Mapped[str] = mapped_column(String(80), default="")
    returned_qty: Mapped[int] = mapped_column(Integer, default=0)

    sale: Mapped[Sale] = relationship(back_populates="lines")
    batches: Mapped[list["SaleLineBatch"]] = relationship(lazy="selectin", cascade="all, delete-orphan")


class SaleLineBatch(Base):
    __tablename__ = "sale_line_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("sale_lines.id", ondelete="CASCADE"), index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    qty: Mapped[int] = mapped_column(Integer)  # asosiy birlikda
    returned: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost: Mapped[float] = mapped_column(Float)


class MarkingCode(Base):
    __tablename__ = "marking_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(200), unique=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    line_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="sold")  # sold|returned
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class SaleReturn(Base):
    __tablename__ = "sale_returns"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"), index=True)
    shift_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    total: Mapped[int] = mapped_column(Integer, default=0)
    vat_total: Mapped[int] = mapped_column(Integer, default=0)
    cost_total: Mapped[int] = mapped_column(Integer, default=0)
    method: Mapped[str] = mapped_column(String(12), default="cash")  # cash|card|transfer|credit|mixed
    # Pul qaysi yo'llar bilan qaytgan (yig'indisi = total)
    paid_cash: Mapped[int] = mapped_column(Integer, default=0)
    paid_card: Mapped[int] = mapped_column(Integer, default=0)
    paid_transfer: Mapped[int] = mapped_column(Integer, default=0)
    paid_credit: Mapped[int] = mapped_column(Integer, default=0)  # mijoz qarzidan ayirildi
    is_void: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(String(300), default="")
    # Fiskal: asl chek fiskal bo'lsa, qaytarish ham ERA'da "Xaridni qaytarish" bilan urilishi kerak
    fiscal_status: Mapped[str] = mapped_column(String(12), default="none", index=True)  # none|pending|done|error
    fiscal_number: Mapped[str] = mapped_column(String(80), default="")
    fiscal_sign: Mapped[str] = mapped_column(String(120), default="")
    fiscal_qr: Mapped[str] = mapped_column(String(400), default="")
    fiscal_error: Mapped[str] = mapped_column(String(400), default="")
    lines: Mapped[list["SaleReturnLine"]] = relationship(lazy="selectin", cascade="all, delete-orphan")
    sale: Mapped[Sale] = relationship(lazy="selectin")


class SaleReturnLine(Base):
    marking_codes: Mapped[list | None] = mapped_column(JSON, nullable=True)
    __tablename__ = "sale_return_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    return_id: Mapped[int] = mapped_column(ForeignKey("sale_returns.id", ondelete="CASCADE"), index=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("sale_lines.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    unit_name: Mapped[str] = mapped_column(String(30))
    qty: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    vat: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[int] = mapped_column(Integer, default=0)


class HeldCart(Base):
    """Kechiktirilgan chek: mijoz qaytib kelguncha saqlanadi."""

    __tablename__ = "held_carts"

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(80), default="")
    payload: Mapped[dict] = mapped_column(JSON)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


# ---------------------------------------------------------------- Pul harakati


class ExpenseCategory(Base):
    __tablename__ = "expense_categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    account: Mapped[str] = mapped_column(String(8), default="9430")  # 9410 sotish | 9420 ma'muriy | 9430 boshqa
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CashMovement(Base):
    """Kassa (naqd) va bank (karta/o'tkazma) bo'yicha har bir kirim/chiqim. amount: + kirim, - chiqim."""

    __tablename__ = "cash_movements"
    __table_args__ = (
        Index("ix_cash_movements_balance", "account", "amount"),  # kassa/bank qoldig'i — har pul chiqimida tekshiriladi
        Index("ix_cash_movements_kind_date", "kind", "created_at"),
        Index("ix_cash_movements_ref", "ref_type", "ref_id"),
        Index("ix_cash_movements_group", "group_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    account: Mapped[str] = mapped_column(String(8), index=True)  # cash|bank|transit
    acquiring_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    method: Mapped[str] = mapped_column(String(12))  # cash|card|transfer|bank
    amount: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(24), index=True)
    shift_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("expense_categories.id"), nullable=True)
    customer_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    supplier_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    employee_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    tax_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ref_type: Mapped[str] = mapped_column(String(20), default="")
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(300), default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    group_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # bir operatsiyaning ikki tomoni
    evidence: Mapped[str] = mapped_column(String(120), default="")
    request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expense_vat: Mapped[int | None] = mapped_column(Integer, nullable=True)

    category: Mapped[ExpenseCategory | None] = relationship(lazy="selectin")


# ---------------------------------------------------------------- Ish haqi


class PayrollRun(Base):
    __tablename__ = "payroll_runs"
    __table_args__ = (UniqueConstraint("period"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    period: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft|posted
    gross_total: Mapped[int] = mapped_column(Integer, default=0)
    pit_total: Mapped[int] = mapped_column(Integer, default=0)
    social_total: Mapped[int] = mapped_column(Integer, default=0)
    net_total: Mapped[int] = mapped_column(Integer, default=0)
    inps_total: Mapped[int] = mapped_column(Integer, default=0)  # JShDS ichidan INPS ga
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lines: Mapped[list["PayrollLine"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="PayrollLine.id"
    )


class PayrollLine(Base):
    __tablename__ = "payroll_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("payroll_runs.id", ondelete="CASCADE"), index=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    # Tabel: oklad oyning ish kunlari normasiga nisbatan ishlangan kunlarga mutanosib hisoblanadi
    salary: Mapped[int] = mapped_column(Integer, default=0)  # shu oydagi oklad (to'liq oy uchun)
    days_norm: Mapped[int] = mapped_column(Integer, default=0)
    days_worked: Mapped[int] = mapped_column(Integer, default=0)
    vacation: Mapped[int] = mapped_column(Integer, default=0)  # ta'til puli (JShDS va ijtimoiy soliq solinadi)
    sick: Mapped[int] = mapped_column(Integer, default=0)  # kasallik varaqasi nafaqasi (JShDS bor, ijtimoiy soliq yo'q)
    inps: Mapped[int] = mapped_column(Integer, default=0)  # JShDS ichidan shaxsiy jamg'arib boriladigan pensiyaga
    base: Mapped[int] = mapped_column(Integer, default=0)
    bonus: Mapped[int] = mapped_column(Integer, default=0)
    deduction: Mapped[int] = mapped_column(Integer, default=0)
    gross: Mapped[int] = mapped_column(Integer, default=0)
    pit: Mapped[int] = mapped_column(Integer, default=0)  # JShDS
    social: Mapped[int] = mapped_column(Integer, default=0)  # ijtimoiy soliq (ish beruvchi)
    net: Mapped[int] = mapped_column(Integer, default=0)
    employee: Mapped[Employee] = relationship(lazy="selectin")


# ---------------------------------------------------------------- Buxgalteriya


class JournalEntry(Base):
    __tablename__ = "journal_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    ref_type: Mapped[str] = mapped_column(String(20), index=True)
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    description: Mapped[str] = mapped_column(String(300), default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lines: Mapped[list["JournalLine"]] = relationship(lazy="selectin", cascade="all, delete-orphan")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (Index("ix_journal_lines_sums", "account", "entry_id", "debit", "credit"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id", ondelete="CASCADE"), index=True)
    account: Mapped[str] = mapped_column(String(8), index=True)
    debit: Mapped[int] = mapped_column(Integer, default=0)
    credit: Mapped[int] = mapped_column(Integer, default=0)


class TaxAccrual(Base):
    """Davr bo'yicha hisoblangan soliq (aylanma, QQS, foyda, boshqa)."""

    __tablename__ = "tax_accruals"
    __table_args__ = (UniqueConstraint("tax_type", "period"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tax_type: Mapped[str] = mapped_column(String(16))  # turnover|vat|profit|property|land|other
    period: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    base: Mapped[int] = mapped_column(Integer, default=0)
    rate: Mapped[float] = mapped_column(Float, default=0)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    entry_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


# ---------------------------------------------------------------- Korxona hujjatlari (ustav, shartnomalar, litsenziyalar)


class Document(Base):
    """Tekshiruvda ko'rsatiladigan hujjat. Fayl alohida jadvalda — ro'yxat tez ochiladi, zaxira nusxaga ham kiradi."""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    title: Mapped[str] = mapped_column(String(200))
    number: Mapped[str] = mapped_column(String(80), default="")
    doc_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    party: Mapped[str] = mapped_column(String(200), default="")  # kontragent / ta'sischi / bergan idora
    note: Mapped[str] = mapped_column(Text, default="")
    file_name: Mapped[str] = mapped_column(String(200), default="")
    mime: Mapped[str] = mapped_column(String(100), default="")
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class DocumentFile(Base):
    __tablename__ = "document_files"

    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


# ---------------------------------------------------------------- Buxgalteriya: kamomad, asosiy vositalar, oy yopish


class Shortage(Base):
    """Kamomad / buzilish (5910): aybdor aniqlanguncha shu yerda turadi, keyin xodimga (4710), boshqa shaxsga (4860)
    yoki xarajatga (9430) o'tkaziladi."""

    __tablename__ = "shortages"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    source: Mapped[str] = mapped_column(String(16))  # count|shift|writeoff|manual
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(String(300), default="")
    amount: Mapped[int] = mapped_column(Integer, default=0)
    resolved: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)  # open|closed
    resolutions: Mapped[list] = mapped_column(JSON, default=list)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class FixedAsset(Base):
    """Asosiy vosita (01xx): kompyuter, muzlatkich, kassa apparati, mebel. Eskirish (0200) har oy avtomatik."""

    __tablename__ = "fixed_assets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    inventory_no: Mapped[str] = mapped_column(String(40), default="")
    account: Mapped[str] = mapped_column(String(8), default="0190")
    expense_account: Mapped[str] = mapped_column(String(8), default="9420")
    cost: Mapped[int] = mapped_column(Integer, default=0)
    salvage: Mapped[int] = mapped_column(Integer, default=0)
    life_months: Mapped[int] = mapped_column(Integer, default=60)
    acquired_at: Mapped[date] = mapped_column(Date)
    accumulated: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="active", index=True)  # active|disposed
    disposed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AssetDepreciation(Base):
    __tablename__ = "asset_depreciation"
    __table_args__ = (UniqueConstraint("asset_id", "period"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("fixed_assets.id", ondelete="CASCADE"), index=True)
    period: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    amount: Mapped[int] = mapped_column(Integer, default=0)
    entry_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PeriodClose(Base):
    """Oy yopilishi: eskirish, shubhali qarzlar rezervi va boshqa oy oxiri provodkalari bajarilgani."""

    __tablename__ = "period_closes"

    period: Mapped[str] = mapped_column(String(7), primary_key=True)
    closed_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    auto: Mapped[bool] = mapped_column(Boolean, default=False)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class BalanceSnapshot(Base):
    """Yopilgan oy oxiriga hisoblar bo'yicha jamlangan aylanmalar ({hisob: [debet, kredit]}): balans va aylanma
    vedomosti ish boshidan hamma provodkani qayta yig'maydi — oxirgi snapshot + undan keyingi yozuvlar.
    Snapshotdan oldingi sanaga yozuv qo'shilsa/o'chirilsa yoki oy qayta ochilsa — u o'chiriladi (ledger)."""

    __tablename__ = "balance_snapshots"

    period: Mapped[str] = mapped_column(String(7), primary_key=True)
    cutoff: Mapped[datetime] = mapped_column(DateTime, index=True)  # keyingi oyning 1-kuni 00:00 (shu vaqtgacha)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class MissedDemand(Base):
    __tablename__ = "missed_demand"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200))
    qty: Mapped[int] = mapped_column(Integer)
    price: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class CashPlan(Base):
    """Reja haqiqiy pul harakati yoki provodka yaratmaydi."""

    __tablename__ = "cash_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(String(120))
    amount: Mapped[int] = mapped_column(Integer)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)


class VendorOffer(Base):
    __tablename__ = "vendor_offers"
    __table_args__ = (UniqueConstraint("supplier_id", "unit_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"))
    unit_id: Mapped[int] = mapped_column(ForeignKey("product_units.id", ondelete="CASCADE"))
    cost: Mapped[int] = mapped_column(Integer)
    lead: Mapped[int] = mapped_column(Integer)
    term: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class SupplyOrder(Base):
    """Narx va qadoqni buyurtma berilgan holatida saqlaymiz."""

    __tablename__ = "supply_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    ref: Mapped[str] = mapped_column(String(64), unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    lines: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    due: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="ordered")
    purchase_id: Mapped[int | None] = mapped_column(ForeignKey("purchases.id", ondelete="SET NULL"))


class OAuthState(Base):
    """Telegram orqali kirishning bir martalik holati (state + PKCE). Bazada — server qayta ishga tushsa ham
    (Railway deploy, ilova qayta ochilishi) boshlangan kirish yo'qolmaydi."""

    __tablename__ = "oauth_states"

    state: Mapped[str] = mapped_column(String(64), primary_key=True)
    verifier: Mapped[str] = mapped_column(String(128))
    redirect_uri: Mapped[str] = mapped_column(String(300))
    mode: Mapped[str] = mapped_column(String(10))
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class PasswordReset(Base):
    """Parolni Telegram bot orqali tiklash: sayt havola beradi → botda Start → bot 4 xonali kod yuboradi."""

    __tablename__ = "password_resets"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    telegram_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # botda Start bosgan akkaunt
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # shu Telegram bog'langan xodim
    code_hash: Mapped[str] = mapped_column(String(64), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
