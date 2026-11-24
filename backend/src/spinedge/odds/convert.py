"""Conversions between decimal odds and probabilities."""

from __future__ import annotations

from collections.abc import Sequence


def implied_probability(decimal_odds: float) -> float:
    """Raw implied probability of decimal odds (includes the bookmaker margin).

    >>> implied_probability(2.0)
    0.5
    """
    if decimal_odds <= 1.0:
        raise ValueError(f"Decimal odds must be > 1.0, got {decimal_odds}")
    return 1.0 / decimal_odds


def probability_to_odds(probability: float) -> float:
    """Fair decimal odds for a probability in (0, 1].

    >>> probability_to_odds(0.25)
    4.0
    """
    if not 0.0 < probability <= 1.0:
        raise ValueError(f"Probability must be in (0, 1], got {probability}")
    return 1.0 / probability


def overround(decimal_odds: Sequence[float]) -> float:
    """Bookmaker margin of a market: sum of implied probabilities minus 1.

    A fair market returns 0.0; a typical 1.90/1.90 line returns ~0.0526.
    """
    if len(decimal_odds) < 2:
        raise ValueError("A market needs at least two outcomes")
    return sum(implied_probability(o) for o in decimal_odds) - 1.0
