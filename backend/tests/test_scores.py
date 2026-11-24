"""Set-score parsing and legality rules."""

import pytest

from spinedge.ingest.scores import (
    ScoreError,
    is_complete_set,
    parse_set_scores,
    validate_set_scores,
)


def test_parse_accepts_common_separators() -> None:
    assert parse_set_scores("11-9, 8:11;11-7") == [(11, 9), (8, 11), (11, 7)]


@pytest.mark.parametrize("text", ["", "11-9,abc", "11--9", "111-9"])
def test_parse_rejects_garbage(text: str) -> None:
    with pytest.raises(ScoreError):
        parse_set_scores(text)


@pytest.mark.parametrize(
    ("a", "b", "ok"),
    [
        (11, 0, True),
        (11, 9, True),
        (9, 11, True),
        (12, 10, True),
        (15, 13, True),
        (11, 10, False),  # must win by two
        (13, 10, False),  # after deuce the margin is exactly two
        (10, 8, False),  # nobody reached 11
        (12, 9, False),  # would have ended at 11-9
    ],
)
def test_complete_set_rules(a: int, b: int, ok: bool) -> None:
    assert is_complete_set(a, b) is ok


def test_valid_best_of_five() -> None:
    assert validate_set_scores([(11, 9), (8, 11), (11, 7), (11, 5)], 5) == (3, 1)


def test_set_after_match_decided_is_rejected() -> None:
    with pytest.raises(ScoreError, match="already decided"):
        validate_set_scores([(11, 1), (11, 2), (11, 3), (5, 11)], 5)


def test_incomplete_match_is_rejected() -> None:
    with pytest.raises(ScoreError, match="incomplete"):
        validate_set_scores([(11, 1), (11, 2)], 5)


def test_retirement_allows_partial_last_set() -> None:
    assert validate_set_scores([(11, 5), (4, 7)], 5, allow_unfinished=True) == (1, 0)


def test_retirement_rejects_impossible_partial_set() -> None:
    with pytest.raises(ScoreError):
        validate_set_scores([(11, 5), (14, 10)], 5, allow_unfinished=True)
