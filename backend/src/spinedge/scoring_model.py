"""Closed-form win probabilities under an i.i.d. point model.

If player A wins each point independently with probability ``p``, these
functions give the exact probability of winning a set and a match. Used by the
synthetic data generator to produce "true" probabilities, and useful later for
converting point-level strength into match odds.
"""

from __future__ import annotations

from math import comb

from spinedge.ingest.scores import SET_POINTS, sets_needed


def set_win_prob(p: float) -> float:
    """Probability of winning an 11-point set (win by 2) given point probability ``p``."""
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"p must be in [0, 1], got {p}")
    q = 1.0 - p
    n = SET_POINTS
    # Win n-k for k = 0 .. n-2: last point won, opponent has k of the first n-1+k.
    direct = sum(comb(n - 1 + k, k) * p**n * q**k for k in range(n - 1))
    # Reach 10-10, then win two points in a row before the opponent does.
    deuce_reach = comb(2 * (n - 1), n - 1) * (p * q) ** (n - 1)
    deuce_win = p * p / (p * p + q * q) if p * p + q * q > 0 else 0.0
    return direct + deuce_reach * deuce_win


def match_win_prob_from_set(s: float, best_of: int = 5) -> float:
    """Probability of winning a best-of-``best_of`` match given set probability ``s``."""
    n = sets_needed(best_of)
    return sum(comb(n - 1 + k, k) * s**n * (1.0 - s) ** k for k in range(n))


def match_win_prob(p: float, best_of: int = 5) -> float:
    """Probability of winning a match given point probability ``p``."""
    return match_win_prob_from_set(set_win_prob(p), best_of)
