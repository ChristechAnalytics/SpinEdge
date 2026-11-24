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

from spinedge.db.queries import load_matches, load_odds_snapshots
from spinedge.features import build_features
from spinedge.features.market import fair_prob_a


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
        return store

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

    def market_prob(self, match_id: int) -> float | None:
        if match_id in self.latest_market.index:
            return cast(float | None, clean(float(self.latest_market.loc[match_id])))
        return None

    def snapshots_for(self, match_id: int) -> pd.DataFrame:
        return self.snapshots[self.snapshots["match_id"] == match_id]

    def player_matches(self, player_id: int) -> pd.DataFrame:
        m = self.matches
        return m[(m["player_a_id"] == player_id) | (m["player_b_id"] == player_id)]
