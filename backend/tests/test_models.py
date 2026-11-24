"""Mirroring, calibration and the LightGBM model."""

import numpy as np
import pandas as pd
import pytest

from spinedge.features.mirror import mirror_features
from spinedge.models import LGBMConfig, LGBMModel, make_calibrator


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "elo_a": [1600.0, 1450.0],
            "elo_b": [1500.0, 1550.0],
            "elo_diff": [100.0, -100.0],
            "elo_prob_a": [0.64, 0.36],
            "h2h_matches": [3, 0],
            "h2h_wins_a": [2, 0],
            "h2h_win_rate_a": [2 / 3, np.nan],
            "market_open_prob_a": [0.6, np.nan],
            "today_matches_a": [1, 0],
            "today_matches_b": [2, 1],
            "a_won": [1.0, 0.0],
        }
    )


def test_mirror_swaps_perspective() -> None:
    m = mirror_features(_frame()).iloc[0]
    assert (m["elo_a"], m["elo_b"], m["elo_diff"]) == (1500.0, 1600.0, -100.0)
    assert m["elo_prob_a"] == pytest.approx(0.36)
    assert m["h2h_wins_a"] == 1 and m["h2h_matches"] == 3
    assert m["h2h_win_rate_a"] == pytest.approx(1 / 3)
    assert m["market_open_prob_a"] == pytest.approx(0.4)
    assert (m["today_matches_a"], m["today_matches_b"]) == (2, 1)
    assert m["a_won"] == 0.0


def test_mirror_twice_is_identity() -> None:
    df = _frame()
    pd.testing.assert_frame_equal(mirror_features(mirror_features(df)), df)


@pytest.mark.parametrize("method", ["platt", "isotonic"])
def test_calibrators_fix_overconfidence(method: str) -> None:
    rng = np.random.default_rng(0)
    true_p = rng.uniform(0.2, 0.8, 20_000)
    y = (rng.uniform(size=true_p.size) < true_p).astype(float)
    logit = np.log(true_p / (1 - true_p))
    overconfident = 1 / (1 + np.exp(-2.5 * logit))

    cal = make_calibrator(method).fit(overconfident, y)  # type: ignore[arg-type]
    fixed = cal.predict(overconfident)
    assert np.abs(fixed - true_p).mean() < np.abs(overconfident - true_p).mean() / 2


def test_symmetric_calibration() -> None:
    rng = np.random.default_rng(1)
    p = rng.uniform(0.05, 0.95, 5_000)
    y = (rng.uniform(size=p.size) < p).astype(float)
    cal = make_calibrator("platt").fit(p, y)
    grid = np.linspace(0.1, 0.9, 9)
    assert cal.predict(grid) + cal.predict(1 - grid) == pytest.approx(np.ones(9), abs=1e-6)


def test_unknown_calibrator() -> None:
    with pytest.raises(ValueError):
        make_calibrator("magic")  # type: ignore[arg-type]


def _synthetic_training(n: int = 4_000, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    diff = rng.normal(0, 150, n)
    elo_prob = 1 / (1 + 10 ** (-diff / 400))
    fatigue_a, fatigue_b = rng.integers(0, 4, n), rng.integers(0, 4, n)
    true_logit = np.log(elo_prob / (1 - elo_prob)) - 0.3 * (fatigue_a - fatigue_b)
    y = (rng.uniform(size=n) < 1 / (1 + np.exp(-true_logit))).astype(float)
    return pd.DataFrame(
        {
            "start_time": pd.date_range("2025-01-01", periods=n, freq="h"),
            "elo_diff": diff,
            "elo_prob_a": elo_prob,
            "today_matches_a": fatigue_a,
            "today_matches_b": fatigue_b,
            "market_open_prob_a": np.nan,
            "a_won": y,
        }
    )


FEATURES = ["elo_diff", "elo_prob_a", "today_matches_a", "today_matches_b", "market_open_prob_a"]


def test_lgbm_predictions_are_symmetric() -> None:
    train = _synthetic_training()
    model = LGBMModel(FEATURES).fit(train)
    test = train.tail(200)
    p = model.predict_proba(test)
    p_mirror = model.predict_proba(mirror_features(test))
    assert p + p_mirror == pytest.approx(np.ones(len(test)), abs=1e-6)


def test_lgbm_learns_fatigue_on_top_of_elo() -> None:
    from spinedge.backtest.metrics import log_loss

    data = _synthetic_training(8_000)
    train, test = data.iloc[:6_000], data.iloc[6_000:]
    model = LGBMModel(FEATURES).fit(train)
    assert log_loss(model.predict_proba(test), test["a_won"]) < log_loss(
        test["elo_prob_a"], test["a_won"]
    )
    tired = test.assign(today_matches_a=3, today_matches_b=0)
    fresh = test.assign(today_matches_a=0, today_matches_b=3)
    assert model.predict_proba(tired).mean() < model.predict_proba(fresh).mean()


def test_no_market_model_drops_market_features() -> None:
    model = LGBMModel(FEATURES, LGBMConfig(use_market=False))
    assert "market_open_prob_a" not in model.features
