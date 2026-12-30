"""Application configuration loaded from environment variables and .env."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"

_WEAK_SECRET_MARKERS = ("dev-only", "change-me", "changeme", "placeholder", "example")


class Settings(BaseSettings):
    """Runtime settings for FraudShield backend and scoring engine."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "FraudShield"
    environment: str = "development"
    simulated_data_mode: bool = True

    secret_key: str = Field(min_length=32)
    entity_hash_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=120, ge=5, le=1440)

    login_rate_limit_max_failures: int = Field(default=5, ge=1, le=50)
    login_rate_limit_window_seconds: int = Field(default=60, ge=5, le=3600)

    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'fraudshield.db').as_posix()}"
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    seed_demo_users: bool = False
    demo_admin_username: str = "admin"
    demo_admin_password: str | None = None
    demo_analyst_username: str = "analyst"
    demo_analyst_password: str | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("CORS_ORIGINS must be a comma-separated string or JSON list.")

    @field_validator("secret_key", "entity_hash_secret")
    @classmethod
    def reject_placeholder_secrets(cls, value: str) -> str:
        lowered = value.strip().lower()
        if any(marker in lowered for marker in _WEAK_SECRET_MARKERS):
            raise ValueError(
                "SECRET_KEY and ENTITY_HASH_SECRET must be unique cryptographic values, not placeholders."
            )
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
