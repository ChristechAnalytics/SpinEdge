"""Read helpers that return tidy pandas DataFrames for analysis."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from spinedge.db.models import Competition, Match, OddsSnapshot, Player
from spinedge.odds.lines import SNAPSHOT_COLUMNS, select_opening_closing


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
    return pd.read_sql(stmt, session.connection(), parse_dates=["start_time"])


def load_odds_snapshots(session: Session) -> pd.DataFrame:
    """Every stored odds snapshot.

    Columns: ``match_id, bookmaker, kind, odds_a, odds_b, captured_at``.
    """
    stmt = select(
        OddsSnapshot.match_id,
        OddsSnapshot.bookmaker,
        OddsSnapshot.kind,
        OddsSnapshot.odds_a,
        OddsSnapshot.odds_b,
        OddsSnapshot.captured_at,
    )
    df = pd.read_sql(stmt, session.connection(), parse_dates=["captured_at"])
    return df[list(SNAPSHOT_COLUMNS)]


def load_opening_closing_odds(session: Session) -> pd.DataFrame:
    """One row per (match, bookmaker) with opening and closing odds.

    See :func:`spinedge.odds.lines.select_opening_closing` for the rules.
    """
    return select_opening_closing(load_odds_snapshots(session))
