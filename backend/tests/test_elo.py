"""Elo expected scores and updates."""

from pathlib import Path

import pandas as pd
import pytest

from spinedge.ingest.synthetic import SynthConfig, generate
from spinedge.ratings import Elo, EloConfig, MatchResult, expected_score
from spinedge.ratings.elo import margin_multiplier

FLAT = EloConfig(k=32, k_provisional=32)  # no provisional boost: easier arithmetic


def test_expected_score_basics() -> None:
    assert expected_score(1500, 1500) == 0.5
    assert expected_score(1900, 1500) == pytest.approx(10 / 11)
    assert expected_score(1600, 1500) + expected_score(1500, 1600) == pytest.approx(1.0)


def test_unseen_players_get_initial_rating() -> None:
    elo = Elo()
    assert elo.rating(99) == 1500
    assert elo.predict(1, 2) == 0.5


def test_equal_players_update_by_half_k() -> None:
    elo = Elo(FLAT)
    elo.update(1, 2, MatchResult(a_won=True))
    assert elo.rating(1) == pytest.approx(1516)
    assert elo.rating(2) == pytest.approx(1484)


def test_update_is_zero_sum_with_equal_k() -> None:
    elo = Elo(FLAT)
    for a_won in (True, False, True, True):
        elo.update(1, 2, MatchResult(a_won=a_won))
    assert elo.rating(1) + elo.rating(2) == pytest.approx(3000)


def test_upset_moves_ratings_more() -> None:
    fav_wins, upset = Elo(FLAT), Elo(FLAT)
    for e in (fav_wins, upset):
        e._ratings.update({1: 1700, 2: 1500})
    fav_wins.update(1, 2, MatchResult(a_won=True))
    upset.update(1, 2, MatchResult(a_won=False))
    assert abs(upset.rating(1) - 1700) > abs(fav_wins.rating(1) - 1700)


def test_provisional_k_then_regular_k() -> None:
    elo = Elo(EloConfig(k=20, k_provisional=40, provisional_matches=2))
    assert elo.k_factor(1) == 40
    elo.update(1, 2, MatchResult(a_won=True))
    elo.update(1, 2, MatchResult(a_won=True))
    assert elo.matches_played(1) == 2
    assert elo.k_factor(1) == 20


def test_margin_multiplier_ordering() -> None:
    m30 = margin_multiplier(3, 0, 5, 0.5)
    m31 = margin_multiplier(3, 1, 5, 0.5)
    m32 = margin_multiplier(2, 3, 5, 0.5)
    assert m30 > m31 > m32
    assert (m30, m31, m32) == pytest.approx((1.25, 1.0, 0.75))
    assert margin_multiplier(1, 0, 1, 0.5) == 1.0


def test_margin_weight_scales_update() -> None:
    plain, mov = Elo(FLAT), Elo(EloConfig(k=32, k_provisional=32, margin_weight=0.5))
    result = MatchResult(a_won=True, sets_a=3, sets_b=0, best_of=5)
    plain.update(1, 2, result)
    mov.update(1, 2, result)
    assert mov.rating(1) - 1500 == pytest.approx(1.25 * (plain.rating(1) - 1500))


def test_elo_recovers_true_skill_on_synthetic_data(tmp_path: Path) -> None:
    result = generate(tmp_path, SynthConfig(n_players=30, days=120, groups_per_day=4, seed=5))
    matches = pd.read_csv(result.matches_csv)
    truth = pd.read_csv(result.truth_players_csv).set_index("player_id")["final_skill"]
    pid = {ext: i for i, ext in enumerate(truth.index)}

    elo = Elo()
    for row in matches[matches["status"] == "completed"].itertuples():
        a, b = pid[row.player_a_id], pid[row.player_b_id]
        elo.update(a, b, MatchResult(a_won=row.winner == "A"))

    ratings = pd.Series({ext: elo.rating(i) for ext, i in pid.items()})
    rank_corr = ratings.rank().corr(truth.rank())  # Spearman without scipy
    assert rank_corr > 0.8
