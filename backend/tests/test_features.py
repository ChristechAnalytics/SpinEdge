"""Feature values on a hand-built match sequence, plus market probabilities."""

import math
from datetime import datetime

import pandas as pd
import pytest

from spinedge.features import build_features, feature_columns, market_probabilities


def _m(
    match_id: int,
    when: str,
    a: int,
    b: int,
    winner: int | None,
    sets: tuple[int, int] | None = (3, 0),
    status: str = "completed",
) -> dict[str, object]:
    return {
        "match_id": match_id,
        "start_time": datetime.fromisoformat(when),
        "player_a_id": a,
        "player_b_id": b,
        "status": status,
        "winner_id": winner,
        "sets_a": None if sets is None else sets[0],
        "sets_b": None if sets is None else sets[1],
        "best_of": 5,
    }


@pytest.fixture
def sequence() -> pd.DataFrame:
    return pd.DataFrame(
        [
            _m(1, "2025-01-01T10:00", 1, 2, winner=1, sets=(3, 0)),
            _m(2, "2025-01-01T11:00", 1, 3, winner=3, sets=(1, 3)),
            _m(3, "2025-01-01T12:00", 2, 1, winner=1, sets=(2, 3)),
            _m(4, "2025-01-03T12:00", 1, 2, winner=None, sets=None, status="scheduled"),
        ]
    )


def test_first_match_has_no_history(sequence: pd.DataFrame) -> None:
    f = build_features(sequence).loc[1]
    assert f["elo_prob_a"] == 0.5
    assert math.isnan(f["form5_a"]) and math.isnan(f["rest_days_a"])
    assert f["h2h_matches"] == 0 and math.isnan(f["h2h_win_rate_a"])
    assert f["today_matches_a"] == 0


def test_features_mid_sequence(sequence: pd.DataFrame) -> None:
    f = build_features(sequence).loc[3]  # A = player 2, B = player 1
    assert f["form5_a"] == 0.0  # player 2 lost their only match
    assert f["form5_b"] == 0.5  # player 1: won, lost
    assert f["h2h_matches"] == 1 and f["h2h_wins_a"] == 0
    assert f["today_matches_a"] == 1 and f["today_matches_b"] == 2
    assert f["rest_days_b"] == pytest.approx(1 / 24)
    assert f["set_win_pct_b"] == pytest.approx(4 / 7)  # 3-0 then 1-3
    assert f["set_win_pct_a"] == 0.0
    assert f["elo_b"] != 1500  # player 1 has been rated
    assert f["a_won"] == 0.0


def test_features_for_upcoming_match(sequence: pd.DataFrame) -> None:
    f = build_features(sequence).loc[4]  # player 1 vs player 2, two days later
    assert f["h2h_matches"] == 2 and f["h2h_wins_a"] == 2
    assert f["form5_a"] == pytest.approx(2 / 3)
    assert f["today_matches_a"] == 0 and f["last24h_matches_a"] == 0
    assert f["rest_days_a"] == pytest.approx(2.0)
    assert math.isnan(f["a_won"])


def test_walkover_and_retirement_handling() -> None:
    df = pd.DataFrame(
        [
            _m(1, "2025-01-01T10:00", 1, 2, winner=1, sets=None, status="walkover"),
            _m(2, "2025-01-01T11:00", 1, 3, winner=3, sets=(1, 0), status="retired"),
            _m(3, "2025-01-01T12:00", 1, 2, winner=1),
        ]
    )
    f = build_features(df).loc[3]
    assert math.isnan(f["form5_a"])  # neither match is rated by default
    assert f["matches_a"] == 0 and f["elo_a"] == 1500
    assert f["today_matches_a"] == 1  # but the retirement was played (fatigue)
    assert f["h2h_matches"] == 0


def test_same_start_time_matches_do_not_see_each_other() -> None:
    # Bad data: player 1 listed in two matches at the same moment.
    df = pd.DataFrame(
        [
            _m(1, "2025-01-01T10:00", 1, 2, winner=1),
            _m(2, "2025-01-01T10:00", 1, 3, winner=1),
        ]
    )
    out = build_features(df)
    assert out.loc[2, "matches_a"] == 0 and out.loc[2, "today_matches_a"] == 0


def test_feature_columns_exclude_target_and_closing_line(sequence: pd.DataFrame) -> None:
    cols = feature_columns(build_features(sequence))
    assert "a_won" not in cols and "market_close_prob_a" not in cols
    assert "market_open_prob_a" in cols and "elo_prob_a" in cols
    assert "market_close_prob_a" in feature_columns(build_features(sequence), include_closing=True)


def _snap(match_id: int, book: str, kind: str, oa: float, ob: float, at: str) -> dict[str, object]:
    return {
        "match_id": match_id,
        "bookmaker": book,
        "kind": kind,
        "odds_a": oa,
        "odds_b": ob,
        "captured_at": datetime.fromisoformat(at),
    }


def test_market_probabilities_consensus_and_leak_guard() -> None:
    starts = pd.Series({1: datetime(2025, 1, 1, 10, 0)})
    snaps = pd.DataFrame(
        [
            _snap(1, "X", "opening", 1.90, 1.90, "2025-01-01T06:00"),
            _snap(1, "X", "closing", 1.50, 2.50, "2025-01-01T09:58"),
            _snap(1, "Y", "closing", 1.60, 2.30, "2025-01-01T09:59"),
            _snap(1, "Y", "intermediate", 1.01, 20.0, "2025-01-01T10:30"),  # in-play: ignored
        ]
    )
    out = market_probabilities(snaps, starts).loc[1]
    fair_x = (1 / 1.5) / (1 / 1.5 + 1 / 2.5)
    fair_y = (1 / 1.6) / (1 / 1.6 + 1 / 2.3)
    assert out["market_close_prob_a"] == pytest.approx((fair_x + fair_y) / 2)
    # Y has no opening label, so its earliest pre-match snapshot (its closing) is used.
    assert out["market_open_prob_a"] == pytest.approx((0.5 + fair_y) / 2)
    assert out["n_bookmakers"] == 2


def test_market_probabilities_with_shin() -> None:
    starts = pd.Series({1: datetime(2025, 1, 1, 10, 0)})
    snaps = pd.DataFrame([_snap(1, "X", "closing", 1.20, 4.50, "2025-01-01T09:00")])
    prop = market_probabilities(snaps, starts).loc[1, "market_close_prob_a"]
    shin = market_probabilities(snaps, starts, "shin").loc[1, "market_close_prob_a"]
    assert shin > prop  # Shin shades the longshot, so the favourite gets more
