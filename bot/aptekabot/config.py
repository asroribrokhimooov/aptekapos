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

    bot_token: str = ""
    api_url: str = "http://127.0.0.1:8000"
    # Standart qiymat yo'q: backend/.env dagi SERVICE_TOKEN bilan bir xil bo'lishi shart
    service_token: str = ""
    admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    timezone: str = "Asia/Tashkent"
    state_file: str = "state.json"

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_ids(cls, v):
        return _id_list(v)


@lru_cache
def get_settings() -> Settings:
    return Settings()
