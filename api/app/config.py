from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = Field(repr=False)
    migration_database_url: str = Field(repr=False)
    auth0_domain: str = ""
    auth0_audience: str = ""
    dev_keys_dir: Path = Path(".dev-keys")
    cors_origins: list[str] = ["http://localhost:5173"]
    anthropic_api_key: SecretStr | None = None
    ai_model: str = "claude-haiku-5-5"
    ai_max_calls_per_day: int = 200
    ai_timeout_seconds: float = 30.0
    rate_limit_per_minute: int = 100
    redis_url: str = Field("redis://redis:6379/0", repr=False)
    reminder_scan_minutes: int = Field(default=5, ge=1, le=60)

    @model_validator(mode="after")
    def require_prod_auth0(self) -> "Settings":
        if self.app_env == "prod" and any(
            not value or "change-me" in value.lower()
            for value in (self.auth0_domain, self.auth0_audience)
        ):
            raise ValueError("AUTH0_DOMAIN and AUTH0_AUDIENCE must be configured in prod")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
