"""Odds conversion and bookmaker-margin removal."""

from spinedge.odds.convert import implied_probability, overround, probability_to_odds
from spinedge.odds.margin import MarginMethod, remove_margin, remove_margin_two_way

__all__ = [
    "MarginMethod",
    "implied_probability",
    "overround",
    "probability_to_odds",
    "remove_margin",
    "remove_margin_two_way",
]
