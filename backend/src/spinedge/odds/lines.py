"""Turning raw odds snapshots into opening and closing lines."""

from __future__ import annotations

import pandas as pd

from spinedge.db.models import OddsKind

SNAPSHOT_COLUMNS = ("match_id", "bookmaker", "kind", "odds_a", "odds_b", "captured_at")
LINE_COLUMNS = (
    "match_id", "bookmaker",
    "open_odds_a", "open_odds_b", "open_at",
    "close_odds_a", "close_odds_b", "close_at",
)  # fmt: skip


def select_opening_closing(snaps: pd.DataFrame) -> pd.DataFrame:
    """One row per (match, bookmaker) with its opening and closing odds.

    Snapshots explicitly labelled ``opening`` / ``closing`` win. Otherwise the
    earliest snapshot is the opening line and the latest is the closing line.

    Args:
        snaps: DataFrame with :data:`SNAPSHOT_COLUMNS`. Callers are responsible
            for filtering out anything captured after the match start.

    Returns:
        DataFrame with :data:`LINE_COLUMNS`.
    """
    if snaps.empty:
        return pd.DataFrame(columns=list(LINE_COLUMNS))

    keys = ["match_id", "bookmaker"]
    snaps = snaps.assign(
        is_open=snaps["kind"] == OddsKind.OPENING,
        is_close=snaps["kind"] == OddsKind.CLOSING,
    )
    # Sort so the preferred snapshot for each role comes first in its group.
    opening = (
        snaps.sort_values(["is_open", "captured_at"], ascending=[False, True])
        .groupby(keys, as_index=False)
        .first()[[*keys, "odds_a", "odds_b", "captured_at"]]
        .rename(
            columns={"odds_a": "open_odds_a", "odds_b": "open_odds_b", "captured_at": "open_at"}
        )
    )
    closing = (
        snaps.sort_values(["is_close", "captured_at"], ascending=[False, False])
        .groupby(keys, as_index=False)
        .first()[[*keys, "odds_a", "odds_b", "captured_at"]]
        .rename(
            columns={"odds_a": "close_odds_a", "odds_b": "close_odds_b", "captured_at": "close_at"}
        )
    )
    return opening.merge(closing, on=keys)[list(LINE_COLUMNS)]
