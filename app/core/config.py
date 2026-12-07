"""Application configuration.

Every secret is read from the environment (or a local, git-ignored ``.env``).
Nothing sensitive has a usable default in production: the app refuses to boot
if ``JWT_SECRET`` or ``TELEGRAM_BOT_TOKEN`` are missing when ``ENVIRONMENT``
is not ``development``/``test``.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application -----------------------------------------------------
    app_name: str = "VaultBridge"
    environment: Environment = "development"
    debug: bool = False
    log_level: str = "INFO"

    # --- Datastores ------------------------------------------------------
    database_url: str = "postgresql+asyncpg://vaultbridge:vaultbridge@localhost:5432/vaultbridge"
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None

    # --- Auth ------------------------------------------------------------
    jwt_secret: str = "dev-insecure-change-me"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 30

    # Login-password hashing (server-side Argon2id). Deliberately distinct
    # parameters from the client-side KDF: the server never derives file keys.
    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536  # KiB
    argon2_parallelism: int = 2

    # Default client KDF parameters advertised to clients at registration.
    # The server stores only what the client tells it; these are defaults.
    kdf_alg: str = "argon2id13"
    kdf_opslimit: int = 3
    kdf_memlimit_kib: int = 65536

    # --- Provider: Telegram ---------------------------------------------
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_api_base: str = "https://api.telegram.org"
    telegram_chunk_size: int = 19 * 1024 * 1024  # < getFile 20 MB limit
    telegram_timeout_seconds: float = 120.0
    telegram_max_retries: int = 5

    # --- Storage staging -------------------------------------------------
    # Chunks are staged on local disk so a dropped connection can resume
    # before the worker pushes them to the provider.
    staging_dir: str = "/var/lib/vaultbridge/staging"

    # --- Storage provider selection --------------------------------------
    # Which provider new chunks are written to. ``local`` keeps ciphertext on
    # local disk and is intended for development only.
    default_provider: str = "telegram"
    local_storage_dir: str = "./.local_storage"

    # --- Local development shortcuts -------------------------------------
    # Create tables on startup instead of running Alembic (dev convenience).
    auto_create_tables: bool = False
    # Push staged chunks to the provider inline instead of dispatching to
    # Celery, so uploads complete without a broker running.
    inline_assembly: bool = False

    # --- Limits ----------------------------------------------------------
    max_chunk_bytes: int = 20 * 1024 * 1024
    max_request_body_bytes: int = 21 * 1024 * 1024
    manifest_max_bytes: int = 4 * 1024 * 1024
    upload_session_ttl_hours: int = 24
    trash_retention_days: int = 30

    # --- Rate limiting ---------------------------------------------------
    rate_limit_enabled: bool = True
    auth_rate_limit: int = 10  # requests
    auth_rate_window_seconds: int = 60

    # --- CORS ------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors(cls, value: object) -> object:
        if value is None or value == "":
            return []
        if isinstance(value, str):
            raw = value.strip()
            if raw.startswith("["):
                return json.loads(raw)
            return [item.strip() for item in raw.split(",") if item.strip()]
        return value

    @model_validator(mode="after")
    def _production_checks(self) -> Settings:
        if self.environment == "production":
            if self.jwt_secret in {"", "dev-insecure-change-me"} or len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET must be set to >=32 chars in production")
            if not self.telegram_bot_token:
                raise ValueError("TELEGRAM_BOT_TOKEN must be set in production")
            if not self.telegram_chat_id:
                raise ValueError("TELEGRAM_CHAT_ID must be set in production")
            if not self.cors_origins:
                raise ValueError("CORS_ORIGINS must be set explicitly in production")
        return self

    @property
    def sqlalchemy_url(self) -> str:
        """Normalise to the async driver Alembic and the app use."""
        url = self.database_url
        if url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        return url

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
