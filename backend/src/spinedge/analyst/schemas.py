"""Input and output contracts for the LLM analyst.

The input is built entirely by the backend from our own data
(:mod:`spinedge.analyst.context`); nothing is scraped. The output is
requested as strict JSON (structured outputs) and validated again with
Pydantic before it is stored or shown.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_ADJUSTMENT_PP = 5.0
"""Largest allowed adjustment to the model probability, in percentage points."""

# --- input -------------------------------------------------------------------


class PlayerContext(BaseModel):
    """Pre-match facts about one player (all computed before the match starts)."""

    name: str
    elo: float
    rated_matches: int
    form_last5: float | None = None
    form_last10: float | None = None
    form_last20: float | None = None
    set_win_pct_last20: float | None = None
    matches_today: int
    matches_last_24h: int
    rest_days: float | None = None


class OddsMove(BaseModel):
    """Opening vs latest pre-decision odds for one bookmaker."""

    bookmaker: str
    opening_odds_a: float
    opening_odds_b: float
    opening_captured_at: str
    latest_odds_a: float
    latest_odds_b: float
    latest_captured_at: str
    opening_fair_prob_a: float
    latest_fair_prob_a: float
    move_pp: float
    """Change in A's margin-free probability, percentage points (+ = towards A)."""
    hours_before_start_of_latest: float
    margin_pct: float
    """Bookmaker margin of the latest line, percent."""


class MarketContext(BaseModel):
    """Margin-free market view at decision time."""

    available: bool
    bookmakers: int = 0
    consensus_opening_prob_a: float | None = None
    consensus_latest_prob_a: float | None = None
    consensus_move_pp: float | None = None
    moves: list[OddsMove] = Field(default_factory=list)


class RecentMatch(BaseModel):
    """One earlier match of a player, from that player's side."""

    date_utc: str
    opponent: str
    opponent_rating: float
    """Opponent's rating before that match."""
    result: Literal["W", "L"]
    sets: str | None = None
    """Set score from the player's side, e.g. "3-1"."""
    points: str | None = None
    """Point scores per set from the player's side, e.g. "11-8,9-11,11-6"."""


class WebSourceRef(BaseModel):
    title: str
    url: str


class WebResearch(BaseModel):
    """Findings from a web search made before the match. Untrusted; may be wrong."""

    searched_at_utc: str
    findings: str
    sources: list[WebSourceRef] = Field(default_factory=list)


class MatchContext(BaseModel):
    """Everything the analyst is allowed to use for one match."""

    match_id: int
    competition: str
    start_time_utc: str
    as_of_utc: str
    """Decision time: no information after this moment is included."""
    best_of: int
    player_a: PlayerContext
    player_b: PlayerContext
    head_to_head: dict[str, Any]
    model_probability_a: float
    """The statistical model's calibrated probability that A wins (the primary number)."""
    elo_probability_a: float
    market: MarketContext | None
    """Bookmaker odds; None when the prompt version does not use odds."""
    data_gaps: list[str] = Field(default_factory=list)
    notes: str | None = None
    """Optional free-text context supplied by a person. Untrusted; may be wrong."""
    recent_matches_a: list[RecentMatch] | None = None
    """Player A's last matches before the start, newest first (prompts with history)."""
    recent_matches_b: list[RecentMatch] | None = None
    head_to_head_matches: list[RecentMatch] | None = None
    """Earlier meetings, from player A's side, newest first."""
    web_research: WebResearch | None = None
    """Web findings gathered before the match (prompts with web research)."""


# --- output ------------------------------------------------------------------

Direction = Literal["favours_a", "favours_b", "neutral"]
Importance = Literal["low", "medium", "high"]
RiskType = Literal[
    "suspicious_line_movement",
    "small_sample",
    "fatigue",
    "missing_data",
    "model_market_disagreement",
    "other",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KeyFactor(_Strict):
    factor: str = Field(min_length=1)
    direction: Direction
    importance: Importance


class RiskFlag(_Strict):
    type: RiskType
    detail: str = Field(min_length=1)


class Adjustment(_Strict):
    points: float
    """Percentage points added to the model's probability for player A (±5 max)."""
    reasoning: str = Field(min_length=1)

    @field_validator("points")
    @classmethod
    def _bounded(cls, v: float) -> float:
        if abs(v) > MAX_ADJUSTMENT_PP:
            raise ValueError(f"adjustment must be within ±{MAX_ADJUSTMENT_PP:g} points")
        return v


class AnalystView(_Strict):
    """The analyst's structured output."""

    summary: str = Field(min_length=1)
    market_view: str = Field(min_length=1)
    model_vs_market: str = Field(min_length=1)
    key_factors: list[KeyFactor]
    risk_flags: list[RiskFlag]
    confidence: Literal["low", "medium", "high"]
    suggested_adjustment: Adjustment | None


def output_json_schema() -> dict[str, Any]:
    """JSON schema sent to the API as the structured-output format.

    Written by hand rather than generated so it stays within what structured
    outputs accept (every object closed with ``additionalProperties: false``
    and every property required; nullable via ``anyOf``). Numeric bounds are
    enforced by Pydantic after parsing.
    """

    def obj(properties: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        }

    text = {"type": "string"}
    return obj(
        {
            "summary": text,
            "market_view": text,
            "model_vs_market": text,
            "key_factors": {
                "type": "array",
                "items": obj(
                    {
                        "factor": text,
                        "direction": {"type": "string", "enum": list(get_args(Direction))},
                        "importance": {"type": "string", "enum": list(get_args(Importance))},
                    }
                ),
            },
            "risk_flags": {
                "type": "array",
                "items": obj(
                    {"type": {"type": "string", "enum": list(get_args(RiskType))}, "detail": text}
                ),
            },
            "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
            "suggested_adjustment": {
                "anyOf": [obj({"points": {"type": "number"}, "reasoning": text}), {"type": "null"}]
            },
        }
    )
