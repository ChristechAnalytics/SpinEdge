"""Probability calibration: isotonic regression or Platt scaling.

Calibrators are fitted on held-out predictions (never the model's own
training rows). ``symmetric=True`` also fits on the mirrored pairs
``(1 - p, 1 - y)`` so the calibrated output stays consistent when A and B
are swapped.
"""

from __future__ import annotations

from typing import Literal, Protocol

import numpy as np
from numpy.typing import ArrayLike, NDArray
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

CalibrationMethod = Literal["isotonic", "platt", "none"]
_EPS = 1e-4


class Calibrator(Protocol):
    """Maps raw probabilities to calibrated probabilities."""

    def fit(self, p: ArrayLike, y: ArrayLike) -> Calibrator: ...
    def predict(self, p: ArrayLike) -> NDArray[np.float64]: ...


def _prepare(p: ArrayLike, y: ArrayLike, symmetric: bool) -> tuple[NDArray[np.float64], ...]:
    p_arr = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
    y_arr = np.asarray(y, dtype=float)
    if symmetric:
        p_arr = np.concatenate([p_arr, 1 - p_arr])
        y_arr = np.concatenate([y_arr, 1 - y_arr])
    return p_arr, y_arr


class IsotonicCalibrator:
    """Non-parametric monotone calibration. Needs a few thousand points to be stable."""

    def __init__(self, symmetric: bool = True) -> None:
        self.symmetric = symmetric
        self._model = IsotonicRegression(out_of_bounds="clip", y_min=_EPS, y_max=1 - _EPS)

    def fit(self, p: ArrayLike, y: ArrayLike) -> IsotonicCalibrator:
        p_arr, y_arr = _prepare(p, y, self.symmetric)
        self._model.fit(p_arr, y_arr)
        return self

    def predict(self, p: ArrayLike) -> NDArray[np.float64]:
        p_arr = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
        return np.asarray(self._model.predict(p_arr), dtype=float)


class PlattCalibrator:
    """Logistic regression on the logit of the raw probability (two parameters)."""

    def __init__(self, symmetric: bool = True) -> None:
        self.symmetric = symmetric
        self._model = LogisticRegression(C=1e6)

    @staticmethod
    def _logit(p: NDArray[np.float64]) -> NDArray[np.float64]:
        return np.log(p / (1 - p)).reshape(-1, 1)

    def fit(self, p: ArrayLike, y: ArrayLike) -> PlattCalibrator:
        p_arr, y_arr = _prepare(p, y, self.symmetric)
        self._model.fit(self._logit(p_arr), y_arr.astype(int))
        return self

    def predict(self, p: ArrayLike) -> NDArray[np.float64]:
        p_arr = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
        return np.asarray(self._model.predict_proba(self._logit(p_arr))[:, 1], dtype=float)


class IdentityCalibrator:
    """No calibration (useful as a comparison)."""

    def fit(self, p: ArrayLike, y: ArrayLike) -> IdentityCalibrator:
        return self

    def predict(self, p: ArrayLike) -> NDArray[np.float64]:
        return np.asarray(np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS), dtype=float)


def make_calibrator(method: CalibrationMethod, symmetric: bool = True) -> Calibrator:
    """Factory for a calibrator by name."""
    if method == "isotonic":
        return IsotonicCalibrator(symmetric)
    if method == "platt":
        return PlattCalibrator(symmetric)
    if method == "none":
        return IdentityCalibrator()
    raise ValueError(f"Unknown calibration method: {method!r}")
