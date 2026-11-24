"""Probability-quality metrics: log loss, Brier score, accuracy, calibration."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray

_EPS = 1e-6


def _arrays(p: ArrayLike, y: ArrayLike) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    return np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS), np.asarray(y, dtype=float)


def log_losses(p: ArrayLike, y: ArrayLike) -> NDArray[np.float64]:
    """Per-match log loss."""
    p_arr, y_arr = _arrays(p, y)
    return np.asarray(-(y_arr * np.log(p_arr) + (1 - y_arr) * np.log(1 - p_arr)), dtype=float)


def log_loss(p: ArrayLike, y: ArrayLike) -> float:
    """Mean log loss (lower is better; 0.693 = coin flip)."""
    return float(log_losses(p, y).mean())


def brier(p: ArrayLike, y: ArrayLike) -> float:
    """Mean squared error of the probability (lower is better; 0.25 = coin flip)."""
    p_arr, y_arr = _arrays(p, y)
    return float(((p_arr - y_arr) ** 2).mean())


def accuracy(p: ArrayLike, y: ArrayLike) -> float:
    """Share of matches where the favourite (p > 0.5) won."""
    p_arr, y_arr = _arrays(p, y)
    return float(((p_arr > 0.5) == (y_arr == 1)).mean())


def calibration_table(p: ArrayLike, y: ArrayLike, n_bins: int = 10) -> pd.DataFrame:
    """Reliability table with equal-width probability bins.

    Columns: ``bin_low, bin_high, mean_pred, observed, count``. Empty bins are dropped.
    """
    p_arr, y_arr = _arrays(p, y)
    edges = np.linspace(0, 1, n_bins + 1)
    idx = np.clip(np.digitize(p_arr, edges[1:-1]), 0, n_bins - 1)
    rows = []
    for b in range(n_bins):
        mask = idx == b
        if mask.any():
            rows.append(
                {
                    "bin_low": edges[b],
                    "bin_high": edges[b + 1],
                    "mean_pred": float(p_arr[mask].mean()),
                    "observed": float(y_arr[mask].mean()),
                    "count": int(mask.sum()),
                }
            )
    return pd.DataFrame(rows)


def expected_calibration_error(p: ArrayLike, y: ArrayLike, n_bins: int = 10) -> float:
    """Count-weighted mean gap between predicted and observed win rate."""
    table = calibration_table(p, y, n_bins)
    if table.empty:
        return math.nan
    gaps = (table["mean_pred"] - table["observed"]).abs()
    return float((gaps * table["count"]).sum() / table["count"].sum())


def summarize(p: ArrayLike, y: ArrayLike) -> dict[str, float]:
    """All headline metrics for one set of predictions."""
    p_arr, y_arr = _arrays(p, y)
    return {
        "n": float(len(p_arr)),
        "log_loss": log_loss(p_arr, y_arr),
        "brier": brier(p_arr, y_arr),
        "accuracy": accuracy(p_arr, y_arr),
        "ece": expected_calibration_error(p_arr, y_arr),
    }


def paired_log_loss_diff(p_model: ArrayLike, p_ref: ArrayLike, y: ArrayLike) -> dict[str, float]:
    """Mean per-match log-loss difference (model - reference) with a 95% interval.

    Negative means the model is better than the reference. Because both are
    scored on the same matches, the paired difference is much less noisy than
    comparing two overall log losses.
    """
    diff = log_losses(p_model, y) - log_losses(p_ref, y)
    n = len(diff)
    mean = float(diff.mean())
    se = float(diff.std(ddof=1) / math.sqrt(n)) if n > 1 else math.nan
    return {"mean": mean, "ci_low": mean - 1.96 * se, "ci_high": mean + 1.96 * se}
