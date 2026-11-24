"""Common interface for rating systems.

A rating system is a stateful object that is fed matches **in chronological
order**. For each match the caller first asks for a prediction (using only
past information) and then reports the result. Keeping those two calls
separate is what makes leakage-free feature generation straightforward.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class MatchResult:
    """Outcome of a finished match, from player A's perspective."""

    a_won: bool
    sets_a: int | None = None
    sets_b: int | None = None
    best_of: int = 5


class RatingSystem(Protocol):
    """Anything that can predict a match and learn from its result."""

    def rating(self, player_id: int) -> float:
        """Current rating of a player (the initial rating if never seen)."""
        ...

    def matches_played(self, player_id: int) -> int:
        """Number of rated matches the player has played so far."""
        ...

    def predict(self, player_a: int, player_b: int) -> float:
        """Probability that A beats B, given everything seen so far."""
        ...

    def update(self, player_a: int, player_b: int, result: MatchResult) -> None:
        """Learn from a finished match."""
        ...
