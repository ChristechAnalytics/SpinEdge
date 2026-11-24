"""End to end: synthetic data -> database -> features -> backtest -> report."""

from pathlib import Path

from sqlalchemy.orm import Session

from spinedge.backtest.report import default_models, run_backtest, write_report
from spinedge.backtest.walkforward import WalkForwardConfig
from spinedge.db.queries import load_matches, load_odds_snapshots
from spinedge.features import build_features
from spinedge.ingest.importer import import_matches, import_odds
from spinedge.ingest.synthetic import SynthConfig, generate


def test_full_backtest_writes_report(tmp_path: Path, session: Session) -> None:
    data = generate(tmp_path / "data", SynthConfig(n_players=24, days=120, groups_per_day=3))
    import_matches(session, data.matches_csv)
    import_odds(session, data.odds_csv)
    matches, snaps = load_matches(session), load_odds_snapshots(session)

    result = run_backtest(
        build_features(matches, snaps),
        snaps,
        WalkForwardConfig(min_train_days=60, models=default_models()),
    )
    path = write_report(result, tmp_path / "report", data_note="test data")

    text = path.read_text(encoding="utf-8")
    for section in ("## Summary", "## Probability quality", "## Betting simulation"):
        assert section in text
    for chart in (
        "calibration.png",
        "log_loss_by_period.png",
        "equity_flat.png",
        "bankroll_kelly.png",
    ):
        assert (path.parent / chart).stat().st_size > 10_000
    assert set(result.metrics.index) >= {"lgbm", "elo", "market_open", "market_close"}
    assert result.predictions["p_lgbm"].between(0, 1).all()
