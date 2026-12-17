# SpinEdge backtest report

Generated 2026-12-17 09:57 UTC.

## Summary

- Walk-forward validation: 65 test periods, 100,055 completed test matches from 2021-06-19 to 2026-12-13 (out of 100,291 matches in the database).
- **The model beats the Elo baseline** on log loss by 0.0350 per match (95% CI 0.0329 to 0.0371).
- Calibration error (ECE) of the model: 0.021 vs 0.067 for the Elo baseline.
- **This dataset has no odds**, so there is no market comparison and no betting simulation. Elo is the benchmark instead.

## Probability quality

Scored on completed test matches. Lower log loss and Brier are better; ECE is the average calibration gap. The benchmark is the **Elo baseline**.

| Model | Log loss | Brier | Accuracy | ECE | vs Elo baseline | 95% CI |
|---|---|---|---|---|---|---|
| LightGBM (Platt) | 0.5143 | 0.1700 | 74.5% | 0.0209 | -0.0350 | -0.0371 to -0.0329 |
| LightGBM (isotonic) | 0.5120 | 0.1700 | 74.3% | 0.0208 | -0.0373 | -0.0389 to -0.0356 |
| Elo only | 0.5493 | 0.1853 | 71.9% | 0.0667 | +0.0000 | +0.0000 to +0.0000 |

“vs Elo baseline” is the paired per-match log-loss difference (negative = better than the Elo baseline).

### Calibration

![Calibration](calibration.png)

| Predicted range | Matches | Mean predicted | Observed |
|---|---|---|---|
| 0.0–0.1 | 2,854 | 0.063 | 0.096 |
| 0.1–0.2 | 6,170 | 0.153 | 0.183 |
| 0.2–0.3 | 7,095 | 0.251 | 0.268 |
| 0.3–0.4 | 7,956 | 0.352 | 0.392 |
| 0.4–0.5 | 9,541 | 0.454 | 0.481 |
| 0.5–0.6 | 11,790 | 0.544 | 0.582 |
| 0.6–0.7 | 10,978 | 0.651 | 0.677 |
| 0.7–0.8 | 12,651 | 0.751 | 0.767 |
| 0.8–0.9 | 15,522 | 0.851 | 0.859 |
| 0.9–1.0 | 15,498 | 0.944 | 0.947 |

Calibration table for LightGBM (Platt).

### By test period

![Log loss by period](log_loss_by_period.png)

| Period starting | Matches | Model | Elo baseline | Difference |
|---|---|---|---|---|
| 2021-06-19 | 2 | 0.6931 | 0.7289 | -0.0357 |
| 2021-08-15 | 149 | 3.8529 | 0.6927 | +3.1602 |
| 2021-09-04 | 1,349 | 0.6874 | 0.6319 | +0.0555 |
| 2021-10-01 | 1,286 | 0.5851 | 0.6203 | -0.0351 |
| 2021-11-01 | 1,155 | 0.5899 | 0.6090 | -0.0190 |
| 2021-12-03 | 187 | 0.6860 | 0.6903 | -0.0044 |
| 2022-01-12 | 145 | 0.7250 | 0.7082 | +0.0168 |
| 2022-02-05 | 1,206 | 0.5960 | 0.6080 | -0.0120 |
| 2022-03-01 | 1,516 | 0.5837 | 0.6126 | -0.0289 |
| 2022-04-27 | 586 | 0.5721 | 0.5939 | -0.0219 |
| 2022-05-05 | 1,772 | 0.5202 | 0.5646 | -0.0444 |
| 2022-06-03 | 1,025 | 0.6170 | 0.6303 | -0.0133 |
| 2022-07-11 | 221 | 0.6391 | 0.6584 | -0.0193 |
| 2022-08-01 | 1,491 | 0.5431 | 0.5882 | -0.0452 |
| 2022-09-01 | 1,738 | 0.5360 | 0.5905 | -0.0545 |
| 2022-10-02 | 909 | 0.5082 | 0.5659 | -0.0577 |
| 2022-11-01 | 2,340 | 0.4929 | 0.5371 | -0.0442 |
| 2022-12-08 | 115 | 0.5533 | 0.5947 | -0.0414 |
| 2023-01-10 | 983 | 0.5281 | 0.5657 | -0.0375 |
| 2023-02-01 | 471 | 0.6354 | 0.6211 | +0.0142 |
| 2023-03-01 | 1,945 | 0.5146 | 0.5574 | -0.0428 |
| 2023-04-01 | 1,848 | 0.4900 | 0.5155 | -0.0255 |
| 2023-05-04 | 2,180 | 0.4938 | 0.5337 | -0.0399 |
| 2023-06-08 | 949 | 0.5247 | 0.5553 | -0.0306 |
| 2023-07-01 | 532 | 0.5463 | 0.5884 | -0.0421 |
| 2023-08-01 | 2,230 | 0.5191 | 0.5533 | -0.0342 |
| 2023-09-01 | 2,359 | 0.4651 | 0.5284 | -0.0632 |
| 2023-10-01 | 2,641 | 0.5118 | 0.5656 | -0.0538 |
| 2023-11-01 | 1,927 | 0.5305 | 0.5530 | -0.0224 |
| 2023-12-01 | 161 | 0.6534 | 0.6476 | +0.0058 |
| 2024-01-03 | 1,257 | 0.5319 | 0.5627 | -0.0308 |
| 2024-02-01 | 1,093 | 0.4711 | 0.5321 | -0.0610 |
| 2024-03-01 | 1,265 | 0.5170 | 0.5577 | -0.0407 |
| 2024-04-01 | 2,318 | 0.5074 | 0.5416 | -0.0342 |
| 2024-05-01 | 2,614 | 0.4962 | 0.5276 | -0.0315 |
| 2024-06-01 | 1,590 | 0.4680 | 0.5092 | -0.0412 |
| 2024-07-01 | 1,647 | 0.4696 | 0.5284 | -0.0588 |
| 2024-08-21 | 964 | 0.4637 | 0.5039 | -0.0402 |
| 2024-09-01 | 2,501 | 0.4773 | 0.5366 | -0.0593 |
| 2024-10-01 | 1,888 | 0.4855 | 0.5513 | -0.0658 |
| 2024-11-01 | 2,889 | 0.4903 | 0.5379 | -0.0476 |
| 2025-01-02 | 1,578 | 0.4831 | 0.5182 | -0.0350 |
| 2025-02-01 | 1,248 | 0.5679 | 0.5845 | -0.0166 |
| 2025-03-01 | 3,208 | 0.5041 | 0.5469 | -0.0428 |
| 2025-04-01 | 2,552 | 0.4914 | 0.5345 | -0.0431 |
| 2025-05-01 | 2,075 | 0.4729 | 0.5282 | -0.0553 |
| 2025-06-01 | 1,346 | 0.4970 | 0.5242 | -0.0273 |
| 2025-07-01 | 909 | 0.5422 | 0.5726 | -0.0303 |
| 2025-08-01 | 2,194 | 0.5027 | 0.5427 | -0.0399 |
| 2025-09-01 | 2,374 | 0.4755 | 0.5152 | -0.0397 |
| 2025-10-01 | 1,887 | 0.4583 | 0.5276 | -0.0693 |
| 2025-11-01 | 2,497 | 0.5231 | 0.5607 | -0.0377 |
| 2025-12-01 | 441 | 0.4949 | 0.5579 | -0.0630 |
| 2026-01-02 | 2,211 | 0.5071 | 0.5380 | -0.0309 |
| 2026-02-02 | 1,160 | 0.5159 | 0.5416 | -0.0257 |
| 2026-03-01 | 3,334 | 0.4769 | 0.5313 | -0.0544 |
| 2026-04-01 | 1,513 | 0.5098 | 0.5356 | -0.0258 |
| 2026-05-05 | 2,501 | 0.5098 | 0.5524 | -0.0425 |
| 2026-06-01 | 1,177 | 0.5129 | 0.5380 | -0.0251 |
| 2026-07-01 | 2,249 | 0.4683 | 0.5172 | -0.0489 |
| 2026-08-01 | 1,375 | 0.4995 | 0.5290 | -0.0294 |
| 2026-09-01 | 3,230 | 0.4708 | 0.5245 | -0.0537 |
| 2026-10-01 | 2,560 | 0.4853 | 0.5304 | -0.0451 |
| 2026-11-01 | 962 | 0.5372 | 0.5590 | -0.0218 |
| 2026-12-01 | 30 | 0.8411 | 0.8135 | +0.0276 |

## What drives the model

Top features by total gain (one model fitted on all labelled matches; for illustration only, not used in the walk-forward scores):

| Feature | Share of gain |
|---|---|
| `set_win_pct_diff` | 33.2% |
| `matches_a` | 12.4% |
| `set_win_pct_b` | 12.0% |
| `matches_b` | 11.7% |
| `set_win_pct_a` | 11.0% |
| `h2h_win_rate_a` | 4.9% |
| `elo_a` | 3.4% |
| `elo_b` | 3.2% |
| `form20_a` | 2.0% |
| `form20_b` | 1.1% |

## Method

- Features use only information available before each match starts (see `tests/test_leakage.py`). The closing line is never a model input.
- Walk-forward: each test period is predicted by models trained only on earlier completed matches. No random splits.
- LightGBM starts from the opening-market log-odds (Elo when there are no odds) and learns corrections. It trains on both A/B orientations, and is calibrated on the most recent 20% of each training window.
- ROI intervals assume independent bets. They are a rough guide, not a guarantee.

## Responsible gambling

These are probabilities, not certainties. Past simulated returns don't predict future results. Betting involves financial risk. Never stake more than you can afford to lose.
