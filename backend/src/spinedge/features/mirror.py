"""Swap the A and B perspective of a feature table.

Which player is listed as "A" is arbitrary. Mirroring lets a model train on
both orientations and average its predictions, so P(A beats B) and
P(B beats A) always add up to 1.
"""

from __future__ import annotations

import pandas as pd

PROBABILITY_COLUMNS = frozenset(
    {"elo_prob_a", "h2h_win_rate_a", "market_open_prob_a", "market_close_prob_a"}
)
"""Probabilities for A: mirrored as ``1 - p``."""


def mirror_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return the same matches seen from B's side.

    * ``x_a`` / ``x_b`` pairs are swapped,
    * ``*_diff`` columns are negated,
    * A-probabilities become ``1 - p``,
    * ``h2h_wins_a`` becomes ``h2h_matches - h2h_wins_a``,
    * the target ``a_won`` (if present) becomes ``1 - a_won``.

    Columns not covered by these rules (e.g. ``h2h_matches``) are symmetric
    and left unchanged.
    """
    out = df.copy()
    cols = set(df.columns)
    for col in df.columns:
        if col in PROBABILITY_COLUMNS or col == "a_won":
            out[col] = 1.0 - df[col]
        elif col.endswith("_diff"):
            out[col] = -df[col]
        elif col.endswith("_a") and (twin := col[:-2] + "_b") in cols:
            out[col], out[twin] = df[twin], df[col]
    if "h2h_wins_a" in cols and "h2h_matches" in cols:
        out["h2h_wins_a"] = df["h2h_matches"] - df["h2h_wins_a"]
    return out
