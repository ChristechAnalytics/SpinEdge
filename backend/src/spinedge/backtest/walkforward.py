"""Walk-forward (expanding window) validation.

The timeline is cut into consecutive test periods (monthly by default). For
each period, models are trained **only** on completed matches that started
before the period begins, then predict every match inside it. Random splits
are never used: they would let the model learn from the future.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from spinedge.features.builder import feature_columns
from spinedge.models.lgbm import LGBMConfig, LGBMModel

BASELINE_COLUMNS = {
    "elo": "elo_prob_a",
    "market_open": "market_open_prob_a",
    "market_close": "market_close_prob_a",
}
"""Baselines that need no training: name -> feature column."""


def _default_models() -> dict[str, LGBMConfig]:
    return {"lgbm": LGBMConfig(), "lgbm_no_market": LGBMConfig(use_market=False)}


@dataclass(frozen=True)
class Fold:
    """One walk-forward step: train on ``[.., test_start)``, test on ``[test_start, test_end)``."""

    number: int
    test_start: pd.Timestamp
    test_end: pd.Timestamp


@dataclass(frozen=True)
class WalkForwardConfig:
    """Validation settings."""

    min_train_days: int = 90
    """Days of history required before the first test period."""
    warmup_days: int = 30
    """Initial days excluded from training while ratings settle."""
    min_train_matches: int = 500
    """Test periods whose training set is smaller are skipped (a tiny training set
    gives near-certain probabilities and a meaningless score)."""
    period: str = "MS"
    """Pandas frequency for test-period boundaries (``MS`` = month start)."""
    models: dict[str, LGBMConfig] = field(default_factory=_default_models)


def make_folds(start_times: pd.Series, config: WalkForwardConfig) -> list[Fold]:
    """Consecutive test periods covering everything after the minimum training span."""
    first, last = start_times.min(), start_times.max()
    begin = (first + pd.Timedelta(days=config.min_train_days)).normalize()
    edges = list(pd.date_range(begin, last, freq=config.period))
    if not edges or edges[0] > begin:
        edges.insert(0, begin)
    edges.append(last + pd.Timedelta(seconds=1))
    return [
        Fold(i + 1, edges[i], edges[i + 1])
        for i in range(len(edges) - 1)
        if edges[i] < edges[i + 1]
    ]


def walk_forward(features: pd.DataFrame, config: WalkForwardConfig | None = None) -> pd.DataFrame:
    """Out-of-sample predictions for every match in the test periods.

    Args:
        features: Output of :func:`spinedge.features.build_features`.
        config: Validation settings and the models to train.

    Returns:
        DataFrame indexed by ``match_id`` with ``fold``, ``start_time``,
        ``status``, ``a_won``, ``p_<baseline>`` and ``p_<model>`` columns.
    """
    cfg = config or WalkForwardConfig()
    cols = feature_columns(features)
    warmup_end = features["start_time"].min() + pd.Timedelta(days=cfg.warmup_days)
    labelled = features[features["a_won"].notna() & (features["start_time"] >= warmup_end)]

    parts = []
    for fold in make_folds(features["start_time"], cfg):
        train = labelled[labelled["start_time"] < fold.test_start]
        test = features[
            (features["start_time"] >= fold.test_start) & (features["start_time"] < fold.test_end)
        ]
        if test.empty or len(train) < max(cfg.min_train_matches, 1):
            continue
        # The core guarantee of walk-forward validation.
        assert train["start_time"].max() < test["start_time"].min()

        out = pd.DataFrame(
            {
                "fold": fold.number,
                "start_time": test["start_time"],
                "status": test["status"],
                "a_won": test["a_won"],
            }
        )
        for name, col in BASELINE_COLUMNS.items():
            out[f"p_{name}"] = test[col]
        for name, model_cfg in cfg.models.items():
            model = LGBMModel(cols, model_cfg).fit(train)
            out[f"p_{name}"] = model.predict_proba(test)
        parts.append(out)

    if not parts:
        raise ValueError("Not enough history for a single walk-forward fold")
    return pd.concat(parts)
