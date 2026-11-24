"""Margin-free market probabilities from bookmaker odds."""

from __future__ import annotations

import pandas as pd

from spinedge.odds.lines import select_opening_closing
from spinedge.odds.margin import MarginMethod, remove_margin_two_way

MARKET_COLUMNS = ("market_open_prob_a", "market_close_prob_a", "n_bookmakers")


def _fair_prob_a(odds_a: pd.Series, odds_b: pd.Series, method: MarginMethod) -> pd.Series:
    """Margin-free probability of A for each row."""
    if method == "proportional":
        inv_a, inv_b = 1.0 / odds_a, 1.0 / odds_b
        return inv_a / (inv_a + inv_b)
    return pd.Series(
        [remove_margin_two_way(a, b, method)[0] for a, b in zip(odds_a, odds_b, strict=True)],
        index=odds_a.index,
        dtype=float,
    )


def market_probabilities(
    snapshots: pd.DataFrame,
    start_times: pd.Series,
    method: MarginMethod = "proportional",
) -> pd.DataFrame:
    """Consensus opening and closing probability of A for every match with odds.

    Each bookmaker's line has its margin removed; the consensus is the mean
    over bookmakers. As a second line of defence against leakage (the importer
    already rejects them), snapshots captured at or after the match start are
    dropped here.

    Args:
        snapshots: Raw snapshots (see :data:`spinedge.odds.lines.SNAPSHOT_COLUMNS`).
        start_times: Match start time indexed by ``match_id``.
        method: Margin-removal method.

    Returns:
        DataFrame indexed by ``match_id`` with :data:`MARKET_COLUMNS`.
    """
    if snapshots.empty:
        return pd.DataFrame(columns=list(MARKET_COLUMNS), index=pd.Index([], name="match_id"))

    start = snapshots["match_id"].map(start_times)
    pre_match = snapshots[snapshots["captured_at"] < start]
    lines = select_opening_closing(pre_match)
    if lines.empty:
        return pd.DataFrame(columns=list(MARKET_COLUMNS), index=pd.Index([], name="match_id"))

    lines = lines.assign(
        open_p=_fair_prob_a(lines["open_odds_a"], lines["open_odds_b"], method),
        close_p=_fair_prob_a(lines["close_odds_a"], lines["close_odds_b"], method),
    )
    grouped = lines.groupby("match_id")
    out = pd.DataFrame(
        {
            "market_open_prob_a": grouped["open_p"].mean(),
            "market_close_prob_a": grouped["close_p"].mean(),
            "n_bookmakers": grouped["bookmaker"].nunique(),
        }
    )
    out.index.name = "match_id"
    return out
