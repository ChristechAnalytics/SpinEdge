"""Pydantic response models (they also drive the OpenAPI docs at /docs).

Probabilities are always for player A, between 0 and 1. ``edge`` values are
in probability points (0.05 = 5 points). Times are UTC ISO strings.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from spinedge.analyst.schemas import AnalystView


class PlayerRef(BaseModel):
    id: int
    name: str


class MatchSummary(BaseModel):
    id: int
    start_time: datetime
    competition: str
    status: str
    player_a: PlayerRef
    player_b: PlayerRef
    winner: Literal["A", "B"] | None = None
    sets_a: int | None = None
    sets_b: int | None = None
    model_prob_a: float | None = Field(None, description="Out-of-sample model probability")
    market_prob_a: float | None = Field(
        None, description="Margin-free consensus from the latest pre-match odds"
    )
    edge_a: float | None = Field(None, description="model - market for A (probability points)")
    prob_a: float | None = Field(
        None, description="SpinEdge's displayed probability: the model, else the rating estimate"
    )
    prob_source: Literal["model", "rating"] | None = None
    state: Literal["upcoming", "awaiting_result", "finished", "cancelled"] = "finished"
    odds_a: float | None = Field(None, description="Best latest pre-start price for A")
    odds_b: float | None = Field(None, description="Best latest pre-start price for B")
    bookmakers: int | None = None
    value_side: Literal["A", "B"] | None = Field(
        None, description="Side the model rates 3+ points above the market with a positive return"
    )
    value_edge: float | None = Field(None, description="Model minus market for that side (points)")
    value_price: float | None = Field(None, description="Best price for that side")
    value_ev: float | None = Field(
        None, description="Expected return per unit staked at that price"
    )


class MatchList(BaseModel):
    items: list[MatchSummary]
    total: int
    competitions: list[str]
    dataset: str
    now: datetime


class PlayerRow(BaseModel):
    """One player in the rankings."""

    id: int
    name: str
    elo: float
    rank: int | None = Field(None, description="Rating rank among players with 5+ results")
    played: int
    wins: int
    losses: int
    win_rate: float | None
    form: list[bool] = Field(description="Last 5 results, oldest first")
    competition: str
    last_played: datetime | None
    next_match_id: int | None
    next_match_time: datetime | None


class PlayerList(BaseModel):
    items: list[PlayerRow]
    total: int
    ranked: int


class SetScore(BaseModel):
    number: int
    points_a: int
    points_b: int


class OddsPoint(BaseModel):
    bookmaker: str
    kind: str
    captured_at: datetime
    odds_a: float
    odds_b: float
    fair_prob_a: float


class FactorRow(BaseModel):
    """One pre-match input, side by side, and which player it favours."""

    key: str
    label: str
    value_a: float | None
    value_b: float | None
    format: Literal["rating", "pct", "count", "days"]
    favours: Literal["A", "B", "even"] | None


class HeadToHeadMatch(BaseModel):
    id: int
    start_time: datetime
    winner_name: str | None
    score: str | None


class Prediction(BaseModel):
    match_id: int
    model_prob_a: float | None
    elo_prob_a: float
    market_open_prob_a: float | None
    market_latest_prob_a: float | None
    edge_a: float | None
    displayed_prob_a: float | None = Field(
        None,
        description="What the UI shows: the model, plus the analyst adjustment only if enabled",
    )
    llm_adjustment_enabled: bool


class MatchDetail(BaseModel):
    match: MatchSummary
    best_of: int
    sets: list[SetScore]
    prediction: Prediction
    factors: list[FactorRow]
    odds: list[OddsPoint]
    head_to_head: list[HeadToHeadMatch]
    dataset: str


class RatingPoint(BaseModel):
    time: datetime
    elo: float


class PlayerMatch(BaseModel):
    id: int
    start_time: datetime
    opponent: PlayerRef
    won: bool | None
    score: str | None
    status: str


class PlayerProfile(BaseModel):
    player: PlayerRef
    rank: int | None = None
    ranked_players: int = 0
    competition: str = ""
    elo: float
    matches_played: int
    wins: int
    losses: int
    win_rate: float | None
    set_win_pct: float | None
    form_last10: list[bool]
    rating_history: list[RatingPoint]
    recent_matches: list[PlayerMatch]
    upcoming: list[MatchSummary] = Field(default_factory=list)


class ModelMetrics(BaseModel):
    name: str
    label: str
    log_loss: float
    brier: float
    accuracy: float
    ece: float


class CalibrationBin(BaseModel):
    model: str
    mean_pred: float
    observed: float
    count: int


class RoiPoint(BaseModel):
    time: datetime
    cumulative_profit: float
    bets: int


class BettingSummary(BaseModel):
    bets: int
    roi: float | None
    roi_ci_low: float | None
    roi_ci_high: float | None
    clv: float | None
    max_drawdown: float
    edge_threshold: float


class HistoryRow(BaseModel):
    id: int
    start_time: datetime
    player_a: str
    player_b: str
    model_prob_a: float
    market_prob_a: float | None
    a_won: bool


class TrackRecord(BaseModel):
    dataset: str
    matches: int
    metrics: list[ModelMetrics]
    calibration: list[CalibrationBin]
    roi: list[RoiPoint]
    betting: BettingSummary | None
    history: list[HistoryRow]
    confidence_bands: list[ConfidenceBand] = Field(default_factory=list)


class ConfidenceBand(BaseModel):
    """Matches where SpinEdge gave its favourite between ``low`` and ``high``."""

    low: float
    high: float
    matches: int
    predicted: float
    """Average probability SpinEdge gave its favourite in this band."""
    favourite_won: float
    """Share of these matches the favourite actually won."""


class AnalystResponse(BaseModel):
    """An AI-generated analysis. Always labelled as such in the UI."""

    match_id: int
    ai_generated: Literal[True] = True
    status: Literal["ok", "refused", "invalid", "error", "none"]
    provider: str
    model: str
    prompt_version: str
    created_at: datetime | None = None
    view: AnalystView | None = None
    error: str | None = None
    model_prob_a: float | None = None
    adjusted_prob_a: float | None = None
    displayed_prob_a: float | None = None
    llm_adjustment_enabled: bool
    as_of_minutes: int
    research: ResearchInfo | None = None
    web_research_unavailable: str | None = Field(
        None, description="Why web research can't run for this match (None = it can)"
    )


class WebSourceOut(BaseModel):
    title: str
    url: str


class ResearchInfo(BaseModel):
    """Web research gathered before the match (AI with Google Search). Unverified."""

    status: str
    searched_at: datetime
    findings: str | None
    sources: list[WebSourceOut]
    queries: list[str]
    error: str | None
