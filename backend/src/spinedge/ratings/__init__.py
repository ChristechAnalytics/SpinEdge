"""Player rating systems (Elo now, Glicko-2 later) behind a common interface."""

from spinedge.ratings.base import MatchResult, RatingSystem
from spinedge.ratings.elo import Elo, EloConfig, expected_score

__all__ = ["Elo", "EloConfig", "MatchResult", "RatingSystem", "expected_score"]
