"""Row-level validation of matches.csv and odds.csv."""

from datetime import datetime

import pytest
from pydantic import ValidationError

from spinedge.db.models import MatchStatus
from spinedge.ingest.row_schemas import MatchRow, OddsRow
from tests.conftest import match_row, odds_row


def test_valid_match_row_derives_set_counts() -> None:
    row = MatchRow.model_validate(match_row())
    assert (row.sets_a, row.sets_b) == (3, 1)
    assert row.point_scores[0] == (11, 9)
    assert row.start_time == datetime(2025, 3, 1, 10, 0)  # naive UTC


def test_timezone_offset_converted_to_utc() -> None:
    row = MatchRow.model_validate(match_row(start_time="2025-03-01T12:00:00+02:00"))
    assert row.start_time == datetime(2025, 3, 1, 10, 0)


def test_blank_cells_are_missing_values() -> None:
    row = MatchRow.model_validate(match_row(player_a_id="", sets_a="", sets_b=""))
    assert row.player_a_id is None


def test_set_counts_only_is_accepted() -> None:
    row = MatchRow.model_validate(match_row(set_scores="", sets_a=1, sets_b=3, winner="B"))
    assert row.point_scores == []


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"player_b": "  alice   ACE "}, "same player"),
        ({"winner": "B"}, "winner is B"),
        ({"winner": ""}, "needs a winner"),
        ({"set_scores": "11-9,11-10,11-7"}, "impossible score"),
        ({"set_scores": "", "sets_a": 3, "sets_b": 3}, "not a finished"),
        ({"sets_a": 3, "sets_b": 2}, "disagree"),
        ({"status": "scheduled"}, "cannot have a winner"),
        ({"status": "walkover"}, "walkover cannot have scores"),
        ({"best_of": 4}, "best_of"),
        ({"start_time": "yesterday"}, "start_time"),
    ],
)
def test_invalid_match_rows(overrides: dict[str, object], fragment: str) -> None:
    with pytest.raises(ValidationError, match=fragment):
        MatchRow.model_validate(match_row(**overrides))


def test_scheduled_match_without_result() -> None:
    row = MatchRow.model_validate(match_row(status="SCHEDULED", winner="", set_scores=""))
    assert row.status == MatchStatus.SCHEDULED


def test_player_ids_take_precedence_over_names() -> None:
    # Same name, different source ids: two different players.
    row = MatchRow.model_validate(
        match_row(player_b="Alice Ace", player_a_id="p1", player_b_id="p2")
    )
    assert row.player_a_key != row.player_b_key


def test_valid_odds_row() -> None:
    row = OddsRow.model_validate(odds_row())
    assert row.odds_a == 1.80


@pytest.mark.parametrize(
    "overrides",
    [
        {"odds_a": 1.0},  # must be > 1
        {"odds_a": "abc"},
        {"odds_a": 1.2, "odds_b": 1.2},  # implied sum 1.67: not a real market
        {"odds_a": 3.0, "odds_b": 3.0},  # implied sum 0.67: likely wrong format
        {"kind": "live"},
    ],
)
def test_invalid_odds_rows(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        OddsRow.model_validate(odds_row(**overrides))
