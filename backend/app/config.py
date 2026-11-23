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


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    debug: bool = True
    # Bitta apteka uchun SQLite yetarli va ishonchli (server apteka kompyuterida ishlaydi).
    # Xohlasa: DATABASE_URL=postgresql+asyncpg://user:pass@localhost/aptekapos
    database_url: str = "sqlite+aiosqlite:///./aptekapos.db"
    secret_key: str = "dev-secret-change-me-in-production-0000"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3001", "http://127.0.0.1:3001"])
    timezone: str = "Asia/Tashkent"

    # Birinchi ega (bo'sh bazada avtomatik yaratiladi)
    admin_username: str = "admin"
    admin_password: str = "apteka-admin"
    owner_telegram_id: int | None = None

    # Telegram bot va ichki xizmat tokeni (bot -> API)
    bot_token: str = ""
    service_token: str = "dev-service-token"
    admin_chat_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)

    # Bo'sh bazaga namunaviy vet-dorilarni qo'shish (faqat sinov uchun)
    demo_data: bool = False

    backup_dir: str = "./backups"

    # Yig'ilgan panel (web/out) papkasi. Berilsa, server panelni ham o'zi beradi — Windows ilovasi shunday ishlaydi.
    web_dir: str = ""

    # Windows ilovasi o'rnatuvchisi (/download sahifasi): AptekaPOS-Setup-*.exe shu papkadan beriladi.
    # Papka bo'sh bo'lsa — DESKTOP_DOWNLOAD_URL (masalan GitHub Releases havolasi) ga yo'naltiriladi.
    downloads_dir: str = "./downloads"
    desktop_download_url: str = ""

    # .env dagi "OWNER_TELEGRAM_ID=" / "BACKUP_DIR=" kabi bo'sh qatorlar xato bermasin va standart qiymatni olsin.
    # Faqat shu maydonlarda: bo'sh SERVICE_TOKEN / BOT_TOKEN / SECRET_KEY o'z ma'nosini (o'chiq) saqlaydi.
    @field_validator("owner_telegram_id", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("backup_dir", "downloads_dir", mode="before")
    @classmethod
    def _empty_to_default(cls, v, info):
        return cls.model_fields[info.field_name].default if isinstance(v, str) and not v.strip() else v

    @field_validator("admin_chat_ids", mode="before")
    @classmethod
    def _parse_ids(cls, v):
        return _id_list(v)


@lru_cache
def get_settings() -> Settings:
    return Settings()
