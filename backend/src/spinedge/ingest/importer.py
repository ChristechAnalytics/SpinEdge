"""Validate CSV files and load them into the database.

Behaviour
---------
* Each row is validated on its own; bad rows are collected as :class:`Reject`
  records (with the CSV line number and a readable reason) instead of
  aborting the whole import.
* Imports are idempotent: matches are keyed by ``match_id`` and odds by
  ``(match, bookmaker, kind)`` for opening/closing or
  ``(match, bookmaker, captured_at)`` for intermediate snapshots. Re-running
  the same file updates rows in place.
* Odds captured at or after the match start are rejected: they would leak
  in-play information into a pre-match model.
* Everything from one file is written in a single transaction.
"""

from __future__ import annotations

import csv
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, insert, select, update
from sqlalchemy.orm import Session

from spinedge.db.models import (
    Competition,
    Match,
    MatchSet,
    OddsKind,
    OddsSnapshot,
    Player,
)
from spinedge.ingest.row_schemas import MatchRow, OddsRow
from spinedge.timeutils import utcnow

MATCH_REQUIRED_COLUMNS = frozenset(
    {"match_id", "start_time", "competition", "player_a", "player_b"}
)
ODDS_REQUIRED_COLUMNS = frozenset({"match_id", "bookmaker", "odds_a", "odds_b", "captured_at"})


@dataclass(frozen=True)
class Reject:
    """A CSV row that failed validation."""

    file: str
    line: int
    match_id: str
    reason: str


@dataclass
class ImportReport:
    """Outcome of importing one CSV file."""

    file: str
    inserted: int = 0
    updated: int = 0
    rejects: list[Reject] = field(default_factory=list)

    @property
    def total_rows(self) -> int:
        """Rows read from the file (excluding the header)."""
        return self.inserted + self.updated + len(self.rejects)

    def summary(self) -> str:
        """One-line human-readable summary."""
        return (
            f"{self.file}: {self.total_rows} rows -> {self.inserted} inserted, "
            f"{self.updated} updated, {len(self.rejects)} rejected"
        )

    def write_rejects(self, path: Path) -> None:
        """Write rejected rows to ``path`` as CSV (no-op when there are none)."""
        if not self.rejects:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["file", "line", "match_id", "reason"])
            for r in self.rejects:
                writer.writerow([r.file, r.line, r.match_id, r.reason])


class CsvFormatError(ValueError):
    """Raised when a CSV file is missing required columns."""


def _read_rows(path: Path, required: frozenset[str]) -> Iterator[tuple[int, dict[str, str]]]:
    """Yield ``(line_number, row)`` pairs, checking the header first."""
    with path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        header = {h.strip() for h in (reader.fieldnames or [])}
        missing = required - header
        if missing:
            raise CsvFormatError(f"{path.name} is missing columns: {', '.join(sorted(missing))}")
        for row in reader:
            # reader.line_num is the physical line of the last line read.
            yield reader.line_num, {(k or "").strip(): v for k, v in row.items()}


def _format_validation_error(exc: ValidationError) -> str:
    """Compress a Pydantic error into a single readable sentence."""
    parts = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err["loc"])
        msg = err["msg"].removeprefix("Value error, ")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


_CHUNK = 500
"""Batch size for ``IN (...)`` clauses (SQLite allows ~32k parameters)."""


def _normalise(name: str) -> str:
    return " ".join(name.split()).casefold()


def _ensure_entities(
    session: Session, rows: list[MatchRow]
) -> tuple[dict[str, int], dict[str, int]]:
    """Create any players/competitions not yet stored; return key -> id maps."""
    players = dict(session.execute(select(Player.external_id, Player.id)).all())
    comps = dict(session.execute(select(Competition.external_id, Competition.id)).all())

    new_players: dict[str, str] = {}
    new_comps: dict[str, tuple[str, str]] = {}
    for row in rows:
        for key, name in ((row.player_a_key, row.player_a), (row.player_b_key, row.player_b)):
            if key not in players:
                new_players.setdefault(key, name)
        comp_key = _normalise(row.competition)
        if comp_key not in comps:
            new_comps.setdefault(comp_key, (row.competition, row.competition_type.value))

    if new_players:
        session.execute(
            insert(Player),
            [{"external_id": k, "name": n, "created_at": utcnow()} for k, n in new_players.items()],
        )
        players = dict(session.execute(select(Player.external_id, Player.id)).all())
    if new_comps:
        session.execute(
            insert(Competition),
            [{"external_id": k, "name": n, "kind": t} for k, (n, t) in new_comps.items()],
        )
        comps = dict(session.execute(select(Competition.external_id, Competition.id)).all())
    return players, comps


def _validate_match_rows(path: Path, report: ImportReport) -> list[MatchRow]:
    """Parse and validate every row, recording rejects. Returns the valid rows."""
    valid: list[MatchRow] = []
    seen: set[str] = set()
    for line, raw in _read_rows(path, MATCH_REQUIRED_COLUMNS):
        match_id = (raw.get("match_id") or "").strip()
        try:
            row = MatchRow.model_validate(raw)
        except ValidationError as exc:
            report.rejects.append(Reject(path.name, line, match_id, _format_validation_error(exc)))
            continue
        if row.match_id in seen:
            report.rejects.append(
                Reject(path.name, line, row.match_id, "duplicate match_id in this file")
            )
            continue
        seen.add(row.match_id)
        valid.append(row)
    return valid


def import_matches(session: Session, path: Path) -> ImportReport:
    """Validate ``matches.csv`` and upsert its rows.

    All rows are validated first; valid rows are then written with bulk
    statements (new matches inserted, known matches updated, and their set
    scores replaced) inside one transaction.

    Args:
        session: Open session; committed on success, rolled back on error.
        path: CSV file in the format documented in :mod:`spinedge.ingest.row_schemas`.
    """
    report = ImportReport(file=path.name)
    rows = _validate_match_rows(path, report)

    try:
        players, comps = _ensure_entities(session, rows)
        existing = dict(session.execute(select(Match.external_id, Match.id)).all())
        now = utcnow()

        to_insert: list[dict[str, Any]] = []
        to_update: list[dict[str, Any]] = []
        for row in rows:
            a_id, b_id = players[row.player_a_key], players[row.player_b_key]
            values: dict[str, Any] = {
                "external_id": row.match_id,
                "competition_id": comps[_normalise(row.competition)],
                "start_time": row.start_time,
                "player_a_id": a_id,
                "player_b_id": b_id,
                "best_of": row.best_of,
                "status": row.status.value,
                "winner_id": None if row.winner is None else (a_id if row.winner == "A" else b_id),
                "sets_a": row.sets_a,
                "sets_b": row.sets_b,
                "updated_at": now,
            }
            if row.match_id in existing:
                to_update.append({"id": existing[row.match_id], **values})
            else:
                to_insert.append(values)

        if to_insert:
            session.execute(insert(Match), to_insert)
        if to_update:
            session.execute(update(Match), to_update)  # bulk UPDATE by primary key
        report.inserted, report.updated = len(to_insert), len(to_update)

        # Replace set scores of every match in the file.
        ids = dict(session.execute(select(Match.external_id, Match.id)).all())
        updated_ids = [u["id"] for u in to_update]
        for start in range(0, len(updated_ids), _CHUNK):
            chunk = updated_ids[start : start + _CHUNK]
            session.execute(delete(MatchSet).where(MatchSet.match_id.in_(chunk)))
        set_rows = [
            {"match_id": ids[row.match_id], "set_number": i, "points_a": a, "points_b": b}
            for row in rows
            for i, (a, b) in enumerate(row.point_scores, start=1)
        ]
        if set_rows:
            session.execute(insert(MatchSet), set_rows)
        session.commit()
    except Exception:
        session.rollback()
        raise
    # Bulk statements bypass the identity map; make sure later reads are fresh.
    session.expire_all()
    return report


def _odds_key(row: OddsRow, match_pk: int) -> tuple[int, str, str, datetime | None]:
    """Upsert key: one opening/closing per bookmaker, intermediates by timestamp."""
    if row.kind == OddsKind.INTERMEDIATE:
        return (match_pk, row.bookmaker, row.kind, row.captured_at)
    return (match_pk, row.bookmaker, row.kind, None)


def import_odds(session: Session, path: Path) -> ImportReport:
    """Validate ``odds.csv`` and upsert its snapshots.

    Rows are rejected when the match is unknown (import matches first) or
    when ``captured_at`` is not strictly before the match start.
    """
    report = ImportReport(file=path.name)
    matches = {
        ext: (pk, start)
        for ext, pk, start in session.execute(select(Match.external_id, Match.id, Match.start_time))
    }
    existing: dict[tuple[int, str, str, datetime | None], int] = {}
    stored_rows = session.execute(
        select(
            OddsSnapshot.id,
            OddsSnapshot.match_id,
            OddsSnapshot.bookmaker,
            OddsSnapshot.kind,
            OddsSnapshot.captured_at,
        )
    )
    for pk, m_pk, bookmaker, kind, captured_at in stored_rows:
        key_time = captured_at if kind == OddsKind.INTERMEDIATE else None
        existing[(m_pk, bookmaker, kind, key_time)] = pk
    seen: set[tuple[int, str, str, datetime | None]] = set()
    new_rows: list[dict[str, object]] = []
    changed_rows: list[dict[str, object]] = []

    try:
        for line, raw in _read_rows(path, ODDS_REQUIRED_COLUMNS):
            match_id = (raw.get("match_id") or "").strip()
            try:
                row = OddsRow.model_validate(raw)
            except ValidationError as exc:
                report.rejects.append(
                    Reject(path.name, line, match_id, _format_validation_error(exc))
                )
                continue

            found = matches.get(row.match_id)
            if found is None:
                report.rejects.append(
                    Reject(path.name, line, row.match_id, "unknown match_id (import matches first)")
                )
                continue
            match_pk, start_time = found
            if row.captured_at >= start_time:
                report.rejects.append(
                    Reject(
                        path.name,
                        line,
                        row.match_id,
                        f"odds captured at {row.captured_at.isoformat()} are not before the "
                        f"match start {start_time.isoformat()} (in-play odds are not allowed)",
                    )
                )
                continue

            key = _odds_key(row, match_pk)
            if key in seen:
                report.rejects.append(
                    Reject(path.name, line, row.match_id, f"duplicate {row.kind} odds row in file")
                )
                continue
            seen.add(key)

            values = {"odds_a": row.odds_a, "odds_b": row.odds_b, "captured_at": row.captured_at}
            snap_pk = existing.get(key)
            if snap_pk is None:
                new_rows.append(
                    {
                        "match_id": match_pk,
                        "bookmaker": row.bookmaker,
                        "kind": row.kind.value,
                        **values,
                    }
                )
            else:
                changed_rows.append({"id": snap_pk, **values})

        # Bulk statements: far faster than one ORM object per snapshot.
        if new_rows:
            session.execute(insert(OddsSnapshot), new_rows)
        if changed_rows:
            session.execute(update(OddsSnapshot), changed_rows)
        report.inserted, report.updated = len(new_rows), len(changed_rows)
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.expire_all()
    return report
