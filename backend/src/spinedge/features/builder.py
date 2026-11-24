"""Leakage-free match features built in a single chronological pass.

How leakage is prevented
------------------------
Matches are processed in start-time order, grouped by identical start time.
For each group the builder:

1. computes features for **every** match in the group from the current state
   (which only holds results of matches that started earlier), then
2. applies the group's results to the state.

So a match's features can never depend on its own result, on a later match, or
on a match that started at the same moment. Market features only use odds
captured strictly before the start (see :mod:`spinedge.features.market`).

Decision time
-------------
``market_close_prob_a`` is only known moments before the start. A model that
is used to bet at *opening* odds must not use it as an input; see
:data:`CLOSING_LINE_FEATURES`.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import groupby
from typing import Any, cast

import pandas as pd

from spinedge.db.models import MatchStatus
from spinedge.features.market import MARKET_COLUMNS, market_probabilities
from spinedge.odds.margin import MarginMethod
from spinedge.ratings.base import MatchResult
from spinedge.ratings.elo import Elo, EloConfig

REQUIRED_MATCH_COLUMNS = (
    "match_id", "start_time", "player_a_id", "player_b_id",
    "status", "winner_id", "sets_a", "sets_b", "best_of",
)  # fmt: skip
CLOSING_LINE_FEATURES = ("market_close_prob_a",)
"""Features only known at the closing line. Exclude them when betting earlier."""

_PLAYED = {MatchStatus.COMPLETED, MatchStatus.RETIRED}
"""Statuses where the players actually played (count towards fatigue and rest)."""


@dataclass(frozen=True)
class FeatureConfig:
    """Feature-generation settings."""

    form_windows: tuple[int, ...] = (5, 10, 20)
    set_window: int = 20
    """Number of recent matches used for the set-win percentage."""
    elo: EloConfig = field(default_factory=EloConfig)
    margin_method: MarginMethod = "proportional"
    rate_retirements: bool = False
    """Let retirements update ratings, form and head-to-head (default: no)."""


@dataclass
class _PlayerState:
    """What is known about a player at a given moment."""

    recent: deque[tuple[bool, int, int]]
    """Most recent rated results: (won, sets_won, sets_lost)."""
    last_start: datetime | None = None
    day: date | None = None
    day_count: int = 0
    starts_24h: deque[datetime] = field(default_factory=deque)

    def form(self, window: int) -> float:
        results = list(self.recent)[-window:]
        return sum(r[0] for r in results) / len(results) if results else math.nan

    def set_win_pct(self, window: int) -> float:
        results = list(self.recent)[-window:]
        won = sum(r[1] for r in results)
        total = won + sum(r[2] for r in results)
        return won / total if total else math.nan

    def matches_today(self, when: datetime) -> int:
        return self.day_count if self.day == when.date() else 0

    def matches_last_24h(self, when: datetime) -> int:
        cutoff = when - timedelta(hours=24)
        return sum(1 for t in self.starts_24h if t > cutoff)

    def rest_days(self, when: datetime) -> float:
        if self.last_start is None:
            return math.nan
        return (when - self.last_start).total_seconds() / 86_400

    def record_played(self, when: datetime) -> None:
        if self.day != when.date():
            self.day, self.day_count = when.date(), 0
        self.day_count += 1
        self.last_start = when
        self.starts_24h.append(when)
        while self.starts_24h and self.starts_24h[0] <= when - timedelta(hours=24):
            self.starts_24h.popleft()


class FeatureBuilder:
    """Holds rating and history state while matches are fed in time order."""

    def __init__(self, config: FeatureConfig | None = None) -> None:
        self.config = config or FeatureConfig()
        self.elo = Elo(self.config.elo)
        self._players: dict[int, _PlayerState] = {}
        self._h2h: dict[tuple[int, int], list[int]] = {}
        self._history_len = max((*self.config.form_windows, self.config.set_window))

    def _player(self, player_id: int) -> _PlayerState:
        state = self._players.get(player_id)
        if state is None:
            state = _PlayerState(recent=deque(maxlen=self._history_len))
            self._players[player_id] = state
        return state

    def features_for(self, a: int, b: int, when: datetime) -> dict[str, float]:
        """Pre-match features for A vs B starting at ``when`` (does not change state)."""
        pa, pb = self._player(a), self._player(b)
        elo_a, elo_b = self.elo.rating(a), self.elo.rating(b)
        out: dict[str, float] = {
            "elo_a": elo_a,
            "elo_b": elo_b,
            "elo_diff": elo_a - elo_b,
            "elo_prob_a": self.elo.predict(a, b),
            "matches_a": self.elo.matches_played(a),
            "matches_b": self.elo.matches_played(b),
        }
        for w in self.config.form_windows:
            fa, fb = pa.form(w), pb.form(w)
            out[f"form{w}_a"], out[f"form{w}_b"], out[f"form{w}_diff"] = fa, fb, fa - fb

        key = (min(a, b), max(a, b))
        wins = self._h2h.get(key, [0, 0])
        wins_a = wins[0] if a < b else wins[1]
        total = wins[0] + wins[1]
        out["h2h_matches"] = total
        out["h2h_wins_a"] = wins_a
        out["h2h_win_rate_a"] = wins_a / total if total else math.nan

        out["today_matches_a"] = pa.matches_today(when)
        out["today_matches_b"] = pb.matches_today(when)
        out["last24h_matches_a"] = pa.matches_last_24h(when)
        out["last24h_matches_b"] = pb.matches_last_24h(when)
        ra, rb = pa.rest_days(when), pb.rest_days(when)
        out["rest_days_a"], out["rest_days_b"], out["rest_days_diff"] = ra, rb, ra - rb

        sw = self.config.set_window
        sa, sb = pa.set_win_pct(sw), pb.set_win_pct(sw)
        out["set_win_pct_a"], out["set_win_pct_b"], out["set_win_pct_diff"] = sa, sb, sa - sb
        return out

    def apply_result(self, match: Mapping[str, Any]) -> None:
        """Update state with a match that has started (no-op for unplayed matches)."""
        status = match["status"]
        if status not in _PLAYED:
            return
        a, b, when = int(match["player_a_id"]), int(match["player_b_id"]), match["start_time"]
        pa, pb = self._player(a), self._player(b)
        pa.record_played(when)
        pb.record_played(when)

        rated = status == MatchStatus.COMPLETED or self.config.rate_retirements
        if not rated or pd.isna(match["winner_id"]):
            return
        a_won = int(match["winner_id"]) == a
        sets_a = 0 if pd.isna(match["sets_a"]) else int(match["sets_a"])
        sets_b = 0 if pd.isna(match["sets_b"]) else int(match["sets_b"])

        result = MatchResult(
            a_won=a_won, sets_a=sets_a, sets_b=sets_b, best_of=int(match["best_of"])
        )
        self.elo.update(a, b, result)
        pa.recent.append((a_won, sets_a, sets_b))
        pb.recent.append((not a_won, sets_b, sets_a))
        key = (min(a, b), max(a, b))
        wins = self._h2h.setdefault(key, [0, 0])
        wins[0 if (a_won == (a < b)) else 1] += 1


def _target(match: Mapping[str, Any]) -> float:
    """1.0 if A won a completed match, 0.0 if B won, NaN otherwise."""
    if match["status"] != MatchStatus.COMPLETED or pd.isna(match["winner_id"]):
        return math.nan
    return 1.0 if int(match["winner_id"]) == int(match["player_a_id"]) else 0.0


def build_features(
    matches: pd.DataFrame,
    snapshots: pd.DataFrame | None = None,
    config: FeatureConfig | None = None,
) -> pd.DataFrame:
    """Build one row of pre-match features per match.

    Args:
        matches: Output of :func:`spinedge.db.queries.load_matches` (or any frame
            with :data:`REQUIRED_MATCH_COLUMNS`).
        snapshots: Raw odds snapshots; market columns are NaN when omitted.
        config: Feature settings.

    Returns:
        DataFrame indexed by ``match_id`` in chronological order, with identity
        columns (``start_time``, ``status``, player ids), every feature, and the
        target ``a_won`` (NaN unless the match was completed).
    """
    missing = set(REQUIRED_MATCH_COLUMNS) - set(matches.columns)
    if missing:
        raise ValueError(f"matches is missing columns: {sorted(missing)}")
    builder = FeatureBuilder(config)
    ordered = matches.sort_values(["start_time", "match_id"], kind="stable")

    # Plain dicts and Python datetimes: much faster than pandas rows/Timestamps.
    rows = cast(list[dict[str, Any]], ordered[list(REQUIRED_MATCH_COLUMNS)].to_dict("records"))
    for row, when in zip(rows, ordered["start_time"].dt.to_pydatetime(), strict=True):
        row["start_time"] = when

    records: list[dict[str, object]] = []
    for when, group_iter in groupby(rows, key=lambda r: r["start_time"]):
        group = list(group_iter)
        for m in group:  # 1) features from state before this start time
            feats = builder.features_for(int(m["player_a_id"]), int(m["player_b_id"]), when)
            records.append(
                {
                    "match_id": m["match_id"],
                    "start_time": when,
                    "status": m["status"],
                    "player_a_id": int(m["player_a_id"]),
                    "player_b_id": int(m["player_b_id"]),
                    **feats,
                    "a_won": _target(m),
                }
            )
        for m in group:  # 2) only then learn from the results
            builder.apply_result(m)

    out = pd.DataFrame.from_records(records).set_index("match_id")
    if snapshots is not None:
        method = builder.config.margin_method
        market = market_probabilities(snapshots, out["start_time"], method)
        out = out.join(market, how="left")
    else:
        for col in MARKET_COLUMNS:
            out[col] = math.nan
    # Keep a numeric dtype even when no match has odds (an empty join yields objects).
    for col in ("market_open_prob_a", "market_close_prob_a"):
        out[col] = pd.to_numeric(out[col], errors="coerce").astype(float)
    out["n_bookmakers"] = out["n_bookmakers"].fillna(0).astype(int)
    return out


def feature_columns(df: pd.DataFrame, *, include_closing: bool = False) -> list[str]:
    """Model input columns of a :func:`build_features` frame.

    Args:
        df: Output of :func:`build_features`.
        include_closing: Include features only known at the closing line.
    """
    excluded = {"start_time", "status", "player_a_id", "player_b_id", "a_won", "n_bookmakers"}
    if not include_closing:
        excluded |= set(CLOSING_LINE_FEATURES)
    return [c for c in df.columns if c not in excluded]
