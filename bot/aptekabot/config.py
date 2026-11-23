from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # env_ignore_empty: .env dagi "OWNER_TELEGRAM_ID=" kabi bo'sh qatorlar standart qiymatni oladi (xato bermaydi)
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

    bot_token: str = ""
    api_url: str = "http://127.0.0.1:8000"
    service_token: str = "dev-service-token"
    admin_ids: list[int] = Field(default_factory=list)
    timezone: str = "Asia/Tashkent"
    state_file: str = "state.json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
