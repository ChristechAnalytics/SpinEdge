"""Run the full backtest and write a markdown report with charts.

Charts use the validated reference palette (light mode) in a fixed slot order.
Each model keeps its colour across every chart, and every chart has a table
with the same numbers beside it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from spinedge.backtest.betting import (
    BettingConfig,
    price_table,
    simulate,
    summarize_bets,
)
from spinedge.backtest.metrics import (
    calibration_table,
    log_losses,
    paired_log_loss_diff,
    summarize,
)
from spinedge.backtest.walkforward import WalkForwardConfig, walk_forward
from spinedge.features.builder import feature_columns
from spinedge.models.calibration import CalibrationMethod
from spinedge.models.lgbm import LGBMConfig, LGBMModel

# --- chart style (reference palette, light mode) -----------------------------
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e4e3df"
NEUTRAL = "#8a8984"
COLORS = {  # fixed categorical order: slot 1..6
    "lgbm": "#2a78d6",
    "market_close": "#eb6834",
    "elo": "#1baf7a",
    "market_open": "#eda100",
    "lgbm_no_market": "#e87ba4",
    "lgbm_isotonic": "#008300",
}
LABELS = {
    "lgbm": "LightGBM (Platt)",
    "lgbm_isotonic": "LightGBM (isotonic)",
    "lgbm_no_market": "LightGBM, no market input",
    "elo": "Elo only",
    "market_open": "Opening market",
    "market_close": "Closing market",
}
MAIN_MODEL = "lgbm"
THRESHOLDS = (0.0, 0.01, 0.02, 0.03, 0.05, 0.08, 0.12)
REFERENCE_NAMES = {"market_close": "closing line", "elo": "Elo baseline"}
MODEL_ORDER = ("lgbm", "lgbm_isotonic", "lgbm_no_market", "elo", "market_open", "market_close")


def default_models(
    calibration: CalibrationMethod = "platt", *, has_odds: bool = True
) -> dict[str, LGBMConfig]:
    """Models compared in the report (the no-market variant only makes sense with odds)."""
    main = LGBMConfig(calibration=calibration)
    models = {"lgbm": main, "lgbm_isotonic": replace(main, calibration="isotonic")}
    if has_odds:
        models["lgbm_no_market"] = replace(main, use_market=False)
    return models


@dataclass
class BacktestResult:
    """Everything the report needs.

    ``reference`` is the benchmark every model is compared against: the
    closing line when the data has odds, otherwise Elo.
    """

    predictions: pd.DataFrame
    metrics: pd.DataFrame
    vs_reference: pd.DataFrame
    calibration: dict[str, pd.DataFrame]
    by_period: pd.DataFrame
    importance: pd.Series
    reference: str = "market_close"
    scenarios: pd.DataFrame = field(default_factory=pd.DataFrame)
    by_model: pd.DataFrame = field(default_factory=pd.DataFrame)
    thresholds: pd.DataFrame = field(default_factory=pd.DataFrame)
    bets: dict[str, pd.DataFrame] = field(default_factory=dict)
    betting: BettingConfig = field(default_factory=BettingConfig)

    @property
    def has_odds(self) -> bool:
        """True when market baselines and the betting simulation are available."""
        return self.reference == "market_close"


def run_backtest(
    features: pd.DataFrame,
    snapshots: pd.DataFrame,
    walk_config: WalkForwardConfig | None = None,
    betting: BettingConfig | None = None,
) -> BacktestResult:
    """Walk-forward predictions, metrics and (when odds exist) betting scenarios."""
    has_odds = bool(features["market_close_prob_a"].notna().any())
    wf = walk_config or WalkForwardConfig(models=default_models(has_odds=has_odds))
    bet_cfg = betting or BettingConfig()
    preds = walk_forward(features, wf)
    reference = "market_close" if has_odds else "elo"

    done = preds[preds["a_won"].notna() & preds[f"p_{reference}"].notna()]
    y = done["a_won"]
    names = [
        c.removeprefix("p_") for c in preds.columns if c.startswith("p_") and done[c].notna().all()
    ]
    p_ref = done[f"p_{reference}"]
    metrics = pd.DataFrame({n: summarize(done[f"p_{n}"], y) for n in names}).T
    vs_reference = pd.DataFrame(
        {n: paired_log_loss_diff(done[f"p_{n}"], p_ref, y) for n in names}
    ).T
    calib = {n: calibration_table(done[f"p_{n}"], y) for n in names}

    ll_model = pd.Series(log_losses(done[f"p_{MAIN_MODEL}"], y), index=done.index)
    ll_ref = pd.Series(log_losses(p_ref, y), index=done.index)
    period_start = done.groupby("fold")["start_time"].min().dt.strftime("%Y-%m-%d")
    by_period = pd.DataFrame(
        {
            "start": period_start,
            "matches": ll_model.groupby(done["fold"]).size(),
            "model": ll_model.groupby(done["fold"]).mean(),
            "reference": ll_ref.groupby(done["fold"]).mean(),
        }
    )
    by_period["diff"] = by_period["model"] - by_period["reference"]

    labelled = features[features["a_won"].notna()]
    main_cfg = wf.models.get(MAIN_MODEL, LGBMConfig())
    importance = LGBMModel(feature_columns(features), main_cfg).fit(labelled).feature_importance()

    result = BacktestResult(
        predictions=preds,
        metrics=metrics,
        vs_reference=vs_reference,
        calibration=calib,
        by_period=by_period,
        importance=importance,
        reference=reference,
        betting=bet_cfg,
    )
    if has_odds:
        _run_betting(result, preds, snapshots, features, names, bet_cfg)
    return result


def _run_betting(
    result: BacktestResult,
    preds: pd.DataFrame,
    snapshots: pd.DataFrame,
    features: pd.DataFrame,
    names: list[str],
    bet_cfg: BettingConfig,
) -> None:
    """Fill the betting tables of ``result`` (scenarios, per model, thresholds)."""
    prices = price_table(snapshots, features["start_time"])
    scenario_rows = {}
    for price in ("opening", "closing"):
        for staking in ("flat", "kelly"):
            cfg = replace(bet_cfg, price=price, staking=staking)
            key = f"{price}/{staking}"
            result.bets[key] = simulate(preds, prices, f"p_{MAIN_MODEL}", cfg)
            scenario_rows[key] = summarize_bets(result.bets[key], cfg)

    flat_open = replace(bet_cfg, price="opening", staking="flat")
    model_rows = {}
    for name in [n for n in names if not n.startswith("market")]:
        b = simulate(preds, prices, f"p_{name}", flat_open)
        result.bets[f"model/{name}"] = b
        model_rows[name] = summarize_bets(b, flat_open)

    threshold_rows = {}
    for t in THRESHOLDS:
        cfg = replace(flat_open, edge_threshold=t)
        threshold_rows[t] = summarize_bets(simulate(preds, prices, f"p_{MAIN_MODEL}", cfg), cfg)

    result.scenarios = pd.DataFrame(scenario_rows).T
    result.by_model = pd.DataFrame(model_rows).T
    result.thresholds = pd.DataFrame(threshold_rows).T


# --- charts -------------------------------------------------------------------


def _style(ax: Axes, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_facecolor(SURFACE)
    ax.set_title(title, color=TEXT, fontsize=12, loc="left", pad=10)
    ax.set_xlabel(xlabel, color=TEXT_2, fontsize=9)
    ax.set_ylabel(ylabel, color=TEXT_2, fontsize=9)
    ax.tick_params(which="both", colors=TEXT_2, labelsize=8, length=0)
    ax.grid(color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)


def _figure(width: float = 7.0, height: float = 4.2) -> tuple[Figure, Axes]:
    fig, ax = plt.subplots(figsize=(width, height), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    return fig, ax


def _save(fig: Figure, path: Path) -> None:
    fig.tight_layout()
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def _legend(ax: Axes) -> None:
    leg = ax.legend(frameon=False, fontsize=8, loc="upper left")
    for text in leg.get_texts():
        text.set_color(TEXT_2)


def plot_calibration(result: BacktestResult, path: Path) -> None:
    """Reliability diagram: predicted probability vs observed win rate."""
    fig, ax = _figure(6.2, 5.2)
    ax.plot([0, 1], [0, 1], color=NEUTRAL, linewidth=1, linestyle="--", label="Perfect calibration")
    for name in ("lgbm", "market_close", "elo", "market_open"):
        if name not in result.calibration:
            continue
        t = result.calibration[name]
        ax.plot(
            t["mean_pred"], t["observed"], color=COLORS[name], linewidth=2,
            marker="o", markersize=5, markeredgecolor=SURFACE, markeredgewidth=1.2,
            label=LABELS[name],
        )  # fmt: skip
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    _style(ax, "Calibration: predicted vs observed win rate", "Predicted P(A wins)", "Observed")
    _legend(ax)
    _save(fig, path)


def plot_by_period(result: BacktestResult, path: Path) -> None:
    """Log-loss gap between the model and the reference, per walk-forward period."""
    m = result.by_period
    fig, ax = _figure(7.0, 3.6)
    ax.bar(list(m["start"]), m["diff"], color=COLORS[MAIN_MODEL], width=0.6)
    ax.axhline(0, color=TEXT_2, linewidth=0.8)
    ref = REFERENCE_NAMES[result.reference]
    _style(
        ax,
        f"Model vs {ref}, log loss per test period",
        "Period starting",
        f"Model minus {ref} (below 0 = model better)",
    )
    _save(fig, path)


def _direct_label(ax: Axes, x: Any, y: float, text: str, color: str) -> None:
    ax.annotate(
        text, (x, y), xytext=(6, 0), textcoords="offset points",
        va="center", fontsize=8, color=TEXT_2,
    )  # fmt: skip
    ax.plot([x], [y], marker="o", markersize=4, color=color)


def plot_equity(result: BacktestResult, path: Path) -> None:
    """Cumulative profit for flat 1-unit bets at opening prices, per model."""
    fig, ax = _figure(7.4, 4.2)
    ax.axhline(0, color=TEXT_2, linewidth=0.8)
    for name in ("lgbm", "lgbm_no_market", "elo"):
        b = result.bets.get(f"model/{name}")
        if b is None or b.empty:
            continue
        curve = b["profit"].cumsum()
        ax.plot(b["start_time"], curve, color=COLORS[name], linewidth=2, label=LABELS[name])
        _direct_label(
            ax, b["start_time"].iloc[-1], curve.iloc[-1], f"{curve.iloc[-1]:+.0f}u", COLORS[name]
        )
    _style(ax, "Cumulative profit, flat 1-unit bets at opening odds", "", "Profit (units)")
    _legend(ax)
    _save(fig, path)


def plot_kelly(result: BacktestResult, path: Path) -> None:
    """Fractional-Kelly bankroll, betting at opening vs closing odds (same model)."""
    fig, ax = _figure(7.4, 4.2)
    cfg = result.betting
    ax.axhline(cfg.initial_bankroll, color=TEXT_2, linewidth=0.8)
    for key, style, label in (
        ("opening/kelly", "-", "Bet at opening odds"),
        ("closing/kelly", "--", "Bet at closing odds"),
    ):
        b = result.bets.get(key)
        if b is None or b.empty:
            continue
        ax.plot(b["start_time"], b["bankroll"], color=COLORS[MAIN_MODEL], linewidth=2,
                linestyle=style, label=label)  # fmt: skip
        last = b["bankroll"].iloc[-1]
        _direct_label(ax, b["start_time"].iloc[-1], last, f"{last:.0f}", COLORS[MAIN_MODEL])
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    _style(
        ax,
        f"Bankroll, {cfg.kelly_fraction:g}x Kelly capped at {cfg.max_stake_fraction:.0%} per bet",
        "",
        "Bankroll (log scale)",
    )
    _legend(ax)
    _save(fig, path)


# --- markdown -----------------------------------------------------------------


def _fmt(value: object, kind: str) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "–"
    v = float(value)  # type: ignore[arg-type]
    if kind == "int":
        return f"{v:,.0f}"
    if kind == "pct":
        return f"{v:+.1%}" if v else "0.0%"
    if kind == "pct0":
        return f"{v:.1%}"
    if kind == "signed4":
        return f"{v:+.4f}"
    if kind == "2":
        return f"{v:.2f}"
    return f"{v:.4f}"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def _bets_row(label: str, s: dict[str, float], drawdown_kind: str) -> list[str]:
    return [
        label,
        _fmt(s["bets"], "int"),
        _fmt(s["roi"], "pct"),
        f"{_fmt(s['roi_ci_low'], 'pct')} to {_fmt(s['roi_ci_high'], 'pct')}",
        _fmt(s["clv"], "pct"),
        _fmt(s["beat_close"], "pct0"),
        _fmt(s["max_drawdown"], drawdown_kind),
        _fmt(s["avg_odds"], "2"),
    ]


SCENARIO_LABELS = {
    "opening/flat": "Opening odds, flat",
    "opening/kelly": "Opening odds, Kelly",
    "closing/flat": "Closing odds, flat",
    "closing/kelly": "Closing odds, Kelly",
}
BET_HEADERS = ["", "Bets", "ROI", "ROI 95% CI", "CLV", "Beat close", "Max drawdown", "Avg odds"]


def row(df: pd.DataFrame, key: str | float) -> dict[str, float]:
    """One row of a numeric summary table as a plain ``{column: float}`` dict."""
    return {str(k): float(v) for k, v in cast(pd.Series, df.loc[key]).items()}


def _verdict(result: BacktestResult) -> list[str]:
    ref = REFERENCE_NAMES[result.reference]
    vr = row(result.vs_reference, MAIN_MODEL)
    metrics, ref_metrics = row(result.metrics, MAIN_MODEL), row(result.metrics, result.reference)
    lines = []
    if vr["ci_high"] < 0:
        lines.append(
            f"- **The model beats the {ref}** on log loss by {-vr['mean']:.4f} per match "
            f"(95% CI {-vr['ci_high']:.4f} to {-vr['ci_low']:.4f})."
        )
    elif vr["ci_low"] > 0:
        lines.append(
            f"- **The model does not beat the {ref}.** Its log loss is worse by "
            f"{vr['mean']:.4f} (95% CI {vr['ci_low']:.4f} to {vr['ci_high']:.4f})."
        )
    else:
        lines.append(
            f"- The model and the {ref} can't be told apart on log loss "
            f"(difference {vr['mean']:+.4f}, and the 95% interval includes zero)."
        )
    if result.has_odds:
        vo = vr["mean"] - row(result.vs_reference, "market_open")["mean"]
        lines.append(
            f"- Against the **opening** line the model is {'better' if vo < 0 else 'worse'} by "
            f"{abs(vo):.4f} log loss per match."
        )
    lines.append(
        f"- Calibration error (ECE) of the model: {metrics['ece']:.3f} "
        f"vs {ref_metrics['ece']:.3f} for the {ref}."
    )
    if not result.has_odds:
        lines.append(
            "- **This dataset has no odds**, so there is no market comparison and no betting "
            "simulation. Elo is the benchmark instead."
        )
        return lines
    s = row(result.scenarios, "opening/flat")
    if s["bets"] == 0:
        lines.append("- No value bets were found at the chosen threshold.")
    else:
        ci_note = (
            "the interval includes zero, so this could be luck"
            if s["roi_ci_low"] <= 0 <= s["roi_ci_high"]
            else "the interval excludes zero"
        )
        lines.append(
            f"- Flat betting at opening odds: {int(s['bets']):,} bets, ROI {s['roi']:+.1%} "
            f"({ci_note}); CLV {s['clv']:+.1%}, beating the close on {s['beat_close']:.0%} of bets."
        )
    c = row(result.scenarios, "closing/flat")
    if c["bets"]:
        lines.append(
            f"- Betting the same signals at **closing** odds: ROI {c['roi']:+.1%}. "
            "The closing line is the hardest benchmark; positive CLV at opening prices is the "
            "more meaningful signal."
        )
    return lines


def _betting_section(result: BacktestResult, order: list[str]) -> list[str]:
    cfg = result.betting
    return [
        "## Betting simulation",
        "",
        f"A bet is placed when model probability minus the price's implied probability "
        f"(1/odds, margin included) is at least **{cfg.edge_threshold:.0%}**, on the better "
        f"side only, at the **{cfg.price_source}** price across bookmakers, odds "
        f"{cfg.min_odds:g}–{cfg.max_odds:g}. Flat stakes are 1 unit. Kelly stakes are "
        f"{cfg.kelly_fraction:g}× Kelly with a hard cap of {cfg.max_stake_fraction:.0%} of "
        f"the bankroll per bet, starting from {cfg.initial_bankroll:g}. Walkovers and "
        "retirements are excluded. **CLV** is the expected return of each bet at the "
        "margin-free closing line; **Beat close** is the share of bets placed at better "
        "odds than the closing price.",
        "",
        f"### Scenarios ({LABELS[MAIN_MODEL]})",
        "",
        _table(
            BET_HEADERS,
            [
                _bets_row(
                    SCENARIO_LABELS[k], row(result.scenarios, k), "2" if "flat" in k else "pct0"
                )
                for k in SCENARIO_LABELS
            ],
        ),
        "",
        "Max drawdown is in units for flat stakes and as a share of the peak bankroll for Kelly.",
        "",
        "![Bankroll](bankroll_kelly.png)",
        "",
        "### By model (flat stakes, opening odds)",
        "",
        _table(
            BET_HEADERS,
            [
                _bets_row(LABELS[n], row(result.by_model, n), "2")
                for n in order
                if n in result.by_model.index
            ],
        ),
        "",
        "![Equity](equity_flat.png)",
        "",
        "### Edge threshold sensitivity (flat stakes, opening odds)",
        "",
        _table(
            ["Threshold", *BET_HEADERS[1:]],
            [
                _bets_row(f"{t:.0%}", row(result.thresholds, t), "2")
                for t in result.thresholds.index
            ],
        ),
        "",
        "If ROI and CLV don't rise with the threshold, the model's large \"edges\" are "
        "mostly overconfidence rather than real value.",
        "",
    ]


def write_report(
    result: BacktestResult,
    out_dir: Path,
    *,
    data_note: str = "",
    n_matches: int | None = None,
) -> Path:
    """Write ``backtest.md``, charts and the prediction/bet logs into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    plot_calibration(result, out_dir / "calibration.png")
    plot_by_period(result, out_dir / "log_loss_by_period.png")
    result.predictions.to_csv(out_dir / "predictions.csv")
    if result.has_odds:
        plot_equity(result, out_dir / "equity_flat.png")
        plot_kelly(result, out_dir / "bankroll_kelly.png")
        result.bets["opening/flat"].to_csv(out_dir / "bets_opening_flat.csv")

    preds = result.predictions
    done = preds[preds["a_won"].notna()]
    ref_label = REFERENCE_NAMES[result.reference]
    order = [n for n in MODEL_ORDER if n in result.metrics.index]
    vr = result.vs_reference

    md: list[str] = [
        "# SpinEdge backtest report",
        "",
        f"Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC.",
        "",
    ]
    if data_note:
        md += [f"> {data_note}", ""]
    md += [
        "## Summary",
        "",
        f"- Walk-forward validation: {preds['fold'].nunique()} test periods, "
        f"{len(done):,} completed test matches from {done['start_time'].min():%Y-%m-%d} "
        f"to {done['start_time'].max():%Y-%m-%d}"
        + (f" (out of {n_matches:,} matches in the database)." if n_matches else "."),
        *_verdict(result),
        "",
        "## Probability quality",
        "",
        f"Scored on completed test matches. Lower log loss and Brier are better; ECE is "
        f"the average calibration gap. The benchmark is the **{ref_label}**.",
        "",
        _table(
            ["Model", "Log loss", "Brier", "Accuracy", "ECE", f"vs {ref_label}", "95% CI"],
            [
                [
                    LABELS[n],
                    _fmt(result.metrics.loc[n, "log_loss"], "4"),
                    _fmt(result.metrics.loc[n, "brier"], "4"),
                    _fmt(result.metrics.loc[n, "accuracy"], "pct0"),
                    _fmt(result.metrics.loc[n, "ece"], "4"),
                    _fmt(vr.loc[n, "mean"], "signed4"),
                    f"{_fmt(vr.loc[n, 'ci_low'], 'signed4')} to "
                    f"{_fmt(vr.loc[n, 'ci_high'], 'signed4')}",
                ]
                for n in order
            ],
        ),
        "",
        f"“vs {ref_label}” is the paired per-match log-loss difference (negative = better "
        f"than the {ref_label}).",
        "",
        "### Calibration",
        "",
        "![Calibration](calibration.png)",
        "",
        _table(
            ["Predicted range", "Matches", "Mean predicted", "Observed"],
            [
                [
                    f"{r['bin_low']:.1f}–{r['bin_high']:.1f}",
                    f"{int(r['count']):,}",
                    f"{r['mean_pred']:.3f}",
                    f"{r['observed']:.3f}",
                ]
                for r in result.calibration[MAIN_MODEL].to_dict("records")
            ],
        ),
        "",
        f"Calibration table for {LABELS[MAIN_MODEL]}.",
        "",
        "### By test period",
        "",
        "![Log loss by period](log_loss_by_period.png)",
        "",
        _table(
            [
                "Period starting",
                "Matches",
                "Model",
                REFERENCE_NAMES[result.reference].capitalize(),
                "Difference",
            ],
            [
                [
                    str(r["start"]),
                    f"{int(r['matches']):,}",
                    f"{r['model']:.4f}",
                    f"{r['reference']:.4f}",
                    f"{r['diff']:+.4f}",
                ]
                for r in result.by_period.to_dict("records")
            ],
        ),
        "",
    ]
    if result.has_odds:
        md += _betting_section(result, order)
    md += [
        "## What drives the model",
        "",
        "Top features by total gain (one model fitted on all labelled matches; for "
        "illustration only, not used in the walk-forward scores):",
        "",
        _table(
            ["Feature", "Share of gain"],
            [
                [f"`{f}`", f"{g / result.importance.sum():.1%}"]
                for f, g in result.importance.head(10).items()
            ],
        ),
        "",
        "## Method",
        "",
        "- Features use only information available before each match starts "
        "(see `tests/test_leakage.py`). The closing line is never a model input.",
        "- Walk-forward: each test period is predicted by models trained only on earlier "
        "completed matches. No random splits.",
        "- LightGBM starts from the opening-market log-odds (Elo when there are no odds) "
        "and learns corrections. It trains on both A/B orientations, and is calibrated "
        "on the most recent 20% of each training window.",
        "- ROI intervals assume independent bets. They are a rough guide, not a guarantee.",
        "",
        "## Responsible gambling",
        "",
        "These are probabilities, not certainties. Past simulated returns don't predict "
        "future results. Betting involves financial risk. Never stake more than you can "
        "afford to lose.",
        "",
    ]
    path = out_dir / "backtest.md"
    path.write_text("\n".join(md), encoding="utf-8")
    return path
