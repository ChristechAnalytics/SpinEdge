"""ORM models for players, competitions, matches, set scores and odds.

Conventions
-----------
* All datetimes are stored as **naive UTC**. SQLite has no timezone type, so
  inputs are converted to UTC and the tzinfo is stripped at the boundary
  (see :func:`spinedge.timeutils.to_utc_naive`).
* "A" and "B" are the two sides of a match as given by the data source. Every
  per-side value (sets, points, odds) is stored from that fixed perspective.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from spinedge.db.base import Base
from spinedge.timeutils import utcnow


class CompetitionKind(StrEnum):
    """Whether a competition is a recurring league or a one-off tournament."""

    LEAGUE = "league"
    TOURNAMENT = "tournament"


class MatchStatus(StrEnum):
    """Lifecycle state of a match."""

    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    WALKOVER = "walkover"
    RETIRED = "retired"
    CANCELLED = "cancelled"


class OddsKind(StrEnum):
    """Role of an odds snapshot in the pre-match market."""

    OPENING = "opening"
    INTERMEDIATE = "intermediate"
    CLOSING = "closing"


class Player(Base):
    """A table tennis player."""

    __tablename__ = "players"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(128), unique=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    country: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    def __repr__(self) -> str:
        return f"Player(id={self.id}, name={self.name!r})"


class Competition(Base):
    """A league or tournament that matches belong to."""

    __tablename__ = "competitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(128), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(16), default=CompetitionKind.LEAGUE)

    matches: Mapped[list[Match]] = relationship(back_populates="competition")


class Match(Base):
    """A single match between player A and player B."""

    __tablename__ = "matches"
    __table_args__ = (
        CheckConstraint("player_a_id <> player_b_id", name="ck_match_distinct_players"),
        CheckConstraint("best_of IN (1, 3, 5, 7)", name="ck_match_best_of"),
        Index("ix_matches_player_a_time", "player_a_id", "start_time"),
        Index("ix_matches_player_b_time", "player_b_id", "start_time"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    external_id: Mapped[str] = mapped_column(String(128), unique=True)
    competition_id: Mapped[int] = mapped_column(ForeignKey("competitions.id"))
    start_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    player_a_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    player_b_id: Mapped[int] = mapped_column(ForeignKey("players.id"))
    best_of: Mapped[int] = mapped_column(Integer, default=5)
    status: Mapped[str] = mapped_column(String(16), default=MatchStatus.COMPLETED, index=True)
    winner_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    sets_a: Mapped[int | None] = mapped_column(Integer)
    sets_b: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    competition: Mapped[Competition] = relationship(back_populates="matches")
    player_a: Mapped[Player] = relationship(foreign_keys=[player_a_id])
    player_b: Mapped[Player] = relationship(foreign_keys=[player_b_id])
    winner: Mapped[Player | None] = relationship(foreign_keys=[winner_id])
    sets: Mapped[list[MatchSet]] = relationship(
        back_populates="match",
        cascade="all, delete-orphan",
        order_by="MatchSet.set_number",
    )
    odds: Mapped[list[OddsSnapshot]] = relationship(
        back_populates="match",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"Match(id={self.id}, external_id={self.external_id!r}, status={self.status})"


class MatchSet(Base):
    """Point score of one set, from player A's perspective."""

    __tablename__ = "match_sets"
    __table_args__ = (
        UniqueConstraint("match_id", "set_number", name="uq_set_match_number"),
        CheckConstraint("points_a >= 0 AND points_b >= 0", name="ck_set_points_nonneg"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    set_number: Mapped[int] = mapped_column(Integer)
    points_a: Mapped[int] = mapped_column(Integer)
    points_b: Mapped[int] = mapped_column(Integer)

    match: Mapped[Match] = relationship(back_populates="sets")


class OddsSnapshot(Base):
    """Decimal odds for both sides from one bookmaker at one moment before the match.

    Opening and closing odds are snapshots with ``kind`` set accordingly; when a
    source only provides raw timestamped snapshots, opening/closing are derived
    as the earliest/latest pre-match snapshot (see :mod:`spinedge.db.queries`).
    """

    __tablename__ = "odds_snapshots"
    __table_args__ = (
        UniqueConstraint("match_id", "bookmaker", "kind", "captured_at", name="uq_odds_snapshot"),
        CheckConstraint("odds_a > 1.0 AND odds_b > 1.0", name="ck_odds_above_one"),
        Index("ix_odds_match_bookmaker", "match_id", "bookmaker"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"))
    bookmaker: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16), default=OddsKind.INTERMEDIATE)
    odds_a: Mapped[float] = mapped_column(Float)
    odds_b: Mapped[float] = mapped_column(Float)
    captured_at: Mapped[datetime] = mapped_column(DateTime)

    match: Mapped[Match] = relationship(back_populates="odds")


class AnalysisStatus(StrEnum):
    """Outcome of one LLM analyst call."""

    OK = "ok"
    REFUSED = "refused"
    INVALID = "invalid"
    ERROR = "error"


class MatchAnalysis(Base):
    """A cached LLM analyst result, plus what was sent and received (for review).

    One row per (match, prompt version, model, input hash): if the inputs change
    (e.g. new odds arrive) the hash changes and a fresh analysis is made.
    """

    __tablename__ = "match_analyses"
    __table_args__ = (
        UniqueConstraint(
            "match_id", "prompt_version", "model", "input_hash", name="uq_analysis_cache_key"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    prompt_version: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    input_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    context_json: Mapped[str] = mapped_column(Text)
    output_json: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    served_model: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(128))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cache_read_tokens: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MatchInterest(Base):
    """Anonymous count of fans who picked a match.

    No user data is stored: just the match and how many picks it got. The live
    sync fetches results for these matches first, so fans' picks get settled.
    """

    __tablename__ = "match_interest"

    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True
    )
    picks: Mapped[int] = mapped_column(Integer, default=0)
    last_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class MatchResearch(Base):
    """Web research for an upcoming match, gathered by the LLM with Google Search.

    Only ever run before the match starts, so it can't contain the result. The
    latest row per match is fed to the analyst as untrusted context.
    """

    __tablename__ = "match_research"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    findings: Mapped[str | None] = mapped_column(Text)
    sources_json: Mapped[str] = mapped_column(Text, default="[]")
    queries_json: Mapped[str] = mapped_column(Text, default="[]")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
