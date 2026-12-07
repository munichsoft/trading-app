"""Application configuration loaded from Trading repo root .env and environment."""

from __future__ import annotations

import secrets
import tempfile
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Typed runtime configuration for Trading GPT API."""

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")
    fred_api_key: str = Field(default="", alias="FRED_API_KEY")

    session_secret: str = Field(
        default_factory=lambda: secrets.token_urlsafe(32),
        alias="SESSION_SECRET",
    )
    session_db_path: str = Field(default="", alias="SESSION_DB_PATH")
    public_app_url: str = Field(default="http://localhost:3000", alias="PUBLIC_APP_URL")
    scalable_mcp_url: str = Field(
        default="https://mcp.scalable.capital/mcp",
        alias="SCALABLE_MCP_URL",
    )

    deep_debate_cooldown_seconds: int = Field(
        default=60,
        alias="DEEP_DEBATE_COOLDOWN_SECONDS",
    )
    chat_max_requests_per_minute: int = Field(
        default=20,
        alias="CHAT_MAX_REQUESTS_PER_MINUTE",
    )

    @field_validator("session_secret", mode="before")
    @classmethod
    def _ensure_non_empty_secret(cls, value: object) -> str:
        if isinstance(value, str) and value.strip():
            return value.strip()
        return secrets.token_urlsafe(32)

    @property
    def effective_gemini_key(self) -> str:
        return self.gemini_api_key or self.google_api_key

    @property
    def scalable_redirect_uri(self) -> str:
        return f"{self.public_app_url.rstrip('/')}/api/auth/scalable/callback"

    @property
    def resolved_session_db_path(self) -> Path:
        custom = self.session_db_path.strip()
        if custom:
            return Path(custom)
        for root in (REPO_ROOT, Path.cwd()):
            api_dir = root / "apps" / "api"
            if api_dir.is_dir():
                return api_dir / ".sessions.db"
        return Path(tempfile.gettempdir()) / "trading_gpt_sessions.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
