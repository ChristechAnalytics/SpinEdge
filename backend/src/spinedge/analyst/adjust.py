"""Turning an analysis into the displayed probability, and testing whether that helps.

The displayed probability always starts from the statistical model. The
analyst's suggested adjustment is applied only when the ``llm_adjustment``
setting is ``"on"``, and that setting should only be switched on after
:func:`evaluate_adjustment` shows the adjusted probabilities improve both log
loss and calibration in a backtest.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from spinedge.analyst.schemas import AnalystView
from spinedge.backtest.metrics import (
    brier,
    expected_calibration_error,
    log_loss,
    paired_log_loss_diff,
)

PROB_FLOOR, PROB_CEIL = 0.01, 0.99


def adjusted_probability(p_model: float, view: AnalystView | None) -> float:
    """Model probability plus the suggested adjustment (if any), kept inside [1%, 99%]."""
    if view is None or view.suggested_adjustment is None:
        return p_model
    return float(np.clip(p_model + view.suggested_adjustment.points / 100, PROB_FLOOR, PROB_CEIL))


def final_probability(p_model: float, view: AnalystView | None, *, enabled: bool) -> float:
    """The probability to display: the model's, adjusted only when the toggle is on."""
    return adjusted_probability(p_model, view) if enabled else p_model


@dataclass(frozen=True)
class AdjustmentEvaluation:
    """Model-only vs model+analyst on the same matches."""

    n: int
    n_adjusted: int
    mean_abs_adjustment_pp: float
    log_loss_model: float
    log_loss_adjusted: float
    brier_model: float
    brier_adjusted: float
    ece_model: float
    ece_adjusted: float
    diff_mean: float
    diff_ci_low: float
    diff_ci_high: float

    @property
    def improves(self) -> bool:
        """True only if log loss is better beyond noise *and* calibration is not worse."""
        return self.n_adjusted > 0 and self.diff_ci_high < 0 and self.ece_adjusted <= self.ece_model

    def verdict(self) -> str:
        """One-sentence recommendation for the toggle."""
        if self.n_adjusted == 0:
            return (
                "The analyst suggested no adjustments, so there is nothing to apply. Keep it off."
            )
        if self.improves:
            return (
                "The adjustment improved log loss (95% CI excludes zero) without hurting "
                "calibration. Turning it on is supported by this sample."
            )
        return (
            "The adjustment did not clearly improve log loss and calibration. "
            "Keep SPINEDGE_LLM_ADJUSTMENT=off."
        )


def evaluate_adjustment(frame: pd.DataFrame) -> AdjustmentEvaluation:
    """Compare model-only and adjusted probabilities.

    Args:
        frame: One row per analysed, completed match with ``p_model``,
            ``adjustment_pp`` (0 when none was suggested) and ``a_won``.
    """
    y = frame["a_won"].to_numpy(dtype=float)
    p = frame["p_model"].to_numpy(dtype=float)
    adj = frame["adjustment_pp"].fillna(0).to_numpy(dtype=float)
    p_adj = np.clip(p + adj / 100, PROB_FLOOR, PROB_CEIL)
    diff = paired_log_loss_diff(p_adj, p, y)
    nonzero = adj != 0
    return AdjustmentEvaluation(
        n=len(frame),
        n_adjusted=int(nonzero.sum()),
        mean_abs_adjustment_pp=float(np.abs(adj[nonzero]).mean()) if nonzero.any() else 0.0,
        log_loss_model=log_loss(p, y),
        log_loss_adjusted=log_loss(p_adj, y),
        brier_model=brier(p, y),
        brier_adjusted=brier(p_adj, y),
        ece_model=expected_calibration_error(p, y),
        ece_adjusted=expected_calibration_error(p_adj, y),
        diff_mean=diff["mean"],
        diff_ci_low=diff["ci_low"],
        diff_ci_high=diff["ci_high"],
    )
