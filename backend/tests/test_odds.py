"""Odds conversion and margin-removal methods."""

import pytest

from spinedge.odds import (
    implied_probability,
    overround,
    probability_to_odds,
    remove_margin,
    remove_margin_two_way,
)

METHODS = ["proportional", "power", "shin"]


def test_implied_and_back() -> None:
    assert implied_probability(2.5) == pytest.approx(0.4)
    assert probability_to_odds(0.4) == pytest.approx(2.5)


@pytest.mark.parametrize("bad", [1.0, 0.5, -2.0])
def test_implied_rejects_invalid_odds(bad: float) -> None:
    with pytest.raises(ValueError):
        implied_probability(bad)


def test_overround() -> None:
    assert overround([2.0, 2.0]) == pytest.approx(0.0)
    assert overround([1.90, 1.90]) == pytest.approx(2 / 1.9 - 1)


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("odds", [(1.90, 1.90), (1.25, 3.80), (1.05, 9.0), (2.1, 3.4, 3.5)])
def test_fair_probabilities_sum_to_one(method: str, odds: tuple[float, ...]) -> None:
    probs = remove_margin(list(odds), method)  # type: ignore[arg-type]
    assert sum(probs) == pytest.approx(1.0, abs=1e-9)
    assert all(0 < p < 1 for p in probs)


@pytest.mark.parametrize("method", METHODS)
def test_fair_market_is_unchanged(method: str) -> None:
    p_a, p_b = remove_margin_two_way(1.25, 5.0, method)  # type: ignore[arg-type]
    assert (p_a, p_b) == pytest.approx((0.8, 0.2))


@pytest.mark.parametrize("method", METHODS)
def test_symmetric_market_gives_half(method: str) -> None:
    assert remove_margin_two_way(1.87, 1.87, method) == pytest.approx((0.5, 0.5))  # type: ignore[arg-type]


@pytest.mark.parametrize("method", ["power", "shin"])
def test_longshot_shaded_more_than_proportional(method: str) -> None:
    prop = remove_margin([1.20, 4.50], "proportional")
    other = remove_margin([1.20, 4.50], method)  # type: ignore[arg-type]
    assert other[1] < prop[1]  # longshot gets lower fair probability
    assert other[0] > prop[0]


def test_unknown_method() -> None:
    with pytest.raises(ValueError):
        remove_margin([1.9, 1.9], "magic")  # type: ignore[arg-type]
