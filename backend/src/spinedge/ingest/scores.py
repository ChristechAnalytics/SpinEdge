"""Parsing and validating table tennis set scores.

Rules (ITTF): a set is won by the first player to 11 points with a lead of at
least 2; from 10-10 play continues until one player leads by exactly 2. A
best-of-N match ends as soon as one player wins ``N // 2 + 1`` sets.
"""

from __future__ import annotations

import re

SET_POINTS = 11
_SET_RE = re.compile(r"^\s*(\d{1,2})\s*[-:]\s*(\d{1,2})\s*$")


class ScoreError(ValueError):
    """Raised when a score string or score combination is invalid."""


def sets_needed(best_of: int) -> int:
    """Sets required to win a best-of-``best_of`` match."""
    return best_of // 2 + 1


def parse_set_scores(text: str) -> list[tuple[int, int]]:
    """Parse ``"11-9,8-11,11-7"`` into ``[(11, 9), (8, 11), (11, 7)]``.

    Separators between sets may be commas or semicolons; within a set ``-`` or
    ``:``. Scores are from player A's perspective.
    """
    parts = [p for p in re.split(r"[;,]", text) if p.strip()]
    if not parts:
        raise ScoreError("set_scores is empty")
    scores: list[tuple[int, int]] = []
    for part in parts:
        m = _SET_RE.match(part)
        if not m:
            raise ScoreError(f"cannot parse set score {part.strip()!r}")
        scores.append((int(m.group(1)), int(m.group(2))))
    return scores


def is_complete_set(a: int, b: int) -> bool:
    """True if ``a``-``b`` is a legal finished set score."""
    hi, lo = max(a, b), min(a, b)
    if hi < SET_POINTS:
        return False
    if hi == SET_POINTS:
        return lo <= SET_POINTS - 2
    return hi - lo == 2


def is_possible_partial_set(a: int, b: int) -> bool:
    """True if ``a``-``b`` can occur mid-set (used for retirements)."""
    if is_complete_set(a, b):
        return False
    hi, lo = max(a, b), min(a, b)
    if hi < SET_POINTS:
        return True
    # Past 10-10 the lead can be at most 1 while the set is still running.
    return lo >= SET_POINTS - 1 and hi - lo <= 1


def validate_set_scores(
    scores: list[tuple[int, int]], best_of: int, *, allow_unfinished: bool = False
) -> tuple[int, int]:
    """Check a sequence of set scores and return the sets won ``(sets_a, sets_b)``.

    Args:
        scores: Per-set points from A's perspective.
        best_of: Match format (1, 3, 5 or 7).
        allow_unfinished: Accept a match that stopped early (retirement): the
            last set may be partial and nobody needs to have reached the target.

    Raises:
        ScoreError: if any set is illegal, sets continue after the match was
            decided, or a finished match has no winner.
    """
    target = sets_needed(best_of)
    sets_a = sets_b = 0
    for i, (a, b) in enumerate(scores, start=1):
        if sets_a == target or sets_b == target:
            raise ScoreError(f"set {i} was played after the match was already decided")
        is_last = i == len(scores)
        if is_complete_set(a, b):
            if a > b:
                sets_a += 1
            else:
                sets_b += 1
        elif allow_unfinished and is_last and is_possible_partial_set(a, b):
            continue
        else:
            raise ScoreError(f"set {i} has an impossible score {a}-{b}")

    if not allow_unfinished and target not in (sets_a, sets_b):
        raise ScoreError(
            f"match is incomplete: {sets_a}-{sets_b} in sets but best of {best_of} "
            f"needs {target} to win"
        )
    return sets_a, sets_b
