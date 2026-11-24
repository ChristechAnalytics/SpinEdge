"""Removing the bookmaker margin to recover "fair" probabilities.

Three standard methods are provided:

* ``proportional`` (a.k.a. basic normalisation): divide each implied
  probability by their sum. Spreads the margin evenly in relative terms.
* ``power``: find ``k`` with ``sum(pi_i ** k) == 1``. Takes more margin off
  longshots, which better reflects the favourite-longshot bias.
* ``shin``: Shin's (1993) insider-trading model. Also shades longshots; widely
  used as the reference method in the betting-markets literature.

For a two-outcome market without margin all three return the input unchanged.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Literal

from spinedge.odds.convert import implied_probability

MarginMethod = Literal["proportional", "power", "shin"]

_TOL = 1e-12
_MAX_ITER = 200


def remove_margin(
    decimal_odds: Sequence[float], method: MarginMethod = "proportional"
) -> list[float]:
    """Return fair probabilities (summing to 1) for a market's decimal odds.

    Args:
        decimal_odds: Odds for every outcome of the market (all > 1.0).
        method: ``"proportional"``, ``"power"`` or ``"shin"``.

    Raises:
        ValueError: on invalid odds, fewer than two outcomes, or unknown method.
    """
    if len(decimal_odds) < 2:
        raise ValueError("A market needs at least two outcomes")
    implied = [implied_probability(o) for o in decimal_odds]
    booksum = sum(implied)

    if method == "proportional":
        return [p / booksum for p in implied]
    if method == "power":
        return _power(implied, booksum)
    if method == "shin":
        return _shin(implied, booksum)
    raise ValueError(f"Unknown margin method: {method!r}")


def remove_margin_two_way(
    odds_a: float, odds_b: float, method: MarginMethod = "proportional"
) -> tuple[float, float]:
    """Convenience wrapper for a head-to-head market. Returns ``(p_a, p_b)``."""
    p_a, p_b = remove_margin([odds_a, odds_b], method)
    return p_a, p_b


def _power(implied: list[float], booksum: float) -> list[float]:
    """Power method: solve ``sum(p ** k) = 1`` for ``k``."""
    if abs(booksum - 1.0) < _TOL:
        return list(implied)

    def excess(k: float) -> float:
        return float(sum(p**k for p in implied)) - 1.0

    # sum(p**k) is decreasing in k (all p < 1). Bracket the root.
    lo, hi = (1.0, 2.0) if booksum > 1.0 else (0.5, 1.0)
    while excess(hi) > 0:
        hi *= 2.0
    while excess(lo) < 0:
        lo /= 2.0
    k = _bisect(excess, lo, hi, decreasing=True)
    probs = [p**k for p in implied]
    total = sum(probs)
    return [p / total for p in probs]


def _shin(implied: list[float], booksum: float) -> list[float]:
    """Shin method: solve for the insider proportion ``z`` in [0, 1)."""
    if booksum <= 1.0 + _TOL:
        # Shin is undefined without a positive margin; fall back to normalisation.
        return [p / booksum for p in implied]

    def probs_for(z: float) -> list[float]:
        return [
            (math.sqrt(z * z + 4.0 * (1.0 - z) * p * p / booksum) - z) / (2.0 * (1.0 - z))
            for p in implied
        ]

    def excess(z: float) -> float:
        return sum(probs_for(z)) - 1.0

    # excess(0) = sqrt(booksum) - 1 > 0 and the sum falls as z rises.
    z = _bisect(excess, 0.0, 0.999, decreasing=True)
    probs = probs_for(z)
    total = sum(probs)
    return [p / total for p in probs]


def _bisect(f: Callable[[float], float], lo: float, hi: float, *, decreasing: bool) -> float:
    """Find the root of a monotone function on ``[lo, hi]`` by bisection."""
    for _ in range(_MAX_ITER):
        mid = 0.5 * (lo + hi)
        value = f(mid)
        if abs(value) < _TOL or hi - lo < _TOL:
            return mid
        if (value > 0) == decreasing:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
