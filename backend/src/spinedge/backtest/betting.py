"""Value-betting simulation on out-of-sample predictions.

A bet is placed on the side whose model probability exceeds the **raw**
implied probability of the available price (``1 / odds``, margin included)
by at least ``edge_threshold``. Only the better side of each match is bet.

Reported per strategy: number of bets, ROI (with a 95% interval), maximum
drawdown and closing line value (CLV). CLV is the most reliable sign of real
skill: a bettor who consistently gets better prices than the efficient
closing line is expected to profit in the long run, even when short-run
results are noisy.

Walkovers, retirements and cancellations are excluded (bookmaker settlement
rules differ).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd

from spinedge.features.market import fair_prob_a
from spinedge.odds.lines import select_opening_closing
from spinedge.odds.margin import MarginMethod


@dataclass(frozen=True)
class BettingConfig:
    """Strategy settings."""

    edge_threshold: float = 0.03
    """Minimum ``p_model - 1/odds`` to place a bet."""
    price: Literal["opening", "closing"] = "opening"
    """Which line the bet is placed at."""
    price_source: Literal["best", "average"] = "best"
    """Best price across bookmakers (needs accounts at all) or their average."""
    staking: Literal["flat", "kelly"] = "flat"
    flat_stake: float = 1.0
    kelly_fraction: float = 0.25
    """Fraction of the full Kelly stake (full Kelly is far too aggressive)."""
    max_stake_fraction: float = 0.02
    """Hard cap on any single stake, as a share of the current bankroll."""
    initial_bankroll: float = 100.0
    min_odds: float = 1.01
    max_odds: float = 10.0


def price_table(
    snapshots: pd.DataFrame, start_times: pd.Series, method: MarginMethod = "proportional"
) -> pd.DataFrame:
    """Prices per match: best/average opening and closing odds per side, plus fair closing prob.

    Only snapshots captured before the match start are used.

    Returns:
        DataFrame indexed by ``match_id`` with ``{open,close}_{best,average}_{a,b}``
        and ``close_fair_a`` (margin-free closing consensus probability of A).
    """
    start = snapshots["match_id"].map(start_times)
    lines = select_opening_closing(snapshots[snapshots["captured_at"] < start])
    lines = lines.assign(
        close_fair_a=fair_prob_a(lines["close_odds_a"], lines["close_odds_b"], method)
    )
    g = lines.groupby("match_id")
    out = pd.DataFrame(
        {
            "open_best_a": g["open_odds_a"].max(),
            "open_best_b": g["open_odds_b"].max(),
            "open_average_a": g["open_odds_a"].mean(),
            "open_average_b": g["open_odds_b"].mean(),
            "close_best_a": g["close_odds_a"].max(),
            "close_best_b": g["close_odds_b"].max(),
            "close_average_a": g["close_odds_a"].mean(),
            "close_average_b": g["close_odds_b"].mean(),
            "close_fair_a": g["close_fair_a"].mean(),
        }
    )
    out.index.name = "match_id"
    return out


def kelly_fraction(p: float, odds: float) -> float:
    """Full-Kelly share of bankroll for win probability ``p`` at decimal ``odds`` (>= 0)."""
    return max((p * odds - 1.0) / (odds - 1.0), 0.0)


def max_drawdown(equity: pd.Series) -> float:
    """Largest peak-to-trough fall of an equity curve, in the curve's units."""
    if equity.empty:
        return 0.0
    return float((equity.cummax() - equity).max())


def simulate(
    predictions: pd.DataFrame,
    prices: pd.DataFrame,
    prob_col: str,
    config: BettingConfig | None = None,
) -> pd.DataFrame:
    """Run the strategy over completed matches in time order.

    Args:
        predictions: Walk-forward output (needs ``start_time``, ``status``, ``a_won``
            and ``prob_col``).
        prices: Output of :func:`price_table`.
        prob_col: Column with the model probability that A wins.
        config: Strategy settings.

    Returns:
        One row per bet: ``start_time, side, prob, odds, edge, stake, won, profit,
        bankroll, close_odds, clv`` (indexed by ``match_id``).
    """
    cfg = config or BettingConfig()
    prefix = "open" if cfg.price == "opening" else "close"
    src = cfg.price_source
    data = predictions[(predictions["status"] == "completed") & predictions[prob_col].notna()].join(
        prices, how="inner"
    )
    data = data.sort_values("start_time", kind="stable")

    bankroll = cfg.initial_bankroll
    bets = []
    for match_id, r in data.iterrows():
        p_a = float(r[prob_col])
        options = []
        for side, p, odds, close_odds, fair in (
            ("A", p_a, r[f"{prefix}_{src}_a"], r[f"close_{src}_a"], r["close_fair_a"]),
            ("B", 1 - p_a, r[f"{prefix}_{src}_b"], r[f"close_{src}_b"], 1 - r["close_fair_a"]),
        ):
            if pd.isna(odds) or not cfg.min_odds <= odds <= cfg.max_odds:
                continue
            options.append((p - 1.0 / odds, side, p, float(odds), float(close_odds), float(fair)))
        if not options:
            continue
        edge, side, p, odds, close_odds, fair = max(options)
        if edge < cfg.edge_threshold:
            continue

        if cfg.staking == "flat":
            stake = cfg.flat_stake
        else:
            share = min(cfg.kelly_fraction * kelly_fraction(p, odds), cfg.max_stake_fraction)
            stake = share * bankroll
        if stake <= 0:
            continue
        won = bool(r["a_won"] == 1) if side == "A" else bool(r["a_won"] == 0)
        profit = stake * (odds - 1.0) if won else -stake
        bankroll += profit
        bets.append(
            {
                "match_id": match_id,
                "start_time": r["start_time"],
                "side": side,
                "prob": p,
                "odds": odds,
                "edge": edge,
                "stake": stake,
                "won": won,
                "profit": profit,
                "bankroll": bankroll,
                "close_odds": close_odds,
                "clv": odds * fair - 1.0,
            }
        )
    columns = [
        "start_time", "side", "prob", "odds", "edge", "stake",
        "won", "profit", "bankroll", "close_odds", "clv",
    ]  # fmt: skip
    if not bets:
        return pd.DataFrame(columns=columns, index=pd.Index([], name="match_id"))
    return pd.DataFrame(bets).set_index("match_id")[columns]


def summarize_bets(bets: pd.DataFrame, config: BettingConfig | None = None) -> dict[str, float]:
    """Headline numbers for a bet log.

    ``roi`` is profit / total staked. ``roi_ci_low/high`` is a 95% interval
    from the spread of per-bet returns. ``max_drawdown`` is in units for flat
    staking and as a share of the peak bankroll for Kelly staking.
    ``clv`` is the average expected return at the margin-free closing line,
    and ``beat_close`` the share of bets placed at better odds than the close.
    """
    cfg = config or BettingConfig()
    n = len(bets)
    if n == 0:
        return {
            "bets": 0, "staked": 0.0, "profit": 0.0, "roi": math.nan,
            "roi_ci_low": math.nan, "roi_ci_high": math.nan, "hit_rate": math.nan,
            "avg_odds": math.nan, "avg_edge": math.nan, "clv": math.nan,
            "beat_close": math.nan, "max_drawdown": 0.0, "final_bankroll": cfg.initial_bankroll,
        }  # fmt: skip
    staked = float(bets["stake"].sum())
    profit = float(bets["profit"].sum())
    returns = (bets["profit"] / bets["stake"]).to_numpy()
    weights = (bets["stake"] / bets["stake"].mean()).to_numpy()
    se = float(np.std(returns * weights, ddof=1) / math.sqrt(n)) if n > 1 else math.nan
    roi = profit / staked

    if cfg.staking == "flat":
        drawdown = max_drawdown(bets["profit"].cumsum())
    else:
        equity = pd.concat([pd.Series([cfg.initial_bankroll]), bets["bankroll"]], ignore_index=True)
        drawdown = float(((equity.cummax() - equity) / equity.cummax()).max())
    return {
        "bets": float(n),
        "staked": staked,
        "profit": profit,
        "roi": roi,
        "roi_ci_low": roi - 1.96 * se,
        "roi_ci_high": roi + 1.96 * se,
        "hit_rate": float(bets["won"].mean()),
        "avg_odds": float(bets["odds"].mean()),
        "avg_edge": float(bets["edge"].mean()),
        "clv": float(bets["clv"].mean()),
        "beat_close": float((bets["odds"] > bets["close_odds"]).mean()),
        "max_drawdown": drawdown,
        "final_bankroll": float(bets["bankroll"].iloc[-1]),
    }
