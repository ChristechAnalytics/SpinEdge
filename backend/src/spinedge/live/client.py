"""Small OddsPapi v4 client that respects the free plan's limits.

* **Monthly budget.** Billable calls are counted in ``usage.json``; a call that
  would go over :attr:`Settings.live_monthly_budget` raises
  :class:`BudgetExceeded` *before* anything is sent. OddsPapi counts a request
  even when it fails, so failed calls are counted too.
* **Pacing.** Each endpoint has a minimum gap between calls (from the
  OddsPapi docs); the client waits instead of getting rate limited, because a
  rate-limited call still costs a request.
* **Raw copies.** Every successful response is saved under ``raw/`` so the
  data can be re-parsed later without spending requests again.

Only endpoints and fields documented by OddsPapi are used. The API key is
sent as the ``apiKey`` query parameter and is never written to disk or logs.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from spinedge.timeutils import utcnow

BASE_URL = "https://api.oddspapi.io/v4"
TABLE_TENNIS_SPORT_ID = 25

MIN_INTERVAL_S: dict[str, float] = {
    "odds": 0.5,
    "fixture": 0.5,
    "odds-by-tournaments": 1.0,
    "scores": 1.0,
    "tournaments": 1.0,
    "markets": 1.0,
    "account": 1.0,
    "fixtures": 2.0,
    "settlements": 2.0,
    "historical-odds": 6.0,
}
"""Minimum seconds between two calls to the same endpoint (OddsPapi docs)."""

FREE_ENDPOINTS = frozenset({"account", "historical-odds"})
"""Endpoints that do not use the monthly quota."""


OTHER_USAGE = "other"
"""Ledger entry for requests OddsPapi counted that SpinEdge didn't make itself."""
MAX_RATE_LIMIT_RETRIES = 2
MAX_RETRY_WAIT_S = 60.0


class OddsPapiError(RuntimeError):
    """The API answered with an error."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"OddsPapi {status} {code}: {message}")
        self.status = status
        self.code = code


class BudgetExceeded(RuntimeError):
    """A billable call would go over this month's budget."""


@dataclass
class UsageLedger:
    """Billable requests per month, persisted as JSON."""

    path: Path
    budget: int
    months: dict[str, dict[str, int]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path, budget: int) -> UsageLedger:
        months: dict[str, dict[str, int]] = {}
        if path.exists():
            months = json.loads(path.read_text(encoding="utf-8"))
        return cls(path, budget, months)

    @staticmethod
    def month_key(now: datetime | None = None) -> str:
        return (now or utcnow()).strftime("%Y-%m")

    def used(self, now: datetime | None = None) -> int:
        """Billable requests spent this month."""
        return sum(self.months.get(self.month_key(now), {}).values())

    def remaining(self, now: datetime | None = None) -> int:
        return max(self.budget - self.used(now), 0)

    def by_endpoint(self, now: datetime | None = None) -> dict[str, int]:
        return dict(self.months.get(self.month_key(now), {}))

    def check(self, endpoint: str) -> None:
        if self.remaining() < 1:
            raise BudgetExceeded(
                f"Monthly budget of {self.budget} requests used up; not calling /{endpoint}. "
                "It resets on the 1st (UTC), or raise SPINEDGE_LIVE_MONTHLY_BUDGET."
            )

    def record(self, endpoint: str) -> None:
        month = self.months.setdefault(self.month_key(), {})
        month[endpoint] = month.get(endpoint, 0) + 1
        self._save()

    def observe_server_count(self, count: int) -> None:
        """Align with OddsPapi's own count (e.g. requests made outside SpinEdge)."""
        month = self.months.setdefault(self.month_key(), {})
        own = sum(v for k, v in month.items() if k != OTHER_USAGE)
        month[OTHER_USAGE] = max(count - own, 0)
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.months, indent=2, sort_keys=True), encoding="utf-8")


def _slug(params: dict[str, Any]) -> str:
    text = "_".join(f"{k}-{v}" for k, v in sorted(params.items()))
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", text)[:80]


class OddsPapiClient:
    """Thin wrapper over the endpoints SpinEdge needs."""

    def __init__(
        self,
        api_key: str,
        ledger: UsageLedger,
        raw_dir: Path | None = None,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not api_key:
            raise ValueError("ODDSPAPI_API_KEY is not set (add it to backend/.env)")
        self._key = api_key
        self.ledger = ledger
        self.raw_dir = raw_dir
        self._http = http or httpx.Client(base_url=BASE_URL, timeout=30.0)
        self._sleep = sleep
        self._clock = clock
        self._last_call: dict[str, float] = {}

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> OddsPapiClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- plumbing -------------------------------------------------------------

    def _pace(self, endpoint: str) -> None:
        gap = MIN_INTERVAL_S.get(endpoint, 1.0)
        last = self._last_call.get(endpoint)
        if last is not None:
            wait = gap - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_call[endpoint] = self._clock()

    def get(self, endpoint: str, params: dict[str, Any] | None = None) -> Any:
        """GET ``/v4/<endpoint>``. Returns parsed JSON, or None for "no data" (404)."""
        params = dict(params or {})
        billable = endpoint not in FREE_ENDPOINTS
        for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
            if billable:
                self.ledger.check(endpoint)
            self._pace(endpoint)
            response = self._http.get(f"/{endpoint}", params={**params, "apiKey": self._key})
            if billable and response.status_code != 401:
                # OddsPapi counts every processed call, errors included (401 = rejected early).
                self.ledger.record(endpoint)

            if response.status_code == 404:
                return None
            if response.status_code < 400:
                data = response.json()
                self._save_raw(endpoint, params, data)
                return data

            code, message, retry_ms = "HTTP_ERROR", response.text[:200], None
            try:
                err = response.json().get("error", {})
                code, message = err.get("code", code), err.get("message", message)
                retry_ms = err.get("retryMs")
            except (ValueError, AttributeError):
                pass
            if code == "RATE_LIMITED" and attempt < MAX_RATE_LIMIT_RETRIES:
                wait = (retry_ms or 5000) / 1000 + 0.5
                self._sleep(min(wait, MAX_RETRY_WAIT_S))
                continue
            raise OddsPapiError(response.status_code, code, message)
        raise AssertionError("unreachable")

    def _save_raw(self, endpoint: str, params: dict[str, Any], data: Any) -> None:
        if self.raw_dir is None:
            return
        now = utcnow()
        folder = self.raw_dir / now.strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{now.strftime('%H%M%S%f')}_{endpoint}_{_slug(params)}.json"
        (folder / name).write_text(json.dumps(data), encoding="utf-8")

    # --- endpoints ------------------------------------------------------------

    def account(self) -> Any:
        """Plan and usage (free: does not use the quota)."""
        return self.get("account")

    def tournaments(self, sport_id: int = TABLE_TENNIS_SPORT_ID) -> list[dict[str, Any]]:
        return list(self.get("tournaments", {"sportId": sport_id}) or [])

    def fixtures(self, tournament_id: int, start: datetime, end: datetime) -> list[dict[str, Any]]:
        params = {
            "tournamentId": tournament_id,
            "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        return list(self.get("fixtures", params) or [])

    def odds_by_tournaments(self, tournament_ids: list[int], bookmaker: str) -> Any:
        ids = ",".join(str(t) for t in tournament_ids[:5])
        return self.get("odds-by-tournaments", {"tournamentIds": ids, "bookmaker": bookmaker})

    def scores(self, fixture_id: str) -> Any:
        return self.get("scores", {"fixtureId": fixture_id})

    def historical_odds(self, fixture_id: str, bookmakers: list[str]) -> Any:
        """Price history of a finished fixture (free: does not use the quota)."""
        return self.get(
            "historical-odds", {"fixtureId": fixture_id, "bookmakers": ",".join(bookmakers[:3])}
        )
