"""Build the analyst's input from SpinEdge's own data.

Everything comes from tables the backend already holds: the leakage-free
feature row of the match, its odds snapshots and the model probability. A
decision time ``as_of`` caps the odds: no snapshot captured at or after it
(or after the start) is included, so the analyst sees what a bettor would
have seen at that moment.
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import pandas as pd

from spinedge.analyst.schemas import (
    MarketContext,
    MatchContext,
    OddsMove,
    PlayerContext,
    RecentMatch,
    WebResearch,
)
from spinedge.db.models import MatchStatus, OddsKind

RECENT_MATCHES = 10
H2H_MATCHES = 10

SMALL_SAMPLE_MATCHES = 15


def _num(value: Any, digits: int = 3) -> float | None:
    """Round a value for the prompt, mapping NaN/None to None."""
    if value is None:
        return None
    f = float(value)
    return None if math.isnan(f) else round(f, digits)


def _player(name: str, row: pd.Series, side: str) -> PlayerContext:
    return PlayerContext(
        name=name,
        elo=round(float(row[f"elo_{side}"]), 1),
        rated_matches=int(row[f"matches_{side}"]),
        form_last5=_num(row.get(f"form5_{side}")),
        form_last10=_num(row.get(f"form10_{side}")),
        form_last20=_num(row.get(f"form20_{side}")),
        set_win_pct_last20=_num(row.get(f"set_win_pct_{side}")),
        matches_today=int(row[f"today_matches_{side}"]),
        matches_last_24h=int(row[f"last24h_matches_{side}"]),
        rest_days=_num(row.get(f"rest_days_{side}"), 2),
    )


def _fair_a(odds_a: float, odds_b: float) -> float:
    inv_a, inv_b = 1 / odds_a, 1 / odds_b
    return inv_a / (inv_a + inv_b)


def market_context(snapshots: pd.DataFrame, start_time: datetime, as_of: datetime) -> MarketContext:
    """Opening vs latest margin-free odds per bookmaker, using only snapshots before ``as_of``.

    Args:
        snapshots: Odds snapshots of one match (``bookmaker, kind, odds_a, odds_b,
            captured_at``).
        start_time: Match start (naive UTC).
        as_of: Decision time (naive UTC). Capped at the start time.
    """
    cutoff = min(pd.Timestamp(as_of), pd.Timestamp(start_time))
    snaps = snapshots[snapshots["captured_at"] < cutoff]
    if snaps.empty:
        return MarketContext(available=False)

    moves = []
    for bookmaker, book in snaps.sort_values("captured_at").groupby("bookmaker"):
        labelled = book[book["kind"] == OddsKind.OPENING]
        opening = labelled.iloc[0] if not labelled.empty else book.iloc[0]
        latest = book.iloc[-1]
        open_p = _fair_a(opening["odds_a"], opening["odds_b"])
        latest_p = _fair_a(latest["odds_a"], latest["odds_b"])
        hours = (pd.Timestamp(start_time) - latest["captured_at"]).total_seconds() / 3600
        moves.append(
            OddsMove(
                bookmaker=str(bookmaker),
                opening_odds_a=float(opening["odds_a"]),
                opening_odds_b=float(opening["odds_b"]),
                opening_captured_at=f"{opening['captured_at']:%Y-%m-%dT%H:%MZ}",
                latest_odds_a=float(latest["odds_a"]),
                latest_odds_b=float(latest["odds_b"]),
                latest_captured_at=f"{latest['captured_at']:%Y-%m-%dT%H:%MZ}",
                opening_fair_prob_a=round(open_p, 3),
                latest_fair_prob_a=round(latest_p, 3),
                move_pp=round(100 * (latest_p - open_p), 1),
                hours_before_start_of_latest=round(hours, 2),
                margin_pct=round(100 * (1 / latest["odds_a"] + 1 / latest["odds_b"] - 1), 1),
            )
        )
    open_c = sum(m.opening_fair_prob_a for m in moves) / len(moves)
    latest_c = sum(m.latest_fair_prob_a for m in moves) / len(moves)
    return MarketContext(
        available=True,
        bookmakers=len(moves),
        consensus_opening_prob_a=round(open_c, 3),
        consensus_latest_prob_a=round(latest_c, 3),
        consensus_move_pp=round(100 * (latest_c - open_c), 1),
        moves=moves,
    )


def _data_gaps(
    ctx_a: PlayerContext,
    ctx_b: PlayerContext,
    h2h: int,
    m: MarketContext | None,
) -> list[str]:
    gaps = []
    if m is not None and not m.available:
        gaps.append("No bookmaker odds are available for this match.")
    elif m is not None and m.bookmakers == 1:
        gaps.append("Odds from only one bookmaker.")
    for p in (ctx_a, ctx_b):
        if p.rated_matches == 0:
            gaps.append(f"{p.name} has no rated matches yet (rating is the default).")
        elif p.rated_matches < SMALL_SAMPLE_MATCHES:
            gaps.append(f"{p.name} has only {p.rated_matches} rated matches.")
        if p.rest_days is None:
            gaps.append(f"No previous match on record for {p.name} (rest unknown).")
    if h2h == 0:
        gaps.append("The players have no head-to-head record in the data.")
    return gaps


def _recent_row(r: pd.Series, player_id: int, features: pd.DataFrame) -> RecentMatch:
    me_a = int(r["player_a_id"]) == player_id
    opp_side = "b" if me_a else "a"
    mine, theirs = (r["sets_a"], r["sets_b"]) if me_a else (r["sets_b"], r["sets_a"])
    rating = features[f"elo_{opp_side}"].get(r["match_id"], float("nan"))
    return RecentMatch(
        date_utc=f"{pd.Timestamp(r['start_time']):%Y-%m-%dT%H:%MZ}",
        opponent=str(r["player_b"] if me_a else r["player_a"]),
        opponent_rating=round(float(rating), 1) if not pd.isna(rating) else 1500.0,
        result="W" if int(r["winner_id"]) == player_id else "L",
        sets=None if pd.isna(mine) else f"{int(mine)}-{int(theirs)}",
    )


def match_history(
    matches: pd.DataFrame, features: pd.DataFrame, match: pd.Series
) -> tuple[list[RecentMatch], list[RecentMatch], list[RecentMatch]]:
    """Each player's last matches and the earlier meetings, all before this match.

    Args:
        matches: :func:`spinedge.db.queries.load_matches` rows.
        features: Feature table indexed by match id (for opponents' ratings then).
        match: The match being analysed.

    Returns:
        ``(recent_a, recent_b, head_to_head)``, newest first, from each player's side
        (head-to-head from player A's side). Only completed matches that started
        before this one are used.
    """
    start = pd.Timestamp(match["start_time"])
    done = matches[
        (matches["status"] == MatchStatus.COMPLETED)
        & (matches["start_time"] < start)
        & matches["winner_id"].notna()
    ].sort_values("start_time", ascending=False)
    a, b = int(match["player_a_id"]), int(match["player_b_id"])

    def involving(pid: int) -> pd.DataFrame:
        return done[(done["player_a_id"] == pid) | (done["player_b_id"] == pid)]

    def last(pid: int) -> list[RecentMatch]:
        rows = involving(pid).head(RECENT_MATCHES).iterrows()
        return [_recent_row(r, pid, features) for _, r in rows]

    recent_a, recent_b = last(a), last(b)
    meetings = involving(a)
    meetings = meetings[(meetings["player_a_id"] == b) | (meetings["player_b_id"] == b)]
    h2h = [_recent_row(r, a, features) for _, r in meetings.head(H2H_MATCHES).iterrows()]
    return recent_a, recent_b, h2h


def build_context(
    *,
    match: pd.Series,
    features: pd.Series,
    snapshots: pd.DataFrame,
    model_probability_a: float,
    as_of: datetime,
    notes: str | None = None,
    include_market: bool = True,
    history: tuple[list[RecentMatch], list[RecentMatch], list[RecentMatch]] | None = None,
    web_research: WebResearch | None = None,
) -> MatchContext:
    """Assemble the analyst input for one match.

    Args:
        match: Row of :func:`spinedge.db.queries.load_matches`.
        features: Row of :func:`spinedge.features.build_features` for the same match.
        snapshots: That match's odds snapshots (may be empty).
        model_probability_a: Calibrated model probability that A wins.
        as_of: Decision time (naive UTC); later odds are excluded.
        notes: Optional human-supplied context.
        include_market: False leaves bookmaker odds out entirely (fan preview prompts).
        history: Output of :func:`match_history` (prompts that use match history).
        web_research: Findings gathered before the match (prompts with web research).
    """
    start = pd.Timestamp(match["start_time"]).to_pydatetime()
    a = _player(str(match["player_a"]), features, "a")
    b = _player(str(match["player_b"]), features, "b")
    h2h_n = int(features["h2h_matches"])
    h2h_a = int(features["h2h_wins_a"])
    market = market_context(snapshots, start, as_of) if include_market else None
    return MatchContext(
        match_id=int(match["match_id"]),
        competition=str(match["competition"]),
        start_time_utc=f"{start:%Y-%m-%dT%H:%MZ}",
        as_of_utc=f"{min(pd.Timestamp(as_of), pd.Timestamp(start)):%Y-%m-%dT%H:%MZ}",
        best_of=int(match["best_of"]),
        player_a=a,
        player_b=b,
        head_to_head={"matches": h2h_n, "wins_a": h2h_a, "wins_b": h2h_n - h2h_a},
        model_probability_a=round(float(model_probability_a), 3),
        elo_probability_a=round(float(features["elo_prob_a"]), 3),
        market=market,
        data_gaps=_data_gaps(a, b, h2h_n, market),
        notes=notes.strip() if notes and notes.strip() else None,
        recent_matches_a=history[0] if history else None,
        recent_matches_b=history[1] if history else None,
        head_to_head_matches=history[2] if history else None,
        web_research=web_research,
    )
