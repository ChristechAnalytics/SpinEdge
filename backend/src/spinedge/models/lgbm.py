"""LightGBM match model with time-based calibration.

Training on a window of past matches:

1. Sort by start time and split: the earliest ``1 - calibration_fraction`` of
   rows train the booster, the most recent rows are held out.
2. Predict the held-out rows and fit the calibrator on them.

With ``symmetric=True`` the booster also trains on mirrored rows (A and B
swapped) and predictions average both orientations, so
``P(A wins) + P(B wins) == 1`` exactly.

With ``boost_from_prior=True`` (default) every prediction starts from a prior
log-odds, the opening market when available, otherwise Elo, and the trees
only learn corrections to it. Trees are poor at rebuilding a smooth
probability from scratch, so this is both more accurate and easier to read:
the model shows where, and by how much, it disagrees with the prior.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from numpy.typing import NDArray

from spinedge.features.mirror import mirror_features
from spinedge.models.calibration import CalibrationMethod, Calibrator, make_calibrator

DEFAULT_PARAMS: dict[str, Any] = {
    "n_estimators": 200,
    "learning_rate": 0.02,
    "num_leaves": 7,
    "min_child_samples": 100,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "verbose": -1,
}


@dataclass(frozen=True)
class LGBMConfig:
    """Model settings."""

    params: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_PARAMS))
    calibration: CalibrationMethod = "platt"
    calibration_fraction: float = 0.2
    """Share of the most recent training rows held out to fit the calibrator."""
    symmetric: bool = True
    use_market: bool = True
    """Allow market-derived features (the opening line) as inputs."""
    boost_from_prior: bool = True
    """Start from the prior log-odds (opening market, else Elo) and learn corrections."""
    seed: int = 0


class LGBMModel:
    """Fit/predict wrapper around ``lightgbm.LGBMClassifier`` plus a calibrator."""

    def __init__(self, features: list[str], config: LGBMConfig | None = None) -> None:
        self.config = config or LGBMConfig()
        self.features = (
            features if self.config.use_market else [f for f in features if "market" not in f]
        )
        self._booster: lgb.LGBMClassifier | None = None
        self._calibrator: Calibrator | None = None

    def _prior_logit(self, X: pd.DataFrame) -> NDArray[np.float64]:
        """Prior log-odds per row: opening market if allowed and present, else Elo."""
        if not self.config.boost_from_prior:
            return np.zeros(len(X))
        prior = X["elo_prob_a"]
        if self.config.use_market and "market_open_prob_a" in X:
            prior = X["market_open_prob_a"].fillna(prior)
        p = np.clip(prior.to_numpy(dtype=float), 1e-4, 1 - 1e-4)
        return np.asarray(np.log(p / (1 - p)), dtype=float)

    def _prob_one_side(self, X: pd.DataFrame) -> NDArray[np.float64]:
        assert self._booster is not None, "call fit() first"
        raw = self._booster.predict(X[self.features], raw_score=True) + self._prior_logit(X)
        return np.asarray(1.0 / (1.0 + np.exp(-raw)), dtype=float)

    def _raw_predict(self, df: pd.DataFrame) -> NDArray[np.float64]:
        X = df[self._input_columns]
        p = self._prob_one_side(X)
        if self.config.symmetric:
            p = (p + 1.0 - self._prob_one_side(mirror_features(X))) / 2.0
        return p

    @property
    def _input_columns(self) -> list[str]:
        """Model features plus the columns the prior needs."""
        extra = [c for c in ("elo_prob_a", "market_open_prob_a") if c not in self.features]
        return self.features + extra

    def fit(self, train: pd.DataFrame) -> LGBMModel:
        """Fit on rows with a known ``a_won`` target, using ``start_time`` for the split."""
        rows = train[train["a_won"].notna()].sort_values("start_time", kind="stable")
        n_cal = int(len(rows) * self.config.calibration_fraction)
        if self.config.calibration == "none":
            n_cal = 0
        fit_rows, cal_rows = rows.iloc[: len(rows) - n_cal], rows.iloc[len(rows) - n_cal :]

        X, y = fit_rows[self._input_columns], fit_rows["a_won"].astype(int)
        if self.config.symmetric:
            X = pd.concat([X, mirror_features(X)], ignore_index=True)
            y = pd.concat([y, 1 - y], ignore_index=True)
        self._booster = lgb.LGBMClassifier(random_state=self.config.seed, **self.config.params)
        self._booster.fit(X[self.features], y, init_score=self._prior_logit(X))

        self._calibrator = make_calibrator(self.config.calibration, self.config.symmetric)
        if n_cal:
            self._calibrator.fit(self._raw_predict(cal_rows), cal_rows["a_won"].to_numpy())
        return self

    def predict_proba(self, df: pd.DataFrame) -> NDArray[np.float64]:
        """Calibrated probability that A wins, one value per row."""
        assert self._calibrator is not None, "call fit() first"
        return self._calibrator.predict(self._raw_predict(df))

    def feature_importance(self) -> pd.Series:
        """Total gain per feature, highest first."""
        assert self._booster is not None, "call fit() first"
        gain = self._booster.booster_.feature_importance(importance_type="gain")
        return pd.Series(gain, index=self.features).sort_values(ascending=False)
