"""Pydantic models describing one row of each input CSV.

These models do all *row-local* validation (types, score legality, status
rules). Checks that need the database, such as "odds must be captured before
the match starts", happen in :mod:`spinedge.ingest.importer`.

matches.csv columns
-------------------
=================  ========  ====================================================
column             required  notes
=================  ========  ====================================================
match_id           yes       unique id from your source
start_time         yes       ISO 8601; naive values are treated as UTC
competition        yes       league / tournament name
competition_type   no        ``league`` (default) or ``tournament``
player_a           yes       name
player_b           yes       name
player_a_id        no        source id; used as the identity key when present
player_b_id        no        source id
best_of            no        1, 3, 5 (default) or 7
status             no        completed (default), scheduled, walkover, retired,
                             cancelled
winner             depends   ``A`` or ``B``; required for completed / walkover /
                             retired
set_scores         no        point scores from A's view, e.g. ``11-9,8-11,11-7``
sets_a, sets_b     no        set counts, used when point scores are unavailable
=================  ========  ====================================================

odds.csv columns
----------------
``match_id, bookmaker, odds_a, odds_b, captured_at, kind`` where ``kind`` is
``opening``, ``closing`` or ``intermediate`` (default). Odds are decimal.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from spinedge.db.models import CompetitionKind, MatchStatus, OddsKind
from spinedge.ingest.scores import (
    ScoreError,
    parse_set_scores,
    sets_needed,
    validate_set_scores,
)
from spinedge.timeutils import to_utc_naive

MIN_BOOKSUM = 0.97
"""Lowest accepted sum of implied probabilities (below = likely data error)."""
MAX_BOOKSUM = 1.50
"""Highest accepted sum of implied probabilities (above = likely data error)."""
MAX_ODDS = 1000.0


def player_key(name: str, external_id: str | None) -> str:
    """Stable identity key for a player: the source id, else the normalised name."""
    if external_id:
        return external_id
    return "name:" + " ".join(name.split()).casefold()


class _CsvRow(BaseModel):
    """Shared behaviour: strip strings and treat blank cells as missing."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def _drop_blank_cells(cls, data: Any) -> Any:
        """Remove empty cells so the field default (or ``None``) applies."""
        if isinstance(data, dict):
            return {
                k: v
                for k, v in data.items()
                if k is not None and v is not None and not (isinstance(v, str) and not v.strip())
            }
        return data


class MatchRow(_CsvRow):
    """One validated row of ``matches.csv``."""

    match_id: str = Field(min_length=1)
    start_time: datetime
    competition: str = Field(min_length=1)
    competition_type: CompetitionKind = CompetitionKind.LEAGUE
    player_a: str = Field(min_length=1)
    player_b: str = Field(min_length=1)
    player_a_id: str | None = None
    player_b_id: str | None = None
    best_of: int = 5
    status: MatchStatus = MatchStatus.COMPLETED
    winner: Literal["A", "B"] | None = None
    set_scores: str | None = None
    sets_a: int | None = Field(default=None, ge=0)
    sets_b: int | None = Field(default=None, ge=0)

    point_scores: list[tuple[int, int]] = Field(default_factory=list, exclude=True)
    """Parsed ``set_scores`` (filled in by validation)."""

    @field_validator("start_time")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return to_utc_naive(v)

    @field_validator("best_of")
    @classmethod
    def _best_of(cls, v: int) -> int:
        if v not in (1, 3, 5, 7):
            raise ValueError("best_of must be 1, 3, 5 or 7")
        return v

    @field_validator("competition_type", "status", mode="before")
    @classmethod
    def _lower(cls, v: Any) -> Any:
        return v.lower() if isinstance(v, str) else v

    @field_validator("winner", mode="before")
    @classmethod
    def _upper(cls, v: Any) -> Any:
        return v.upper() if isinstance(v, str) else v

    @property
    def player_a_key(self) -> str:
        """Identity key for player A."""
        return player_key(self.player_a, self.player_a_id)

    @property
    def player_b_key(self) -> str:
        """Identity key for player B."""
        return player_key(self.player_b, self.player_b_id)

    @model_validator(mode="after")
    def _check_consistency(self) -> MatchRow:
        if self.player_a_key == self.player_b_key:
            raise ValueError("player_a and player_b are the same player")

        has_points = self.set_scores is not None
        has_counts = self.sets_a is not None or self.sets_b is not None
        if has_counts and (self.sets_a is None or self.sets_b is None):
            raise ValueError("sets_a and sets_b must be given together")

        if self.status in (MatchStatus.SCHEDULED, MatchStatus.CANCELLED):
            if self.winner is not None or has_points or has_counts:
                raise ValueError(f"a {self.status} match cannot have a winner or scores")
            return self

        if self.winner is None:
            raise ValueError(f"a {self.status} match needs a winner (A or B)")

        if self.status == MatchStatus.WALKOVER:
            if has_points or has_counts:
                raise ValueError("a walkover cannot have scores")
            return self

        unfinished = self.status == MatchStatus.RETIRED
        if self.status == MatchStatus.COMPLETED and not (has_points or has_counts):
            raise ValueError("a completed match needs set_scores or sets_a/sets_b")

        try:
            if has_points:
                assert self.set_scores is not None
                self.point_scores = parse_set_scores(self.set_scores)
                derived = validate_set_scores(
                    self.point_scores, self.best_of, allow_unfinished=unfinished
                )
                if has_counts and (self.sets_a, self.sets_b) != derived:
                    raise ScoreError(
                        f"sets_a/sets_b ({self.sets_a}-{self.sets_b}) disagree with "
                        f"set_scores ({derived[0]}-{derived[1]})"
                    )
                self.sets_a, self.sets_b = derived
            elif has_counts:
                self._check_set_counts(unfinished)
        except ScoreError as exc:
            raise ValueError(str(exc)) from exc

        if self.status == MatchStatus.COMPLETED:
            assert self.sets_a is not None and self.sets_b is not None
            leader = "A" if self.sets_a > self.sets_b else "B"
            if leader != self.winner:
                raise ValueError(
                    f"winner is {self.winner} but the set score is {self.sets_a}-{self.sets_b}"
                )
        return self

    def _check_set_counts(self, unfinished: bool) -> None:
        assert self.sets_a is not None and self.sets_b is not None
        target = sets_needed(self.best_of)
        hi, lo = max(self.sets_a, self.sets_b), min(self.sets_a, self.sets_b)
        if unfinished:
            if hi > target or (hi == target and lo == target):
                raise ScoreError(f"impossible set count {self.sets_a}-{self.sets_b}")
        elif hi != target or lo >= target:
            raise ScoreError(
                f"set count {self.sets_a}-{self.sets_b} is not a finished best of {self.best_of}"
            )


class OddsRow(_CsvRow):
    """One validated row of ``odds.csv``."""

    match_id: str = Field(min_length=1)
    bookmaker: str = Field(min_length=1)
    odds_a: float = Field(gt=1.0, le=MAX_ODDS)
    odds_b: float = Field(gt=1.0, le=MAX_ODDS)
    captured_at: datetime
    kind: OddsKind = OddsKind.INTERMEDIATE

    @field_validator("captured_at")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return to_utc_naive(v)

    @field_validator("kind", mode="before")
    @classmethod
    def _lower(cls, v: Any) -> Any:
        return v.lower() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _check_booksum(self) -> OddsRow:
        booksum = 1.0 / self.odds_a + 1.0 / self.odds_b
        if not MIN_BOOKSUM <= booksum <= MAX_BOOKSUM:
            raise ValueError(
                f"implied probabilities sum to {booksum:.3f}; expected between "
                f"{MIN_BOOKSUM} and {MAX_BOOKSUM} (check odds format / column order)"
            )
        return self
