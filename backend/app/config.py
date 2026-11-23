from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: .env dagi "OWNER_TELEGRAM_ID=" kabi bo'sh qatorlar standart qiymatni oladi (xato bermaydi)
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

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
    admin_chat_ids: list[int] = Field(default_factory=list)

    # Bo'sh bazaga namunaviy vet-dorilarni qo'shish (faqat sinov uchun)
    demo_data: bool = False

    backup_dir: str = "./backups"

    # Yig'ilgan panel (web/out) papkasi. Berilsa, server panelni ham o'zi beradi — Windows ilovasi shunday ishlaydi.
    web_dir: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
