"""Kaggle Setka converter and running the pipeline on data without odds."""

from pathlib import Path

from sqlalchemy.orm import Session

from spinedge.backtest.report import default_models, run_backtest, write_report
from spinedge.backtest.walkforward import WalkForwardConfig
from spinedge.db.queries import load_matches, load_odds_snapshots
from spinedge.features import build_features
from spinedge.ingest.adapters.kaggle_setka import convert
from spinedge.ingest.importer import import_matches
from spinedge.ingest.synthetic import SynthConfig, generate

HEADER = (
    '"","Date","Player1","Player2","Sets_P1","Sets_P2","P1_G1","P2_G1","P1_G2","P2_G2",'
    '"P1_G3","P2_G3","P1_G4","P2_G4","P1_G5","P2_G5","HomeWinner"\n'
)
ROWS = [
    '"1",2022-06-10 01:05:00,"Marchuk M.","Polysynskyi M.",3,1,11,8,11,6,6,11,11,8,NA,NA,1\n',
    '"2",2022-06-10 01:25:00,"Sokolov S.","Sachuk S.",0,3,12,14,8,11,5,11,NA,NA,NA,NA,0\n',
    # Duplicate of row 2 (players swapped is still the same match).
    '"3",2022-06-10 01:25:00,"Sachuk S.","Sokolov S.",3,0,14,12,11,8,11,5,NA,NA,NA,NA,1\n',
    # Same player on both sides.
    '"4",2022-06-10 02:00:00,"Cioclea I.","Cioclea I.",3,0,11,1,11,2,11,3,NA,NA,NA,NA,1\n',
    # 3-0 with a placeholder 0-0 fourth set.
    '"5",2022-06-15 08:00:00,"Gudimenko E.","Valenda D.",3,0,11,1,12,10,11,8,0,0,NA,NA,1\n',
]


def _source(tmp_path: Path) -> Path:
    path = tmp_path / "Setka.csv"
    path.write_text(HEADER + "".join(ROWS), encoding="utf-8")
    return path


def test_convert_setka(tmp_path: Path) -> None:
    out = tmp_path / "matches.csv"
    report = convert(_source(tmp_path), out)
    assert (report.rows_read, report.rows_written, len(report.dropped)) == (5, 3, 2)
    text = out.read_text(encoding="utf-8")
    assert "KGL-SETKA-1,2022-06-10T01:05:00+03:00,Setka Cup" in text  # Kyiv summer time
    assert '"11-8,11-6,6-11,11-8",3,1' in text
    assert '"11-1,12-10,11-8",3,0' in text  # 0-0 placeholder set removed


def test_converted_file_imports_cleanly(tmp_path: Path, session: Session) -> None:
    out = tmp_path / "matches.csv"
    convert(_source(tmp_path), out)
    report = import_matches(session, out)
    assert report.rejects == [] and report.inserted == 3
    first = load_matches(session).iloc[0]
    assert str(first["start_time"]) == "2022-06-09 22:05:00"  # stored as UTC


def test_backtest_without_odds(tmp_path: Path, session: Session) -> None:
    data = generate(tmp_path / "data", SynthConfig(n_players=24, days=60, groups_per_day=3))
    import_matches(session, data.matches_csv)  # matches only, no odds
    matches, snaps = load_matches(session), load_odds_snapshots(session)
    features = build_features(matches, snaps)
    assert features["market_open_prob_a"].dtype == float

    result = run_backtest(
        features,
        snaps,
        WalkForwardConfig(
            min_train_days=14,
            warmup_days=3,
            period="W-MON",
            models=default_models(has_odds=False),
        ),
    )
    assert result.reference == "elo" and not result.has_odds
    assert "market_close" not in result.metrics.index
    assert result.scenarios.empty

    path = write_report(result, tmp_path / "report")
    text = path.read_text(encoding="utf-8")
    assert "no odds" in text and "## Betting simulation" not in text
    assert not (path.parent / "equity_flat.png").exists()
