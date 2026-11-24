# SpinEdge backtest report

Generated 2026-11-24 12:05 UTC.

> **Synthetic data.** The simulator's opening line is deliberately noisy and its closing line is close to the truth. So betting at opening odds *should* find value (a positive control) and betting at closing odds should not (a negative control). These results show the pipeline works. They are not evidence of an edge in real markets.

## Summary

- Walk-forward validation: 9 test periods, 9,640 completed test matches from 2025-04-01 to 2025-12-29 (out of 13,140 matches in the database).
- **The model does not beat the closing line.** Its log loss is worse by 0.0076 (95% CI 0.0051 to 0.0102).
- Against the **opening** line the model is better by 0.0012 log loss per match.
- Calibration error (ECE) of the model: 0.007 vs 0.007 for the closing line.
- Flat betting at opening odds: 1,700 bets, ROI +16.1% (the interval excludes zero); CLV +10.5%, beating the close on 72% of bets.
- Betting the same signals at **closing** odds: ROI -1.1%. The closing line is the hardest benchmark; positive CLV at opening prices is the more meaningful signal.

## Probability quality

Scored on completed test matches. Lower log loss and Brier are better; ECE is the average calibration gap. The benchmark is the **closing line**.

| Model | Log loss | Brier | Accuracy | ECE | vs closing line | 95% CI |
|---|---|---|---|---|---|---|
| LightGBM (Platt) | 0.5008 | 0.1668 | 75.0% | 0.0068 | +0.0076 | +0.0051 to +0.0102 |
| LightGBM (isotonic) | 0.5079 | 0.1676 | 75.0% | 0.0110 | +0.0148 | +0.0098 to +0.0199 |
| LightGBM, no market input | 0.5139 | 0.1717 | 74.0% | 0.0097 | +0.0208 | +0.0165 to +0.0251 |
| Elo only | 0.5134 | 0.1716 | 74.0% | 0.0150 | +0.0203 | +0.0159 to +0.0247 |
| Opening market | 0.5019 | 0.1673 | 74.8% | 0.0149 | +0.0088 | +0.0062 to +0.0114 |
| Closing market | 0.4931 | 0.1638 | 75.6% | 0.0075 | +0.0000 | +0.0000 to +0.0000 |

“vs closing line” is the paired per-match log-loss difference (negative = better than the closing line).

### Calibration

![Calibration](calibration.png)

| Predicted range | Matches | Mean predicted | Observed |
|---|---|---|---|
| 0.0–0.1 | 959 | 0.054 | 0.047 |
| 0.1–0.2 | 1,091 | 0.151 | 0.149 |
| 0.2–0.3 | 941 | 0.249 | 0.242 |
| 0.3–0.4 | 921 | 0.352 | 0.365 |
| 0.4–0.5 | 974 | 0.450 | 0.439 |
| 0.5–0.6 | 929 | 0.548 | 0.549 |
| 0.6–0.7 | 941 | 0.650 | 0.645 |
| 0.7–0.8 | 906 | 0.750 | 0.733 |
| 0.8–0.9 | 1,010 | 0.850 | 0.843 |
| 0.9–1.0 | 968 | 0.946 | 0.944 |

Calibration table for LightGBM (Platt).

### By test period

![Log loss by period](log_loss_by_period.png)

| Period starting | Matches | Model | Closing line | Difference |
|---|---|---|---|---|
| 2025-04-01 | 1,058 | 0.5190 | 0.5088 | +0.0102 |
| 2025-05-01 | 1,096 | 0.5083 | 0.4956 | +0.0128 |
| 2025-06-01 | 1,061 | 0.5028 | 0.5034 | -0.0006 |
| 2025-07-01 | 1,086 | 0.5213 | 0.5132 | +0.0081 |
| 2025-08-01 | 1,098 | 0.5079 | 0.4987 | +0.0093 |
| 2025-09-01 | 1,061 | 0.5062 | 0.5029 | +0.0034 |
| 2025-10-01 | 1,101 | 0.5016 | 0.4908 | +0.0109 |
| 2025-11-01 | 1,063 | 0.4729 | 0.4619 | +0.0110 |
| 2025-12-01 | 1,016 | 0.4643 | 0.4611 | +0.0033 |

## Betting simulation

A bet is placed when model probability minus the price's implied probability (1/odds, margin included) is at least **3%**, on the better side only, at the **best** price across bookmakers, odds 1.01–10. Flat stakes are 1 unit. Kelly stakes are 0.25× Kelly with a hard cap of 2% of the bankroll per bet, starting from 100. Walkovers and retirements are excluded. **CLV** is the expected return of each bet at the margin-free closing line; **Beat close** is the share of bets placed at better odds than the closing price.

### Scenarios (LightGBM (Platt))

|  | Bets | ROI | ROI 95% CI | CLV | Beat close | Max drawdown | Avg odds |
|---|---|---|---|---|---|---|---|
| Opening odds, flat | 1,700 | +16.1% | +7.0% to +25.2% | +10.5% | 72.4% | 30.54 | 4.09 |
| Opening odds, Kelly | 1,700 | +9.8% | -2.4% to +22.1% | +10.5% | 72.4% | 36.7% | 4.09 |
| Closing odds, flat | 3,181 | -1.1% | -6.6% to +4.4% | -3.7% | 0.0% | 85.69 | 3.44 |
| Closing odds, Kelly | 3,181 | -3.3% | -8.6% to +2.0% | -3.7% | 0.0% | 91.3% | 3.44 |

Max drawdown is in units for flat stakes and as a share of the peak bankroll for Kelly.

![Bankroll](bankroll_kelly.png)

### By model (flat stakes, opening odds)

|  | Bets | ROI | ROI 95% CI | CLV | Beat close | Max drawdown | Avg odds |
|---|---|---|---|---|---|---|---|
| LightGBM (Platt) | 1,700 | +16.1% | +7.0% to +25.2% | +10.5% | 72.4% | 30.54 | 4.09 |
| LightGBM (isotonic) | 2,559 | +10.8% | +4.2% to +17.4% | +5.3% | 63.7% | 33.52 | 3.69 |
| LightGBM, no market input | 4,785 | +9.8% | +5.1% to +14.4% | +7.6% | 72.1% | 47.82 | 3.45 |
| Elo only | 4,758 | +10.9% | +6.4% to +15.4% | +7.5% | 72.4% | 38.06 | 3.28 |

![Equity](equity_flat.png)

### Edge threshold sensitivity (flat stakes, opening odds)

| Threshold | Bets | ROI | ROI 95% CI | CLV | Beat close | Max drawdown | Avg odds |
|---|---|---|---|---|---|---|---|
| 0% | 4,621 | +10.2% | +5.0% to +15.4% | +4.8% | 63.7% | 49.87 | 3.93 |
| 1% | 3,424 | +14.0% | +7.7% to +20.2% | +6.7% | 66.7% | 36.27 | 4.00 |
| 2% | 2,451 | +13.9% | +6.5% to +21.4% | +8.5% | 69.6% | 45.47 | 4.05 |
| 3% | 1,700 | +16.1% | +7.0% to +25.2% | +10.5% | 72.4% | 30.54 | 4.09 |
| 5% | 720 | +22.3% | +7.5% to +37.1% | +15.0% | 78.9% | 17.92 | 4.37 |
| 8% | 117 | +3.8% | -32.8% to +40.3% | +26.5% | 88.0% | 19.02 | 5.21 |
| 12% | 10 | +50.7% | -89.8% to +191.2% | +31.0% | 90.0% | 4.00 | 5.04 |

If ROI and CLV don't rise with the threshold, the model's large "edges" are mostly overconfidence rather than real value.

## What drives the model

Top features by total gain (one model fitted on all labelled matches; for illustration only, not used in the walk-forward scores):

| Feature | Share of gain |
|---|---|
| `market_open_prob_a` | 25.9% |
| `elo_diff` | 13.3% |
| `elo_prob_a` | 6.6% |
| `matches_a` | 4.7% |
| `matches_b` | 4.7% |
| `set_win_pct_a` | 3.9% |
| `set_win_pct_diff` | 3.9% |
| `elo_a` | 3.9% |
| `rest_days_a` | 3.9% |
| `rest_days_b` | 3.6% |

## Method

- Features use only information available before each match starts (see `tests/test_leakage.py`). The closing line is never a model input.
- Walk-forward: each test period is predicted by models trained only on earlier completed matches. No random splits.
- LightGBM starts from the opening-market log-odds (Elo when there are no odds) and learns corrections. It trains on both A/B orientations, and is calibrated on the most recent 20% of each training window.
- ROI intervals assume independent bets. They are a rough guide, not a guarantee.

## Responsible gambling

These are probabilities, not certainties. Past simulated returns don't predict future results. Betting involves financial risk. Never stake more than you can afford to lose.
