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
    llm_provider: Literal["gemini", "anthropic"] = "gemini"
    """Which API writes the analyst view."""
    gemini_api_key: SecretStr | None = Field(default=None, alias="GEMINI_API_KEY")
    """Read from GEMINI_API_KEY (environment or backend/.env)."""
    anthropic_api_key: SecretStr | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    """Read from ANTHROPIC_API_KEY (environment or backend/.env). When unset, the SDK's
    own credential chain is used (e.g. an ``ant auth login`` profile)."""
    llm_model: str | None = None
    """Model id; empty means the provider default (gemini-3.6-flash / claude-opus-5-5)."""
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    """Claude effort level (Gemini uses its model default)."""
    llm_prompt_version: str = "v4"
    """Prompt folder under prompts/analyst/. v4 = WTT men's singles bettor analysis;
    v3 = the same for any table tennis, with odds, recent
    matches and web research; v2 = fan preview without odds."""
    analyst_web_research: bool = True
    """Let v3 search the web (Gemini + Google Search) before upcoming live matches."""
    llm_adjustment: Literal["off", "on"] = "off"
    """Apply the analyst's suggested adjustment to displayed probabilities. Keep this
    "off" unless `spinedge analyst evaluate` shows it improves log loss and calibration."""
    llm_log_dir: Path = DATA_DIR / "llm_logs"
    analyst_as_of_minutes: int = 60
    """Decision time for analyses: odds after (start - this many minutes) are hidden."""

    # --- API (Phase 4) ---
    predictions_path: Path = BACKEND_DIR / "reports" / "synthetic" / "predictions.csv"
    """Walk-forward predictions served as the model's probabilities (from `spinedge backtest`)."""
    dataset_label: str = "Demo: simulated data, not WTT"
    """Shown in the UI so nobody mistakes demo data for WTT data."""

    # --- Live data (OddsPapi free plan) ---
    oddspapi_api_key: SecretStr | None = Field(default=None, alias="ODDSPAPI_API_KEY")
    """Read from ODDSPAPI_API_KEY (environment or backend/.env)."""
    live_dir: Path = DATA_DIR / "wtt"
    """WTT database (imported history + live data), sync state, raw API responses
    and the prediction log."""
    live_tournaments: str = ""
    """Comma-separated OddsPapi tournament ids to follow instead of discovering the
    WTT men's singles draws automatically (1 request per sync). Normally empty."""
    live_bookmaker: str = "sbobet"
    """Bookmaker whose prices are polled for upcoming matches. Check which books price
    a WTT event with `spinedge live check --tournament <id>`."""
    live_history_bookmakers: str = "pinnacle,sbobet,1xbet"
    """Up to 3 bookmakers for the free historical odds of finished matches."""
    live_monthly_budget: int = 240
    """Billable requests SpinEdge may spend per calendar month (UTC). The free plan
    has 250; the rest is a safety margin."""
    live_results_per_sync: int = 15
    """Most finished matches whose result is fetched per sync (1 request each)."""
    live_min_train_matches: int = 300
    """Finished matches needed before the model makes live predictions."""

    @property
    def live_database_url(self) -> str:
        """SQLite database with the WTT history and the live data."""
        return f"sqlite:///{(self.live_dir / 'wtt.db').as_posix()}"

    @property
    def tournament_ids(self) -> list[int]:
        """Manually configured tournaments (empty: discover WTT men's singles draws)."""
        return [int(t) for t in self.live_tournaments.split(",") if t.strip()]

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
    def llm_api_key(self) -> str | None:
        """API key for the selected provider (None lets the SDK find credentials itself)."""
        secret = self.gemini_api_key if self.llm_provider == "gemini" else self.anthropic_api_key
        value = secret.get_secret_value().strip() if secret else ""
        return value or None

    @property
    def cors_origin_list(self) -> list[str]:
        """CORS origins as a list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
