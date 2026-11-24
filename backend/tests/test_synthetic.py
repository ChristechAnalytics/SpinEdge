"""Point-model probabilities and the synthetic generator (end to end)."""

import random
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy.orm import Session

from spinedge.ingest.importer import import_matches, import_odds
from spinedge.ingest.synthetic import SynthConfig, generate, simulate_set
from spinedge.scoring_model import match_win_prob, set_win_prob


def test_even_players_are_fifty_fifty() -> None:
    assert set_win_prob(0.5) == pytest.approx(0.5)
    assert match_win_prob(0.5, 5) == pytest.approx(0.5)


def test_probabilities_are_monotone_and_amplified() -> None:
    p = 0.55
    s = set_win_prob(p)
    assert p < s < match_win_prob(p, 5) < match_win_prob(p, 7)


def test_set_win_prob_matches_simulation() -> None:
    rng = random.Random(0)
    n = 20_000
    wins = sum(a > b for a, b in (simulate_set(0.53, rng) for _ in range(n)))
    assert wins / n == pytest.approx(set_win_prob(0.53), abs=0.015)


SMALL = SynthConfig(n_players=16, days=20, groups_per_day=2, seed=7)


def test_generator_is_deterministic(tmp_path: Path) -> None:
    r1 = generate(tmp_path / "a", SMALL)
    r2 = generate(tmp_path / "b", SMALL)
    assert r1.matches_csv.read_bytes() == r2.matches_csv.read_bytes()
    assert r1.odds_csv.read_bytes() == r2.odds_csv.read_bytes()


def test_synthetic_data_imports_without_rejects(tmp_path: Path, session: Session) -> None:
    result = generate(tmp_path, SMALL)
    m = import_matches(session, result.matches_csv)
    o = import_odds(session, result.odds_csv)
    assert m.rejects == [] and m.inserted == result.n_matches
    assert o.rejects == [] and o.inserted == result.n_odds


def test_closing_line_is_sharper_than_opening(tmp_path: Path) -> None:
    cfg = SynthConfig(n_players=40, days=60, seed=3)
    result = generate(tmp_path, cfg)
    odds = pd.read_csv(result.odds_csv)
    truth = pd.read_csv(result.truth_matches_csv).set_index("match_id")["true_prob_a"]

    def mean_abs_error(kind: str) -> float:
        sub = odds[odds["kind"] == kind]
        fair = (1 / sub["odds_a"]) / (1 / sub["odds_a"] + 1 / sub["odds_b"])
        return float((fair - sub["match_id"].map(truth)).abs().mean())

    assert mean_abs_error("closing") < mean_abs_error("opening")
