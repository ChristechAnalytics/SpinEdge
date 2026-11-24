"""Application settings loaded from environment variables / ``.env``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"


class Settings(BaseSettings):
    """Runtime configuration. Every field can be overridden with ``SPINEDGE_<NAME>``."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_prefix="SPINEDGE_",
        extra="ignore",
        populate_by_name=True,
    )

    database_url: str = f"sqlite:///{(DATA_DIR / 'spinedge.db').as_posix()}"
    cors_origins: str = "http://localhost:3000"

    # --- LLM analyst (Phase 3.5) ---
    anthropic_api_key: SecretStr | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    """Read from ANTHROPIC_API_KEY (environment or backend/.env). When unset, the SDK's
    own credential chain is used (e.g. an ``ant auth login`` profile)."""
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_prompt_version: str = "v1"
    llm_adjustment: Literal["off", "on"] = "off"
    """Apply the analyst's suggested adjustment to displayed probabilities. Keep this
    "off" unless `spinedge analyst evaluate` shows it improves log loss and calibration."""
    llm_log_dir: Path = DATA_DIR / "llm_logs"

    @property
    def resolved_database_url(self) -> str:
        """Database URL with relative SQLite paths resolved against the backend folder.

        This makes ``sqlite:///data/spinedge.db`` work no matter which directory
        the CLI is launched from.
        """
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            raw = self.database_url[len(prefix) :]
            if raw and raw != ":memory:" and not Path(raw).is_absolute():
                return prefix + (BACKEND_DIR / raw).as_posix()
        return self.database_url

    @property
    def cors_origin_list(self) -> list[str]:
        """CORS origins as a list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
