"""Typed application settings with fail-closed security defaults."""

from __future__ import annotations

import logging
import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parents[2] / "data" / "platform_catalog.json"


class Settings(BaseSettings):
    """Runtime configuration loaded strictly from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Google Gemini / ADK ---
    google_api_key: str | None = Field(default=None, alias="GOOGLE_API_KEY")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    google_genai_use_vertexai: bool = Field(default=False, alias="GOOGLE_GENAI_USE_VERTEXAI")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")

    # --- Application & Observability ---
    app_name: str = Field(default="cloud_ops_multiagent_platform", alias="APP_NAME")
    app_env: Literal["development", "staging", "production", "test"] = Field(
        default="development", alias="APP_ENV"
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", alias="LOG_LEVEL"
    )
    log_format: Literal["json", "console"] = Field(default="json", alias="LOG_FORMAT")

    # --- Session Persistence & Scalability ---
    session_backend: Literal["memory", "database"] = Field(
        default="memory", alias="SESSION_BACKEND"
    )
    session_db_url: str | None = Field(default=None, alias="SESSION_DB_URL")
    catalog_path: Path = Field(default=DEFAULT_CATALOG_PATH, alias="CATALOG_PATH")

    # --- Concurrency, Retries & Guardrails ---
    max_concurrent_requests: int = Field(default=8, ge=1, le=256, alias="MAX_CONCURRENT_REQUESTS")
    llm_max_retries: int = Field(default=3, ge=0, le=10, alias="LLM_MAX_RETRIES")
    llm_retry_base_delay_seconds: float = Field(
        default=1.5, ge=0.1, le=30.0, alias="LLM_RETRY_BASE_DELAY_SECONDS"
    )
    max_tool_calls_per_turn: int = Field(default=12, ge=1, le=50, alias="MAX_TOOL_CALLS_PER_TURN")
    max_user_message_chars: int = Field(
        default=4000, ge=64, le=32000, alias="MAX_USER_MESSAGE_CHARS"
    )

    # --- Free Public API Integrations ---
    enable_external_free_apis: bool = Field(default=True, alias="ENABLE_EXTERNAL_FREE_APIS")
    external_api_timeout_seconds: float = Field(
        default=4.0, ge=0.5, le=30.0, alias="EXTERNAL_API_TIMEOUT_SECONDS"
    )
    external_api_cache_ttl_seconds: int = Field(
        default=300, ge=10, le=86400, alias="EXTERNAL_API_CACHE_TTL_SECONDS"
    )

    # --- HTTP API & Security ---
    api_host: str = Field(default="127.0.0.1", alias="API_HOST")
    api_port: int = Field(default=8080, ge=1, le=65535, alias="API_PORT")
    api_cors_origins: str = Field(
        default="http://127.0.0.1:3000,http://localhost:3000",
        alias="API_CORS_ORIGINS",
    )
    api_auth_key: str | None = Field(default=None, alias="API_AUTH_KEY")
    api_rate_limit_requests: int = Field(
        default=30, ge=1, le=10000, alias="API_RATE_LIMIT_REQUESTS"
    )
    api_rate_limit_window_seconds: int = Field(
        default=60, ge=1, le=3600, alias="API_RATE_LIMIT_WINDOW_SECONDS"
    )

    @field_validator("api_cors_origins")
    @classmethod
    def _validate_cors_origins(cls, value: str) -> str:
        origins = [item.strip() for item in value.split(",") if item.strip()]
        if "*" in origins:
            raise ValueError("Wildcard '*' is prohibited in API_CORS_ORIGINS.")
        return ",".join(origins)

    @model_validator(mode="after")
    def _validate_session_backend(self) -> Settings:
        if self.session_backend == "database" and not self.session_db_url:
            raise ValueError("SESSION_DB_URL must be configured when SESSION_BACKEND='database'.")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Return parsed allow-listed CORS origins."""
        return [origin.strip() for origin in self.api_cors_origins.split(",") if origin.strip()]

    @property
    def effective_google_api_key(self) -> str | None:
        """Return configured Gemini API key (accepting GOOGLE_API_KEY or GEMINI_API_KEY)."""
        return self.google_api_key or self.gemini_api_key

    def ensure_google_genai_env(self) -> None:
        """Synchronize effective API key and enterprise mode flag for Google ADK / GenAI SDK."""
        key = self.effective_google_api_key
        if key and not os.environ.get("GOOGLE_API_KEY"):
            os.environ["GOOGLE_API_KEY"] = key
        os.environ.setdefault(
            "GOOGLE_GENAI_USE_ENTERPRISE",
            "TRUE" if self.google_genai_use_vertexai else "FALSE",
        )

    def resolve_api_auth_key(self) -> str:
        """Resolve API authentication key with fail-closed production enforcement.

        In production, missing API_AUTH_KEY fails closed immediately.
        In local/dev/test environments, an ephemeral cryptographically random key is
        generated with a warning to avoid horizontal-scalability surprises.
        """
        if self.api_auth_key and len(self.api_auth_key.strip()) >= 16:
            return self.api_auth_key.strip()
        if self.app_env == "production":
            raise RuntimeError("API_AUTH_KEY (>= 16 chars) is mandatory when APP_ENV=production.")
        logger.warning(
            "API_AUTH_KEY not configured; generating ephemeral per-instance key "
            "(not suitable for horizontal scaling)."
        )
        return secrets.token_urlsafe(32)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear settings cache (used in tests)."""
    get_settings.cache_clear()
