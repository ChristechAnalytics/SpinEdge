# SpinEdge backtest report

Generated 2026-11-24 12:05 UTC.

> **Real data:** Setka Cup men, 10 June – 8 July 2022 (7,846 matches, 565 players) from the CC0 Kaggle dataset by Medaxone. The dataset has no odds, so Elo is the benchmark and there is no betting simulation. Start times are assumed to be Kyiv time.

## Summary

- Walk-forward validation: 4 test periods, 6,131 completed test matches from 2022-06-16 to 2022-07-08 (out of 7,846 matches in the database).
- **The model beats the Elo baseline** on log loss by 0.0123 per match (95% CI 0.0080 to 0.0166).
- Calibration error (ECE) of the model: 0.009 vs 0.051 for the Elo baseline.
- **This dataset has no odds**, so there is no market comparison and no betting simulation. Elo is the benchmark instead.

## Probability quality

Scored on completed test matches. Lower log loss and Brier are better; ECE is the average calibration gap. The benchmark is the **Elo baseline**.

| Model | Log loss | Brier | Accuracy | ECE | vs Elo baseline | 95% CI |
|---|---|---|---|---|---|---|
| LightGBM (Platt) | 0.6713 | 0.2395 | 58.8% | 0.0093 | -0.0123 | -0.0166 to -0.0080 |
| LightGBM (isotonic) | 0.6836 | 0.2412 | 58.5% | 0.0184 | +0.0000 | -0.0081 to +0.0082 |
| Elo only | 0.6836 | 0.2451 | 56.5% | 0.0507 | +0.0000 | +0.0000 to +0.0000 |

“vs Elo baseline” is the paired per-match log-loss difference (negative = better than the Elo baseline).

### Calibration

![Calibration](calibration.png)

| Predicted range | Matches | Mean predicted | Observed |
|---|---|---|---|
| 0.0–0.1 | 6 | 0.064 | 0.167 |
| 0.1–0.2 | 29 | 0.158 | 0.103 |
| 0.2–0.3 | 177 | 0.264 | 0.249 |
| 0.3–0.4 | 866 | 0.360 | 0.374 |
| 0.4–0.5 | 2,045 | 0.453 | 0.447 |
| 0.5–0.6 | 2,009 | 0.546 | 0.553 |
| 0.6–0.7 | 794 | 0.639 | 0.634 |
| 0.7–0.8 | 159 | 0.736 | 0.692 |
| 0.8–0.9 | 39 | 0.843 | 0.821 |
| 0.9–1.0 | 7 | 0.936 | 1.000 |

Calibration table for LightGBM (Platt).

### By test period

![Log loss by period](log_loss_by_period.png)

| Period starting | Matches | Model | Elo baseline | Difference |
|---|---|---|---|---|
| 2022-06-16 | 1,069 | 0.6694 | 0.6804 | -0.0110 |
| 2022-06-20 | 1,980 | 0.6765 | 0.6882 | -0.0117 |
| 2022-06-27 | 1,746 | 0.6683 | 0.6765 | -0.0082 |
| 2022-07-04 | 1,336 | 0.6690 | 0.6886 | -0.0196 |

## What drives the model

Top features by total gain (one model fitted on all labelled matches; for illustration only, not used in the walk-forward scores):

| Feature | Share of gain |
|---|---|
| `elo_diff` | 20.5% |
| `h2h_win_rate_a` | 17.2% |
| `set_win_pct_diff` | 14.3% |
| `elo_prob_a` | 6.3% |
| `form20_diff` | 5.1% |
| `set_win_pct_b` | 3.8% |
| `elo_b` | 3.6% |
| `elo_a` | 3.4% |
| `set_win_pct_a` | 3.2% |
| `matches_b` | 2.8% |

## Method

- Features use only information available before each match starts (see `tests/test_leakage.py`). The closing line is never a model input.
- Walk-forward: each test period is predicted by models trained only on earlier completed matches. No random splits.
- LightGBM starts from the opening-market log-odds (Elo when there are no odds) and learns corrections. It trains on both A/B orientations, and is calibrated on the most recent 20% of each training window.
- ROI intervals assume independent bets. They are a rough guide, not a guarantee.

## Responsible gambling

These are probabilities, not certainties. Past simulated returns don't predict future results. Betting involves financial risk. Never stake more than you can afford to lose.
