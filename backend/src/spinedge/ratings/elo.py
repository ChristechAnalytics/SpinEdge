"""Elo ratings for table tennis.

Standard Elo with two optional refinements:

* **Provisional K:** new players use a larger K for their first matches so
  their rating moves quickly to the right level.
* **Margin of victory:** K can be scaled by how dominant the win was in sets
  (a 3-0 moves ratings more than a 3-2). Off by default; Phase 3 can tune it.
"""

from __future__ import annotations

from dataclasses import dataclass

from spinedge.ingest.scores import sets_needed
from spinedge.ratings.base import MatchResult


def expected_score(rating_a: float, rating_b: float, scale: float = 400.0) -> float:
    """Elo win probability of A against B.

    >>> expected_score(1500, 1500)
    0.5
    """
    return 1.0 / (1.0 + float(10.0 ** ((rating_b - rating_a) / scale)))


def margin_multiplier(sets_a: int, sets_b: int, best_of: int, weight: float) -> float:
    """K multiplier for the set margin, averaging ~1 over typical results.

    The set margin is scaled to [0, 1] (1 = whitewash, 0 = deciding set)
    and mapped to ``1 + weight * (scaled - 0.5)``. With ``weight = 0.5`` in a
    best-of-5: 3-0 -> 1.25, 3-1 -> 1.0, 3-2 -> 0.75.
    """
    target = sets_needed(best_of)
    if target <= 1:
        return 1.0
    margin = abs(sets_a - sets_b)
    scaled = (margin - 1) / (target - 1)
    return 1.0 + weight * (scaled - 0.5)


@dataclass(frozen=True)
class EloConfig:
    """Elo parameters."""

    initial_rating: float = 1500.0
    k: float = 32.0
    """K-factor for established players."""
    k_provisional: float = 48.0
    """K-factor during a player's first ``provisional_matches`` matches."""
    provisional_matches: int = 15
    scale: float = 400.0
    margin_weight: float = 0.0
    """Strength of the margin-of-victory adjustment (0 disables it)."""


class Elo:
    """Stateful Elo rating system. Implements :class:`~spinedge.ratings.base.RatingSystem`."""

    def __init__(self, config: EloConfig | None = None) -> None:
        self.config = config or EloConfig()
        self._ratings: dict[int, float] = {}
        self._played: dict[int, int] = {}

    def rating(self, player_id: int) -> float:
        """Current rating (the initial rating for unseen players)."""
        return self._ratings.get(player_id, self.config.initial_rating)

    def matches_played(self, player_id: int) -> int:
        """Number of rated matches played."""
        return self._played.get(player_id, 0)

    def predict(self, player_a: int, player_b: int) -> float:
        """Probability that A beats B."""
        return expected_score(self.rating(player_a), self.rating(player_b), self.config.scale)

    def k_factor(self, player_id: int) -> float:
        """K-factor that applies to the player's next match."""
        if self.matches_played(player_id) < self.config.provisional_matches:
            return self.config.k_provisional
        return self.config.k

    def update(self, player_a: int, player_b: int, result: MatchResult) -> None:
        """Apply a finished match to both players' ratings."""
        cfg = self.config
        p_a = self.predict(player_a, player_b)
        surprise = (1.0 if result.a_won else 0.0) - p_a

        mult = 1.0
        sa, sb = result.sets_a, result.sets_b
        if cfg.margin_weight and sa is not None and sb is not None:
            mult = margin_multiplier(sa, sb, result.best_of, cfg.margin_weight)

        self._ratings[player_a] = self.rating(player_a) + self.k_factor(player_a) * mult * surprise
        self._ratings[player_b] = self.rating(player_b) - self.k_factor(player_b) * mult * surprise
        self._played[player_a] = self.matches_played(player_a) + 1
        self._played[player_b] = self.matches_played(player_b) + 1

    def ratings(self) -> dict[int, float]:
        """Snapshot of all current ratings."""
        return dict(self._ratings)
