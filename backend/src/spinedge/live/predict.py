"""Live predictions with a frozen pre-match log.

Each run trains the model on every finished live match, predicts the
upcoming ones, and writes those probabilities to ``predictions_log.csv``.
A prediction can be updated until its match starts and is frozen after
that, so the live track record only ever grades probabilities that were
published before the match: a true forward test, not a backtest.

``predictions.csv`` (what ``spinedge serve`` reads) joins the log with the
outcomes and the Elo and market baselines.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from spinedge.backtest.walkforward import BASELINE_COLUMNS
from spinedge.db.models import MatchStatus
from spinedge.features.builder import feature_columns
from spinedge.models.lgbm import LGBMConfig, LGBMModel
from spinedge.timeutils import utcnow

LOG_COLUMNS = ("external_id", "start_time", "p_lgbm", "predicted_at", "trained_on")


@dataclass
class PredictReport:
    trained_on: int
    predicted: int
    frozen: int
    skipped_reason: str | None = None


def load_log(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=list(LOG_COLUMNS))
    return pd.read_csv(path, parse_dates=["start_time", "predicted_at"])


def update_log(log: pd.DataFrame, new: pd.DataFrame, now: datetime) -> tuple[pd.DataFrame, int]:
    """Replace predictions for matches that have not started; never touch the rest.

    Returns the updated log and how many new rows were refused because their
    match had already started.
    """
    started = set(log.loc[log["start_time"] <= now, "external_id"])
    fresh = new[(new["start_time"] > now) & ~new["external_id"].isin(started)]
    kept = log[~log["external_id"].isin(fresh["external_id"])]
    merged = pd.concat([kept, fresh], ignore_index=True) if not kept.empty else fresh
    return merged.sort_values("start_time").reset_index(drop=True), len(new) - len(fresh)


def predict_upcoming(
    matches: pd.DataFrame,
    features: pd.DataFrame,
    log_path: Path,
    out_path: Path,
    min_train: int,
    now: datetime | None = None,
) -> PredictReport:
    """Train on finished matches, log predictions for upcoming ones, write predictions.csv."""
    now = now or utcnow()
    external = matches.set_index("match_id")["external_id"]
    labelled = features[features["a_won"].notna()]
    upcoming = features[
        (features["status"] == MatchStatus.SCHEDULED) & (features["start_time"] > now)
    ]
    log = load_log(log_path)
    report = PredictReport(trained_on=len(labelled), predicted=0, frozen=0)

    if len(labelled) < min_train:
        report.skipped_reason = (
            f"only {len(labelled)} finished matches with results; the model needs {min_train}"
        )
    elif not upcoming.empty:
        model = LGBMModel(feature_columns(features), LGBMConfig()).fit(labelled)
        new = pd.DataFrame(
            {
                "external_id": external.loc[upcoming.index].to_numpy(),
                "start_time": upcoming["start_time"].to_numpy(),
                "p_lgbm": model.predict_proba(upcoming),
                "predicted_at": now,
                "trained_on": len(labelled),
            }
        )
        log, report.frozen = update_log(log, new, now)
        report.predicted = len(new) - report.frozen
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log.to_csv(log_path, index=False)

    write_predictions(features, external, log, out_path)
    return report


def write_predictions(
    features: pd.DataFrame, external: pd.Series, log: pd.DataFrame, out_path: Path
) -> pd.DataFrame:
    """predictions.csv for the API: logged probabilities plus outcomes and baselines."""
    by_external = pd.Series(external.index, index=external.to_numpy())
    logged = log[log["external_id"].isin(by_external.index)]
    ids = by_external.loc[logged["external_id"]].to_numpy()
    feats = features.loc[ids]
    out = pd.DataFrame(
        {
            "fold": 1,
            "start_time": feats["start_time"].to_numpy(),
            "status": feats["status"].to_numpy(),
            "a_won": feats["a_won"].to_numpy(),
        },
        index=pd.Index(ids, name="match_id"),
    )
    for name, col in BASELINE_COLUMNS.items():
        out[f"p_{name}"] = feats[col].to_numpy()
    out["p_lgbm"] = logged["p_lgbm"].to_numpy()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(out_path)
    return out
