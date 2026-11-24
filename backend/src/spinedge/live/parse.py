"""Turn OddsPapi responses into SpinEdge rows.

The parsers follow the OddsPapi v4 docs. Where the docs and OddsPapi's own
table tennis examples disagree (the shape of ``/scores``), both shapes are
accepted. Anything unrecognised raises :class:`ParseError` with the keys that
were found, and the raw response stays on disk for a fix.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from spinedge.ingest.scores import ScoreError, validate_set_scores
from spinedge.timeutils import to_utc_naive

WINNER_MARKET = 251
"""Table tennis match-winner market (OddsPapi's sportId * 10 + 1 pattern)."""
OUTCOME_A, OUTCOME_B = 251, 252
"""Winner outcomes for participant 1 (player A) and participant 2 (player B)."""

STATUS_NOT_STARTED, STATUS_LIVE, STATUS_FINISHED, STATUS_CANCELLED = 0, 1, 2, 3


class ParseError(ValueError):
    """A response did not have the expected shape."""


def parse_time(value: Any) -> datetime:
    """OddsPapi ISO timestamp (``...Z`` or ``+00:00``) as naive UTC."""
    if not isinstance(value, str) or not value:
        raise ParseError(f"not a timestamp: {value!r}")
    return to_utc_naive(datetime.fromisoformat(value.replace("Z", "+00:00")))


def match_id(fixture_id: str) -> str:
    """SpinEdge external id for an OddsPapi fixture."""
    return f"OP-{fixture_id}"


# --- fixtures -----------------------------------------------------------------


def fixture_record(raw: dict[str, Any]) -> dict[str, Any]:
    """The fields SpinEdge keeps from a ``/fixtures`` item."""
    try:
        return {
            "fixture_id": str(raw["fixtureId"]),
            "start_time": parse_time(raw["startTime"]).isoformat(),
            "status_id": int(raw["statusId"]),
            "tournament_id": raw.get("tournamentId"),
            "competition": raw.get("tournamentName") or f"Tournament {raw.get('tournamentId')}",
            "player_a": raw["participant1Name"],
            "player_b": raw["participant2Name"],
            "player_a_id": f"OP-{raw['participant1Id']}",
            "player_b_id": f"OP-{raw['participant2Id']}",
        }
    except KeyError as exc:
        raise ParseError(f"fixture without {exc}; keys: {sorted(raw)}") from exc


# --- odds ---------------------------------------------------------------------


def _player_price(outcomes: dict[str, Any], outcome_id: int) -> tuple[float, str | None] | None:
    player = (outcomes.get(str(outcome_id)) or {}).get("players", {}).get("0")
    if not player or player.get("active") is False:
        return None
    price = player.get("price")
    if not isinstance(price, int | float) or price <= 1.0:
        return None
    return float(price), player.get("changedAt")


def winner_prices(fixture_odds: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Current match-winner prices per bookmaker: ``{slug: (odds_a, odds_b)}``.

    Suspended bookmakers, inactive prices and OddsPapi's internal feeds
    (slugs containing ``+``) are skipped.
    """
    out: dict[str, tuple[float, float]] = {}
    for slug, book in (fixture_odds.get("bookmakerOdds") or {}).items():
        if "+" in slug or not isinstance(book, dict) or book.get("suspended"):
            continue
        if book.get("bookmakerIsActive") is False:
            continue
        market = (book.get("markets") or {}).get(str(WINNER_MARKET)) or {}
        if market.get("marketActive") is False:
            continue
        outcomes = market.get("outcomes") or {}
        a, b = _player_price(outcomes, OUTCOME_A), _player_price(outcomes, OUTCOME_B)
        if a and b:
            out[slug] = (a[0], b[0])
    return out


def fixtures_in_odds_payload(payload: Any) -> list[dict[str, Any]]:
    """``/odds-by-tournaments`` items, whether the payload is a list or keyed by fixture."""
    if payload is None:
        return []
    if isinstance(payload, list):
        return [f for f in payload if isinstance(f, dict)]
    if isinstance(payload, dict):
        if "fixtureId" in payload:
            return [payload]
        return [f for f in payload.values() if isinstance(f, dict) and "fixtureId" in f]
    raise ParseError(f"unexpected odds payload type {type(payload).__name__}")


@dataclass(frozen=True)
class LinePair:
    """Opening and closing price for one bookmaker."""

    bookmaker: str
    open_a: float
    open_b: float
    open_at: datetime
    close_a: float
    close_b: float
    close_at: datetime


def _history(
    outcomes: dict[str, Any], outcome_id: int, before: datetime
) -> list[tuple[datetime, float]]:
    entries = (outcomes.get(str(outcome_id)) or {}).get("players", {}).get("0") or []
    out = []
    for e in entries:
        price = e.get("price")
        if not isinstance(price, int | float) or price <= 1.0 or e.get("active") is False:
            continue
        at = parse_time(e.get("createdAt"))
        if at < before:
            out.append((at, float(price)))
    return sorted(out)


def opening_closing(payload: dict[str, Any], start_time: datetime) -> list[LinePair]:
    """Opening and closing winner prices from ``/historical-odds``.

    Only prices recorded strictly before ``start_time`` are used. The opening
    line is the first moment both prices exist; the closing line is the last
    price of each side before the start.
    """
    pairs = []
    for slug, book in (payload.get("bookmakers") or {}).items():
        market = (book.get("markets") or {}).get(str(WINNER_MARKET)) or {}
        outcomes = market.get("outcomes") or {}
        a = _history(outcomes, OUTCOME_A, start_time)
        b = _history(outcomes, OUTCOME_B, start_time)
        if not a or not b:
            continue
        open_at = max(a[0][0], b[0][0])
        open_a = [p for t, p in a if t <= open_at][-1]
        open_b = [p for t, p in b if t <= open_at][-1]
        close_at = max(a[-1][0], b[-1][0])
        pairs.append(LinePair(slug, open_a, open_b, open_at, a[-1][1], b[-1][1], close_at))
    return pairs


# --- scores -------------------------------------------------------------------


def _pair(value: Any) -> tuple[int, int] | None:
    if not isinstance(value, dict):
        return None
    for ka, kb in (("participant1Score", "participant2Score"), ("p1", "p2"), ("home", "away")):
        a, b = value.get(ka), value.get(kb)
        if isinstance(a, int | float) and isinstance(b, int | float):
            return int(a), int(b)
    return None


def _period_number(key: str) -> int | None:
    m = re.fullmatch(r"p?(\d+)", key)
    return int(m.group(1)) if m else None


@dataclass(frozen=True)
class MatchResult:
    """Final score of a finished fixture, from player A's side."""

    sets_a: int
    sets_b: int
    set_points: tuple[tuple[int, int], ...]
    best_of: int

    @property
    def winner(self) -> str:
        return "A" if self.sets_a > self.sets_b else "B"

    @property
    def set_scores(self) -> str:
        return ",".join(f"{a}-{b}" for a, b in self.set_points)


def parse_scores(payload: Any) -> MatchResult:
    """Result from ``/scores``.

    Accepts the documented shape (``scores`` keyed ``"0"``, ``"1"``, ... where
    ``"0"`` is the match total) and the shape in OddsPapi's table tennis
    examples (``scores.periods`` keyed ``p1``...``p7`` plus ``result``).
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("scores"), dict):
        keys = sorted(payload) if isinstance(payload, dict) else type(payload).__name__
        raise ParseError(f"scores payload without 'scores'; got {keys}")
    scores: dict[str, Any] = payload["scores"]
    if isinstance(scores.get("periods"), dict):
        scores = {**scores["periods"], **{k: v for k, v in scores.items() if k != "periods"}}

    total = _pair(scores.get("result")) or _pair(scores.get("0"))
    sets: list[tuple[int, tuple[int, int]]] = []
    for key, value in scores.items():
        n = _period_number(key)
        pair = _pair(value)
        if n and pair and pair != (0, 0):
            sets.append((n, pair))
    points = tuple(p for _, p in sorted(sets))

    # Counts from the set points when they make a legal finished match.
    for best_of in (5, 7, 3):
        try:
            sa, sb = validate_set_scores(list(points), best_of)
        except ScoreError:
            continue
        if total is None or total == (sa, sb):
            return MatchResult(sa, sb, points, best_of)

    if total is None or total[0] == total[1]:
        raise ParseError(f"no final score in scores payload; keys: {sorted(scores)}")
    sa, sb = total
    return MatchResult(sa, sb, (), 2 * max(sa, sb) - 1)


# --- account ------------------------------------------------------------------


def account_usage(payload: Any) -> tuple[int, int] | None:
    """``(request_count, request_limit)`` of the active subscription in ``/account``."""
    if not isinstance(payload, dict):
        return None
    subs = [s for s in payload.get("subscriptions") or [] if isinstance(s, dict)]
    current = payload.get("current_subscription_id")
    chosen = [s for s in subs if s.get("subscription_id") == current] or [
        s for s in subs if s.get("is_active")
    ]
    for sub in chosen:
        count, limit = sub.get("request_count"), sub.get("request_limit")
        if isinstance(count, int) and isinstance(limit, int):
            return count, limit
    return None
