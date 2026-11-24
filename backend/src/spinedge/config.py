"""Application settings loaded from environment variables / ``.env``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BACKEND_DIR / "data"


class Settings(BaseSettings):
    """Runtime configuration. Every field can be overridden with ``SPINEDGE_<NAME>``."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_prefix="SPINEDGE_",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{(DATA_DIR / 'spinedge.db').as_posix()}"
    cors_origins: str = "http://localhost:3000"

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
