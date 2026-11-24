"""Read helpers that return tidy pandas DataFrames for analysis."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from spinedge.db.models import Competition, Match, OddsKind, OddsSnapshot, Player


def load_matches(session: Session) -> pd.DataFrame:
    """All matches in chronological order (ties broken by id) with names attached."""
    pa, pb = aliased(Player), aliased(Player)
    stmt = (
        select(
            Match.id.label("match_id"),
            Match.external_id,
            Match.start_time,
            Competition.name.label("competition"),
            Match.player_a_id,
            pa.name.label("player_a"),
            Match.player_b_id,
            pb.name.label("player_b"),
            Match.best_of,
            Match.status,
            Match.winner_id,
            Match.sets_a,
            Match.sets_b,
        )
        .join(Competition, Match.competition_id == Competition.id)
        .join(pa, Match.player_a_id == pa.id)
        .join(pb, Match.player_b_id == pb.id)
        .order_by(Match.start_time, Match.id)
    )
    return pd.DataFrame(session.execute(stmt).mappings().all())


def load_opening_closing_odds(session: Session) -> pd.DataFrame:
    """One row per (match, bookmaker) with opening and closing odds.

    Explicitly labelled ``opening`` / ``closing`` snapshots win. Otherwise the
    earliest snapshot is the opening line and the latest is the closing line.
    Only pre-match snapshots exist in the database (the importer enforces it).

    Columns: ``match_id, bookmaker, open_odds_a, open_odds_b, open_at,
    close_odds_a, close_odds_b, close_at``.
    """
    stmt = select(
        OddsSnapshot.match_id,
        OddsSnapshot.bookmaker,
        OddsSnapshot.kind,
        OddsSnapshot.odds_a,
        OddsSnapshot.odds_b,
        OddsSnapshot.captured_at,
    )
    snaps = pd.DataFrame(session.execute(stmt).mappings().all())
    columns = [
        "match_id", "bookmaker",
        "open_odds_a", "open_odds_b", "open_at",
        "close_odds_a", "close_odds_b", "close_at",
    ]  # fmt: skip
    if snaps.empty:
        return pd.DataFrame(columns=columns)

    keys = ["match_id", "bookmaker"]
    # Sort so the preferred snapshot comes first for each role.
    snaps["is_open"] = snaps["kind"] == OddsKind.OPENING
    snaps["is_close"] = snaps["kind"] == OddsKind.CLOSING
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
    return opening.merge(closing, on=keys)[columns]
