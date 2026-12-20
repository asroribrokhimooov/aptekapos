import secrets
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _id_list(v):
    """Telegram ID ro'yxati .env dan: bo'sh -> [], "[1, 2]" yoki "1,2" -> [1, 2]."""
    if isinstance(v, str):
        v = v.strip().strip("[]")
        return [int(x) for x in v.replace(";", ",").split(",") if x.strip()]
    return v


# Hujjatlardagi namunaviy (hammaga ma'lum) qiymatlar — ish rejimida qabul qilinmaydi
# Panel ham shu ro'yxatni tekshiradi (web/src/components/password-rules.tsx) — ikkalasi bir xil bo'lsin
WEAK_PASSWORDS = {
    "apteka-admin",
    "admin",
    "password",
    "12345678",
    "123456789",
    "1234567890",
    "qwerty123",
    "parol123",
    "11111111",
    "00000000",
    "admin123",
    "apteka123",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Xavfsiz standart: ish rejimi. Sinov uchun .env da DEBUG=true (shunda zaif kalitlar bilan ham ishga tushadi).
    debug: bool = False
    # /docs, /redoc va /openapi.json (API tuzilmasi) — faqat ishlab chiquvchi uchun, ataylab yoqilganda
    api_docs: bool = False
    # Ta’sischi yolg‘iz ishlaydigan aptekada maosh vedomosti va unga bog‘liq hisobotlar yuritilmaydi.
    payroll_enabled: bool = False
    # Bitta apteka uchun SQLite yetarli va ishonchli (server apteka kompyuterida ishlaydi).
    # Xohlasa: DATABASE_URL=postgresql+asyncpg://user:pass@localhost/aptekapos
    database_url: str = "sqlite+aiosqlite:///./aptekapos.db"
    # Berilmasa — har ishga tushganda tasodifiy (hammaga ma'lum standart kalit yo'q; sessiyalar qayta kirishni so'raydi)
    secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    # Panel manzillari. Oddiy "https://a.uz", "https://a.uz,https://b.uz" yoki ["https://a.uz"] — hammasi qabul qilinadi.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3001", "http://127.0.0.1:3001"]
    )
    # Qaysi manzil (Host) bilan murojaat qilish mumkin. Boshqasi rad etiladi — brauzer orqali "DNS rebinding"
    # hujumi lokal serverga yeta olmaydi. Boshqa kompyuterdan ishlatilsa, server nomi/IP sini qo'shing.
    allowed_hosts: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["localhost", "127.0.0.1"])
    # Mijoz IP manzili qaysi sarlavhadan olinadi (masalan Railway'da "x-real-ip"). Faqat server ishonchli proksi
    # ortida bo'lsa va proksi bu sarlavhani o'zi yozsa bering; bo'sh — ulanishning o'z manzili.
    client_ip_header: str = ""
    timezone: str = "Asia/Tashkent"

    # Birinchi ega (bo'sh bazada avtomatik yaratiladi). Parol berilmasa — tasodifiy yaratilib, logga bir marta yoziladi.
    admin_username: str = "admin"
    admin_password: str = ""
    # Parolning o'rniga tayyor xesh (pbkdf2$...): Windows ilovasi standart parolni ochiq matnda olib yurmaydi
    admin_password_hash: str = ""
    # Ega paroli unutilsa: istalgan yangi qiymat (masalan 1, keyingi safar 2) berilsa, server ishga tushganda ega hisobi
    # ADMIN_USERNAME / ADMIN_PASSWORD ga moslanadi. Har bir qiymat bir marta ishlaydi; baza o'chmaydi.
    admin_reset: str = ""
    owner_telegram_id: int | None = None

    # Telegram bot va ichki xizmat tokeni (bot -> API). Bo'sh bo'lsa — /service bo'limi butunlay yopiq.
    bot_token: str = ""
    service_token: str = ""
    admin_chat_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)

    # «Telegram orqali kirish» (OpenID Connect, oauth.telegram.org). @BotFather → Bot → Login Widget:
    # Client ID (bot ID), Client Secret va "Allowed URLs" ga panel manzili hamda qaytish manzili qo'shiladi.
    telegram_client_id: str = ""
    telegram_client_secret: str = ""
    # Telegram kirishdan keyin qaytaradigan manzil (BotFather'da ro'yxatga olingan). Windows ilovasi ham shu manzilni
    # ishlatadi: ilova oynasi unga yetganda kodni o'zi ushlab oladi (sahifaning o'zi ochilmaydi).
    telegram_redirect_uri: str = "https://aptekapos.dominusuz.workers.dev/login/telegram/"
    # Parolni tiklash boti (alohida bot, @BotFather): foydalanuvchi saytdagi havola orqali Start bosadi va 4 xonali
    # kod oladi. Bot faqat kimdir parolni tiklayotgan paytda (sahifa ochiq) so'rov yuboradi — doimiy ishlamaydi.
    reset_bot_token: str = ""
    reset_bot_username: str = ""

    backup_dir: str = "./backups"
    # Hujjat fayllari (ustav, shartnomalar...). Bo'sh bo'lsa — bazaning yonidagi documents/ papkasi.
    documents_dir: str = ""
    # Kunlik avtomatik zaxirani (ZIP, ≤49 MB) ega Telegram chatiga ham yuborish: server diski/volume yo'qolsa ham
    # nusxa qoladi. BOT_TOKEN va OWNER_TELEGRAM_ID kerak. Telegram — egasining shaxsiy chati (boshqa hech kimga emas).
    backup_telegram: bool = False

    # Yig'ilgan panel (web/out) papkasi. Berilsa, server panelni ham o'zi beradi — Windows ilovasi shunday ishlaydi.
    web_dir: str = ""

    # Windows ilovasi o'rnatuvchisi (/download sahifasi): UboxPOS-Setup-*.exe shu papkadan beriladi.
    # Papka bo'sh bo'lsa — DESKTOP_DOWNLOAD_URL (masalan GitHub Releases havolasi) ga yo'naltiriladi.
    downloads_dir: str = "./downloads"
    desktop_download_url: str = ""

    # .env dagi "OWNER_TELEGRAM_ID=" / "BACKUP_DIR=" kabi bo'sh qatorlar xato bermasin va standart qiymatni olsin.
    # Faqat shu maydonlarda: bo'sh SERVICE_TOKEN / BOT_TOKEN o'z ma'nosini (o'chiq) saqlaydi.
    @field_validator("owner_telegram_id", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("backup_telegram", mode="before")
    @classmethod
    def _empty_false(cls, v):
        return False if isinstance(v, str) and not v.strip() else v

    @field_validator("backup_dir", "downloads_dir", mode="before")
    @classmethod
    def _empty_to_default(cls, v, info):
        return cls.model_fields[info.field_name].default if isinstance(v, str) and not v.strip() else v

    # Bo'sh SECRET_KEY / "ALLOWED_HOSTS=" qatori — standart (xavfsiz) qiymat
    @field_validator("secret_key", mode="before")
    @classmethod
    def _empty_secret(cls, v):
        return secrets.token_urlsafe(48) if isinstance(v, str) and not v.strip() else v

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def _parse_hosts(cls, v):
        if isinstance(v, str):
            v = [x.strip().strip("\"'").lower() for x in v.strip().strip("[]").split(",") if x.strip()]
            return v or ["localhost", "127.0.0.1"]
        return v

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_origins(cls, v):
        if isinstance(v, str):
            # Serverni noto'g'ri qavs/qo'shtirnoq yiqitmasin; brauzer Origin'ni oxirgi "/" siz, kichik harfda yuboradi
            v = [x.strip().strip("\"'").strip().rstrip("/").lower() for x in v.strip().strip("\"'[]").split(",")]
            return [x for x in v if x]
        return v

    @field_validator(
        "admin_username",
        "admin_password",
        "admin_password_hash",
        "admin_reset",
        "telegram_client_id",
        "telegram_client_secret",
        "telegram_redirect_uri",
        "reset_bot_token",
        "reset_bot_username",
        mode="before",
    )
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("admin_chat_ids", mode="before")
    @classmethod
    def _parse_ids(cls, v):
        return _id_list(v)

    def problems(self) -> tuple[list[str], list[str]]:
        """(xavfli, zaif) sozlamalar. Xavflisi bo'lsa server ish rejimida (DEBUG=false) ishga tushmaydi."""
        fatal, weak = [], []
        if "dev-" in self.secret_key or len(self.secret_key) < 16:
            fatal.append("SECRET_KEY — namunadagidan boshqa, kamida 32 belgili tasodifiy qator bo'lsin")
        elif len(self.secret_key) < 32:
            weak.append("SECRET_KEY qisqa — kamida 32 belgili tasodifiy qator tavsiya etiladi")
        if "dev-" in self.service_token:
            fatal.append("SERVICE_TOKEN — namunadagidan boshqa tasodifiy qator bo'lsin (yoki bo'sh qoldiring)")
        elif self.service_token and len(self.service_token) < 16:
            weak.append("SERVICE_TOKEN qisqa — kamida 16 belgili tasodifiy qator tavsiya etiladi")
        if self.admin_password in WEAK_PASSWORDS:
            fatal.append("ADMIN_PASSWORD — namunadagidan boshqa parol bo'lsin (yoki bo'sh qoldiring)")
        return fatal, weak


@lru_cache
def get_settings() -> Settings:
    return Settings()
