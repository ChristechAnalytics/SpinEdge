"""Backfill bookmaker prices for past WTT men's singles matches.

The WTT results history has no odds, so the backtest can't compare the model
with the market. OddsPapi keeps past fixtures and their price history:

1. ``/fixtures`` once per men's singles draw over the whole window
   [billable: 1 request per draw, about 84 draws]. Draw ids are reused every
   year, so one call covers every edition in the window.
2. ``/historical-odds`` for every finished fixture [free, but paced at one
   call every 6 seconds]: opening and closing winner prices per bookmaker.
3. Each fixture is linked to its WTT results match (same two players by
   ``wtt:`` key, start within :data:`spinedge.live.history.LINK_WINDOW`) and the prices are written
   as ``odds.csv`` rows for that match, then loaded with the normal importer.

Progress is kept in ``backfill_state.json``, so the command can be stopped and
re-run: draws and fixtures already done are skipped.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from spinedge.ingest.importer import ImportReport, import_odds
from spinedge.ingest.synthetic import ODDS_COLUMNS
from spinedge.live import parse, wtt
from spinedge.live.client import BudgetExceeded, OddsPapiClient, OddsPapiError
from spinedge.live.history import ResultMatch, find_twin, results_index


@dataclass
class BackfillState:
    """Draws fetched and fixtures with their price lines, saved between runs."""

    path: Path
    draws: dict[str, str] = field(default_factory=dict)
    """``<draw id>@<since date>`` -> ISO time it was fetched (an earlier ``since``
    fetches the draw again)."""
    fixtures: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> BackfillState:
        if not path.exists():
            return cls(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(path, data.get("draws", {}), data.get("fixtures", {}))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        payload = {"draws": self.draws, "fixtures": self.fixtures}
        tmp.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(self.path)


@dataclass
class BackfillReport:
    """What one run did."""

    draws_fetched: int = 0
    draws_left: int = 0
    fixtures_found: int = 0
    histories_fetched: int = 0
    histories_left: int = 0
    linked: int = 0
    unlinked: list[str] = field(default_factory=list)
    odds_rows: int = 0
    notes: list[str] = field(default_factory=list)
    imports: list[ImportReport] = field(default_factory=list)


def latest_saved_listing(*raw_dirs: Path) -> list[dict[str, Any]] | None:
    """The newest saved ``/tournaments`` response, so the listing costs nothing."""
    files = [f for d in raw_dirs if d.exists() for f in d.glob("*/*_tournaments_*.json")]
    if not files:
        return None
    newest = max(files, key=lambda f: (f.parent.name, f.name))
    data = json.loads(newest.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else None


def fetch(
    client: OddsPapiClient,
    state: BackfillState,
    listing: list[dict[str, Any]],
    since: datetime,
    now: datetime,
    bookmakers: list[str],
    max_requests: int,
    log: Callable[[str], None] = lambda _: None,
) -> BackfillReport:
    """Steps 1 and 2: fixtures per draw (billable, capped), then free price history."""
    report = BackfillReport()
    draws = sorted(wtt.mens_singles_ids(listing, active_only=False))
    window = since.date().isoformat()
    todo = [d for d in draws if f"{d}@{window}" not in state.draws]

    for i, draw in enumerate(todo):
        if report.draws_fetched >= max_requests:
            report.draws_left = len(todo) - i
            report.notes.append(f"stopped at --max-requests {max_requests}")
            break
        try:
            raw = client.fixtures(draw, since, now)
        except (BudgetExceeded, OddsPapiError) as exc:
            report.draws_left = len(todo) - i
            report.notes.append(f"draw {draw}: {exc}")
            break
        report.draws_fetched += 1
        for item in raw:
            try:
                record = parse.fixture_record(item)
            except parse.ParseError:
                continue
            if record["status_id"] != parse.STATUS_FINISHED:
                continue
            entry = state.fixtures.setdefault(record["fixture_id"], {"lines": None})
            entry.update(record)
            report.fixtures_found += 1
        state.draws[f"{draw}@{window}"] = now.isoformat(timespec="seconds")
        state.save()
        log(f"draw {draw}: {len(raw)} fixtures ({i + 1}/{len(todo)})")

    pending = [fid for fid, f in state.fixtures.items() if f.get("lines") is None]
    for n, fid in enumerate(pending, 1):
        entry = state.fixtures[fid]
        try:
            payload = client.historical_odds(fid, bookmakers)
        except (BudgetExceeded, OddsPapiError) as exc:
            report.notes.append(f"history {fid}: {exc}")
            report.histories_left = len(pending) - n + 1
            break
        start = datetime.fromisoformat(entry["start_time"])
        lines = parse.opening_closing(payload, start) if payload else []
        entry["lines"] = [
            {
                "bookmaker": line.bookmaker,
                "open_a": line.open_a,
                "open_b": line.open_b,
                "open_at": line.open_at.isoformat(),
                "close_a": line.close_a,
                "close_b": line.close_b,
                "close_at": line.close_at.isoformat(),
            }
            for line in lines
        ]
        report.histories_fetched += 1
        if n % 20 == 0 or n == len(pending):
            state.save()
            log(f"price history: {n}/{len(pending)} fixtures")
    state.save()
    return report


def link_odds_rows(
    state: BackfillState,
    index: dict[frozenset[str], list[ResultMatch]],
    aliases: dict[str, str],
    report: BackfillReport,
) -> list[dict[str, Any]]:
    """Step 3: odds rows keyed by the linked WTT results match.

    Prices are flipped when OddsPapi lists the players the other way round, and
    any price recorded at or after the results match's start is left out (the
    importer only takes pre-match odds).
    """
    rows: list[dict[str, Any]] = []
    for _fid, f in sorted(state.fixtures.items()):
        if not f.get("lines"):
            continue
        key_a = wtt.player_id(f["player_a"], aliases)
        key_b = wtt.player_id(f["player_b"], aliases)
        match = find_twin(index, key_a, key_b, datetime.fromisoformat(f["start_time"]))
        if match is None:
            report.unlinked.append(f"{f['start_time'][:10]} {f['player_a']} v {f['player_b']}")
            continue
        flipped = match.key_a != key_a
        report.linked += 1
        for line in f["lines"]:
            for kind in ("opening", "closing"):
                prefix = "open" if kind == "opening" else "close"
                at = datetime.fromisoformat(line[f"{prefix}_at"])
                if at >= match.start:
                    continue
                a, b = line[f"{prefix}_a"], line[f"{prefix}_b"]
                rows.append(
                    {
                        "match_id": match.external_id,
                        "bookmaker": line["bookmaker"],
                        "odds_a": b if flipped else a,
                        "odds_b": a if flipped else b,
                        "captured_at": at.isoformat(timespec="seconds"),
                        "kind": kind,
                    }
                )
    report.odds_rows = len(rows)
    return rows


def load_odds(
    session: Session,
    state: BackfillState,
    since: datetime,
    aliases: dict[str, str],
    out_csv: Path,
    report: BackfillReport,
) -> None:
    """Link, write ``out_csv`` and import it."""
    rows = link_odds_rows(state, results_index(session, since), aliases, report)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=ODDS_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    if rows:
        report.imports.append(import_odds(session, out_csv))
