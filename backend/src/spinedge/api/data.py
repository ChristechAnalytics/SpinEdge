"""In-memory view of the dataset that the API serves.

Loaded once at startup: matches, odds snapshots, the leakage-free feature
table and the walk-forward model predictions written by ``spinedge backtest``.
Every number shown in the UI comes from these tables.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pandas as pd
from sqlalchemy.orm import Session

from spinedge.db.models import MatchStatus
from spinedge.db.queries import load_matches, load_odds_snapshots
from spinedge.features import build_features
from spinedge.features.market import fair_prob_a
from spinedge.timeutils import utcnow

RANKED_MIN_MATCHES = 5
"""Completed matches a player needs before they get a ranking position."""
LIVE_ID_PREFIX = "OP-"


def clean(value: Any) -> Any:
    """Turn NaN / numpy scalars into JSON-friendly Python values."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
        if isinstance(value, float) and math.isnan(value):
            return None
    return value


@dataclass
class DataStore:
    """All tables the API reads, indexed by database match id."""

    matches: pd.DataFrame
    snapshots: pd.DataFrame
    features: pd.DataFrame
    predictions: pd.DataFrame
    latest_market: pd.Series = field(default_factory=pd.Series)
    """Margin-free consensus P(A) from the latest pre-match snapshot of each bookmaker."""
    live: bool = False
    """True for live data (real clock); False for historical or synthetic datasets."""
    now: pd.Timestamp = field(default_factory=lambda: pd.Timestamp(utcnow()))
    """The dataset's "current time": the real clock for live data, otherwise just
    before the first scheduled match (so a fixed dataset still has upcoming matches)."""
    players: pd.DataFrame = field(default_factory=pd.DataFrame)
    """One row per player: rating, record, form, rank, next match."""
    appearances: pd.DataFrame = field(default_factory=pd.DataFrame)
    """One row per (player, match), in time order."""

    @classmethod
    def load(cls, session: Session, predictions_path: Path) -> DataStore:
        matches = load_matches(session)
        snaps = load_odds_snapshots(session)
        features = build_features(matches, snaps)
        matches = matches.set_index("match_id", drop=False)
        if predictions_path.exists():
            predictions = pd.read_csv(
                predictions_path, index_col="match_id", parse_dates=["start_time"]
            )
        else:
            predictions = pd.DataFrame(
                {
                    "start_time": pd.Series(dtype="datetime64[ns]"),
                    "a_won": pd.Series(dtype=float),
                    "p_lgbm": pd.Series(dtype=float),
                },
                index=pd.Index([], name="match_id"),
            )
        store = cls(matches, snaps, features, predictions)
        store.latest_market = store._latest_market()
        store.live = bool(matches["external_id"].astype(str).str.startswith(LIVE_ID_PREFIX).any())
        store.now = store._clock()
        store.appearances = store._appearances()
        store.players = store._player_table()
        return store

    def _clock(self) -> pd.Timestamp:
        if self.live or self.matches.empty:
            return pd.Timestamp(utcnow())
        scheduled = self.matches[self.matches["status"] == MatchStatus.SCHEDULED]
        if not scheduled.empty:
            return pd.Timestamp(scheduled["start_time"].min()) - pd.Timedelta(minutes=1)
        return pd.Timestamp(self.matches["start_time"].max()) + pd.Timedelta(minutes=1)

    def _appearances(self) -> pd.DataFrame:
        m = self.matches
        parts = []
        for side in ("a", "b"):
            pid = m[f"player_{side}_id"]
            parts.append(
                pd.DataFrame(
                    {
                        "player_id": pid,
                        "name": m[f"player_{side}"],
                        "match_id": m["match_id"],
                        "start_time": m["start_time"],
                        "status": m["status"],
                        "competition": m["competition"],
                        "won": (m["winner_id"] == pid).where(m["winner_id"].notna()),
                        "elo": self.features[f"elo_{side}"].reindex(m.index),
                    }
                )
            )
        if not parts or m.empty:
            return pd.DataFrame(columns=["player_id", "name", "match_id", "start_time", "status"])
        return pd.concat(parts, ignore_index=True).sort_values(["start_time", "match_id"])

    def _player_table(self) -> pd.DataFrame:
        app = self.appearances
        if app.empty:
            return pd.DataFrame()
        rows = []
        for pid, g in app.groupby("player_id", sort=False):
            done = g[g["won"].notna()]
            upcoming = g[(g["status"] == MatchStatus.SCHEDULED) & (g["start_time"] > self.now)]
            wins = int(done["won"].astype(bool).sum())
            rows.append(
                {
                    "id": int(cast(int, pid)),
                    "name": str(g["name"].iloc[-1]),
                    "elo": float(g["elo"].iloc[-1]),
                    "played": len(done),
                    "wins": wins,
                    "losses": len(done) - wins,
                    "win_rate": wins / len(done) if len(done) else None,
                    "form": [bool(x) for x in done["won"].tail(5)],
                    "competition": str(g["competition"].mode().iloc[0]),
                    "last_played": done["start_time"].iloc[-1] if len(done) else None,
                    "next_match_id": int(upcoming["match_id"].iloc[0]) if len(upcoming) else None,
                    "next_match_time": upcoming["start_time"].iloc[0] if len(upcoming) else None,
                }
            )
        table = pd.DataFrame(rows).set_index("id", drop=False)
        ranked = table[table["played"] >= RANKED_MIN_MATCHES]
        table["rank"] = ranked["elo"].rank(ascending=False, method="min").reindex(table.index)
        return table

    def _latest_market(self) -> pd.Series:
        """Consensus of each bookmaker's latest snapshot before the start."""
        if self.snapshots.empty:
            return pd.Series(dtype=float)
        start = self.snapshots["match_id"].map(self.matches["start_time"])
        pre = self.snapshots[self.snapshots["captured_at"] < start]
        latest = pre.sort_values("captured_at").groupby(["match_id", "bookmaker"]).last()
        fair = fair_prob_a(latest["odds_a"], latest["odds_b"], "proportional")
        return fair.groupby(level="match_id").mean()

    # --- lookups -------------------------------------------------------------

    def has(self, match_id: int) -> bool:
        return match_id in self.matches.index

    def match(self, match_id: int) -> pd.Series:
        return cast(pd.Series, self.matches.loc[match_id])

    def feature_row(self, match_id: int) -> pd.Series:
        return cast(pd.Series, self.features.loc[match_id])

    def model_prob(self, match_id: int) -> float | None:
        """Out-of-sample model probability for A (None outside the backtest's test periods)."""
        if match_id in self.predictions.index:
            value = float(cast(float, self.predictions.loc[match_id, "p_lgbm"]))
            return cast(float | None, clean(value))
        return None

    def prediction(self, match_id: int) -> tuple[float | None, str | None]:
        """What the UI shows: the model's probability, else the rating-based one."""
        model = self.model_prob(match_id)
        if model is not None:
            return model, "model"
        if match_id in self.features.index:
            elo = clean(self.features.loc[match_id, "elo_prob_a"])
            if elo is not None:
                return float(elo), "rating"
        return None, None

    def state(self, row: pd.Series) -> str:
        """upcoming | awaiting_result | finished | cancelled."""
        status = row["status"]
        if status == MatchStatus.CANCELLED:
            return "cancelled"
        if status != MatchStatus.SCHEDULED:
            return "finished"
        return "upcoming" if row["start_time"] > self.now else "awaiting_result"

    def market_prob(self, match_id: int) -> float | None:
        if match_id in self.latest_market.index:
            return cast(float | None, clean(float(self.latest_market.loc[match_id])))
        return None

    def snapshots_for(self, match_id: int) -> pd.DataFrame:
        return self.snapshots[self.snapshots["match_id"] == match_id]

    def player_matches(self, player_id: int) -> pd.DataFrame:
        m = self.matches
        return m[(m["player_a_id"] == player_id) | (m["player_b_id"] == player_id)]
