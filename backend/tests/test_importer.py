"""CSV importer: loading, rejects, idempotency and leakage guards."""

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from spinedge.db.models import Match, MatchSet, OddsSnapshot, Player
from spinedge.db.queries import load_matches, load_opening_closing_odds
from spinedge.ingest.importer import CsvFormatError, import_matches, import_odds
from tests.conftest import CsvWriter, match_row, odds_row


def _count(session: Session, model: type) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


def test_import_good_and_bad_rows(session: Session, write_csv: CsvWriter) -> None:
    path = write_csv(
        "matches.csv",
        [
            match_row(match_id="M1"),
            match_row(match_id="M2", winner="B"),  # winner contradicts score
            match_row(match_id="M3", player_b="Carl Chop", set_scores="11-3,11-4,11-5"),
            match_row(match_id="M3"),  # duplicate id
        ],
    )
    report = import_matches(session, path)

    assert (report.inserted, report.updated, len(report.rejects)) == (2, 0, 2)
    assert {r.match_id for r in report.rejects} == {"M2", "M3"}
    assert report.rejects[0].line == 3  # header is line 1
    assert _count(session, Player) == 3
    assert _count(session, MatchSet) == 4 + 3


def test_reimport_is_idempotent_and_updates(session: Session, write_csv: CsvWriter) -> None:
    import_matches(session, write_csv("m.csv", [match_row()]))
    path = write_csv("m2.csv", [match_row(set_scores="11-1,11-2,11-3")])
    report = import_matches(session, path)

    assert (report.inserted, report.updated) == (0, 1)
    assert _count(session, Match) == 1
    match = session.scalars(select(Match)).one()
    assert (match.sets_a, match.sets_b) == (3, 0)
    assert [(s.points_a, s.points_b) for s in match.sets] == [(11, 1), (11, 2), (11, 3)]


def test_missing_columns_raise(session: Session, write_csv: CsvWriter) -> None:
    path = write_csv("bad.csv", [{"match_id": "M1", "player_a": "x"}])
    with pytest.raises(CsvFormatError, match="start_time"):
        import_matches(session, path)


def test_odds_import_and_leakage_guard(session: Session, write_csv: CsvWriter) -> None:
    import_matches(session, write_csv("m.csv", [match_row()]))
    path = write_csv(
        "o.csv",
        [
            odds_row(kind="opening", captured_at="2025-02-28T20:00:00Z", odds_a=1.70),
            odds_row(kind="closing"),
            odds_row(kind="intermediate", captured_at="2025-03-01T10:00:00Z"),  # at start
            odds_row(kind="intermediate", captured_at="2025-03-01T10:30:00Z"),  # in-play
            odds_row(match_id="NOPE"),
        ],
    )
    report = import_odds(session, path)

    assert report.inserted == 2
    reasons = [r.reason for r in report.rejects]
    assert sum("not before the match start" in r for r in reasons) == 2
    assert any("unknown match_id" in r for r in reasons)


def test_odds_reimport_updates_closing(session: Session, write_csv: CsvWriter) -> None:
    import_matches(session, write_csv("m.csv", [match_row()]))
    import_odds(session, write_csv("o1.csv", [odds_row(odds_a=1.80)]))
    report = import_odds(
        session, write_csv("o2.csv", [odds_row(odds_a=1.75, captured_at="2025-03-01T09:58:00Z")])
    )
    assert (report.inserted, report.updated) == (0, 1)
    assert session.scalars(select(OddsSnapshot)).one().odds_a == 1.75


def test_opening_closing_derived_from_raw_snapshots(session: Session, write_csv: CsvWriter) -> None:
    import_matches(session, write_csv("m.csv", [match_row()]))
    import_odds(
        session,
        write_csv(
            "o.csv",
            [
                odds_row(kind="", captured_at="2025-03-01T06:00:00Z", odds_a=1.60, odds_b=2.30),
                odds_row(kind="", captured_at="2025-03-01T08:00:00Z", odds_a=1.70, odds_b=2.10),
                odds_row(kind="", captured_at="2025-03-01T09:59:00Z", odds_a=1.85, odds_b=1.95),
            ],
        ),
    )
    df = load_opening_closing_odds(session)
    assert len(df) == 1
    row = df.iloc[0]
    assert (row.open_odds_a, row.close_odds_a) == (1.60, 1.85)


def test_load_matches_is_chronological(session: Session, write_csv: CsvWriter) -> None:
    import_matches(
        session,
        write_csv(
            "m.csv",
            [
                match_row(match_id="late", start_time="2025-03-01T12:00:00Z"),
                match_row(match_id="early", start_time="2025-03-01T09:00:00Z"),
            ],
        ),
    )
    assert list(load_matches(session)["external_id"]) == ["early", "late"]


def test_rejects_file_written(session: Session, write_csv: CsvWriter, tmp_path: Path) -> None:
    report = import_matches(session, write_csv("m.csv", [match_row(winner="B")]))
    out = tmp_path / "rejects.csv"
    report.write_rejects(out)
    assert "winner is B" in out.read_text(encoding="utf-8")
