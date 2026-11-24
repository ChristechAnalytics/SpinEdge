"""Metrics, walk-forward folds and the betting simulation."""

import itertools
import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from spinedge.backtest.betting import (
    BettingConfig,
    kelly_fraction,
    max_drawdown,
    price_table,
    simulate,
    summarize_bets,
)
from spinedge.backtest.metrics import (
    accuracy,
    brier,
    calibration_table,
    expected_calibration_error,
    log_loss,
    paired_log_loss_diff,
)
from spinedge.backtest.walkforward import WalkForwardConfig, make_folds, walk_forward

# --- metrics -------------------------------------------------------------------


def test_metric_values() -> None:
    p, y = [0.8, 0.3], [1, 0]
    assert log_loss(p, y) == pytest.approx(-(math.log(0.8) + math.log(0.7)) / 2)
    assert brier(p, y) == pytest.approx((0.04 + 0.09) / 2)
    assert accuracy(p, y) == 1.0
    assert log_loss([0.5], [1]) == pytest.approx(math.log(2))


def test_calibration_table_and_ece() -> None:
    p = np.array([0.15] * 10 + [0.85] * 10)
    y = np.array([0] * 9 + [1] + [1] * 8 + [0] * 2)
    table = calibration_table(p, y)
    assert list(table["count"]) == [10, 10]
    assert list(table["observed"]) == pytest.approx([0.1, 0.8])
    assert expected_calibration_error(p, y) == pytest.approx(0.05)


def test_paired_diff_sign() -> None:
    y = np.array([1, 0, 1, 1, 0] * 20)
    good = np.where(y == 1, 0.7, 0.3)
    diff = paired_log_loss_diff(good, np.full(len(y), 0.5), y)
    assert diff["mean"] < 0 and diff["ci_high"] < 0


# --- walk-forward ----------------------------------------------------------------


def test_folds_are_consecutive_monthly_periods() -> None:
    times = pd.Series(pd.date_range("2025-01-01", "2025-06-20", freq="6h"))
    folds = make_folds(times, WalkForwardConfig(min_train_days=60))
    assert folds[0].test_start == pd.Timestamp("2025-03-02")
    assert folds[1].test_start == pd.Timestamp("2025-04-01")
    for a, b in itertools.pairwise(folds):
        assert a.test_end == b.test_start
    assert folds[-1].test_end > times.max()


def _feature_frame(n_days: int = 150, per_day: int = 20, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    times = [
        datetime(2025, 1, 1) + timedelta(days=d, minutes=30 * i)
        for d in range(n_days)
        for i in range(per_day)
    ]
    n = len(times)
    elo_prob = rng.uniform(0.2, 0.8, n)
    y = (rng.uniform(size=n) < elo_prob).astype(float)
    return pd.DataFrame(
        {
            "start_time": pd.to_datetime(times),
            "status": "completed",
            "player_a_id": 1,
            "player_b_id": 2,
            "elo_prob_a": elo_prob,
            "elo_diff": 400 * np.log10(elo_prob / (1 - elo_prob)),
            "market_open_prob_a": elo_prob,
            "market_close_prob_a": elo_prob,
            "n_bookmakers": 1,
            "a_won": y,
        },
        index=pd.RangeIndex(n, name="match_id"),
    )


def test_walk_forward_trains_only_on_the_past(monkeypatch: pytest.MonkeyPatch) -> None:
    from spinedge.models import lgbm as lgbm_module

    seen: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    original_fit = lgbm_module.LGBMModel.fit

    def recording_fit(self: lgbm_module.LGBMModel, train: pd.DataFrame) -> lgbm_module.LGBMModel:
        seen.append((train["start_time"].min(), train["start_time"].max()))
        return original_fit(self, train)

    monkeypatch.setattr(lgbm_module.LGBMModel, "fit", recording_fit)
    features = _feature_frame()
    cfg = WalkForwardConfig(min_train_days=90, models={"lgbm": lgbm_module.LGBMConfig()})
    preds = walk_forward(features, cfg)

    folds = preds.groupby("fold")["start_time"].min()
    assert len(seen) == len(folds)
    for (_, train_max), test_min in zip(seen, folds, strict=True):
        assert train_max < test_min
    # Warm-up days are never used for training.
    assert min(t for t, _ in seen) >= features["start_time"].min() + pd.Timedelta(days=30)
    # Every test match is predicted exactly once.
    assert preds.index.is_unique
    assert {"p_lgbm", "p_elo", "p_market_close"} <= set(preds.columns)


# --- betting -----------------------------------------------------------------------


def test_kelly_fraction() -> None:
    assert kelly_fraction(0.6, 2.0) == pytest.approx(0.2)
    assert kelly_fraction(0.4, 2.0) == 0.0


def test_max_drawdown() -> None:
    assert max_drawdown(pd.Series([0, 5, 2, 8, 3, 4])) == 5
    assert max_drawdown(pd.Series(dtype=float)) == 0.0


def _bet_inputs(
    probs: list[float], outcomes: list[float], odds: list[tuple[float, float]]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    idx = pd.RangeIndex(len(probs), name="match_id")
    preds = pd.DataFrame(
        {
            "start_time": pd.date_range("2025-01-01", periods=len(probs), freq="h"),
            "status": "completed",
            "a_won": outcomes,
            "p_model": probs,
        },
        index=idx,
    )
    oa = [o[0] for o in odds]
    ob = [o[1] for o in odds]
    prices = pd.DataFrame(
        {
            "open_best_a": oa,
            "open_best_b": ob,
            "open_average_a": oa,
            "open_average_b": ob,
            "close_best_a": oa,
            "close_best_b": ob,
            "close_average_a": oa,
            "close_average_b": ob,
            "close_fair_a": [(1 / a) / (1 / a + 1 / b) for a, b in odds],
        },
        index=idx,
    )
    return preds, prices


def test_flat_bets_threshold_side_and_roi() -> None:
    preds, prices = _bet_inputs(
        probs=[0.60, 0.52, 0.30],
        outcomes=[1, 1, 0],
        odds=[(2.0, 1.9), (2.0, 1.9), (3.0, 1.3)],
    )
    bets = simulate(preds, prices, "p_model", BettingConfig(edge_threshold=0.05))
    # Match 0: edge A = 0.60 - 0.50 = 0.10 -> bet A, wins at 2.0.
    # Match 1: edge A = 0.02 < 0.05 -> no bet.
    # Match 2: edge B = 0.70 - 1/1.3 = -0.07, edge A = 0.30 - 0.33 -> no bet.
    assert list(bets.index) == [0]
    assert bets.loc[0, "side"] == "A" and bets.loc[0, "profit"] == pytest.approx(1.0)
    s = summarize_bets(bets)
    assert s["bets"] == 1 and s["roi"] == pytest.approx(1.0)


def test_picks_the_better_side() -> None:
    preds, prices = _bet_inputs([0.30], [0], [(2.5, 2.5)])
    bets = simulate(preds, prices, "p_model", BettingConfig(edge_threshold=0.01))
    assert bets.iloc[0]["side"] == "B"  # 0.70 vs 0.40 implied
    assert bets.iloc[0]["won"]


def test_kelly_stake_is_capped() -> None:
    preds, prices = _bet_inputs([0.9, 0.9], [0, 1], [(2.0, 2.0), (2.0, 2.0)])
    cfg = BettingConfig(staking="kelly", kelly_fraction=1.0, max_stake_fraction=0.05)
    bets = simulate(preds, prices, "p_model", cfg)
    # Full Kelly would be 80% of the bankroll; the cap holds it to 5%.
    assert bets.iloc[0]["stake"] == pytest.approx(5.0)
    assert bets.iloc[1]["stake"] == pytest.approx(0.05 * 95.0)  # bankroll after the loss
    assert summarize_bets(bets, cfg)["max_drawdown"] == pytest.approx(0.05)


def test_clv_measures_price_against_fair_close() -> None:
    preds, prices = _bet_inputs([0.6], [1], [(2.0, 2.0)])
    prices["close_fair_a"] = 0.55  # the line moved towards A after we bet
    bets = simulate(preds, prices, "p_model", BettingConfig(edge_threshold=0.0))
    assert bets.iloc[0]["clv"] == pytest.approx(2.0 * 0.55 - 1)


def test_non_completed_matches_and_odds_limits_are_skipped() -> None:
    preds, prices = _bet_inputs([0.9, 0.9], [1, 1], [(2.0, 2.0), (15.0, 1.05)])
    preds.loc[0, "status"] = "walkover"
    bets = simulate(preds, prices, "p_model", BettingConfig(edge_threshold=0.0, max_odds=10))
    assert bets.empty
    assert summarize_bets(bets)["bets"] == 0


def test_price_table_uses_best_and_average_prices() -> None:
    start = pd.Series({1: datetime(2025, 1, 1, 12)})
    snaps = pd.DataFrame(
        [
            (1, "X", "opening", 1.80, 2.00, datetime(2025, 1, 1, 6)),
            (1, "Y", "opening", 1.90, 1.90, datetime(2025, 1, 1, 6)),
            (1, "X", "closing", 1.70, 2.10, datetime(2025, 1, 1, 11)),
            (1, "Y", "closing", 1.75, 2.05, datetime(2025, 1, 1, 11)),
            (1, "Y", "closing", 9.00, 1.01, datetime(2025, 1, 1, 13)),  # after start: ignored
        ],
        columns=["match_id", "bookmaker", "kind", "odds_a", "odds_b", "captured_at"],
    )
    t = price_table(snaps, start).loc[1]
    assert (t["open_best_a"], t["open_best_b"]) == (1.90, 2.00)
    assert t["open_average_a"] == pytest.approx(1.85)
    assert t["close_best_a"] == 1.75
    assert 0.5 < t["close_fair_a"] < 0.6
