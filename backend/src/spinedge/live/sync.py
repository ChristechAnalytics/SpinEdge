"""One live sync: fixtures, current odds, results and price history.

Steps (billable requests in brackets, assuming one configured tournament):

1. ``/fixtures`` for yesterday to the day after tomorrow [1 per tournament].
2. ``/odds-by-tournaments``: current prices of every upcoming match [1].
3. ``/scores`` for a few finished matches [``live_results_per_sync``]. Matches
   that SpinEdge made a prediction for come first, so the live track record
   gets graded before anything else.
4. ``/historical-odds`` for finished matches with a result [free]: the real
   opening and closing prices.

Everything is kept in ``state.json``, then written to ``matches.csv`` and
``odds.csv`` and loaded with the normal importer, so live data passes the
same validation as any other source (including "no odds after the start").

Matches that have started but have no result yet are left out of the
database: they are not upcoming any more and cannot be graded. They come back
as soon as their result is fetched.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from spinedge.db.models import Match
from spinedge.ingest.importer import ImportReport, import_matches, import_odds
from spinedge.live import parse
from spinedge.live.client import BudgetExceeded, OddsPapiClient, OddsPapiError
from spinedge.timeutils import utcnow

MATCH_FIELDS = (
    "match_id", "start_time", "competition", "player_a", "player_b", "player_a_id",
    "player_b_id", "best_of", "status", "winner", "set_scores", "sets_a", "sets_b",
)  # fmt: skip
ODDS_FIELDS = ("match_id", "bookmaker", "odds_a", "odds_b", "captured_at", "kind")
MAX_RESULT_ATTEMPTS = 2


@dataclass
class LiveState:
    """Everything learned from the API so far, keyed by fixture id."""

    path: Path
    fixtures: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> LiveState:
        fixtures = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        return cls(path, fixtures)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.fixtures, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(self.path)

    def merge_fixture(self, record: dict[str, Any]) -> None:
        entry = self.fixtures.setdefault(
            record["fixture_id"], {"odds": [], "result": None, "result_attempts": 0}
        )
        entry.update(record)

    def start(self, fixture_id: str) -> datetime:
        return datetime.fromisoformat(self.fixtures[fixture_id]["start_time"])


@dataclass
class SyncReport:
    """What one sync did."""

    fixtures_seen: int = 0
    odds_snapshots: int = 0
    results_fetched: int = 0
    results_failed: int = 0
    histories_fetched: int = 0
    notes: list[str] = field(default_factory=list)
    imports: list[ImportReport] = field(default_factory=list)


def _add_snapshot(entry: dict[str, Any], snap: dict[str, Any]) -> bool:
    """Add an odds snapshot unless an identical one is already stored."""
    key = (snap["bookmaker"], snap["kind"], snap["captured_at"])
    for old in entry["odds"]:
        if (old["bookmaker"], old["kind"], old["captured_at"]) == key:
            if snap["kind"] == "intermediate":
                return False
            old.update(snap)
            return False
    if snap["kind"] != "intermediate":
        # One opening and one closing line per bookmaker.
        entry["odds"] = [
            o
            for o in entry["odds"]
            if not (o["bookmaker"] == snap["bookmaker"] and o["kind"] == snap["kind"])
        ]
    entry["odds"].append(snap)
    return True


def fetch(
    client: OddsPapiClient,
    state: LiveState,
    *,
    tournaments: list[int],
    bookmaker: str,
    history_bookmakers: list[str],
    max_results: int,
    priority: set[str] | None = None,
    now: datetime | None = None,
    log: Callable[[str], None] = lambda _: None,
) -> SyncReport:
    """Call the API and update ``state``. Stops cleanly when the budget runs out."""
    now = now or utcnow()
    report = SyncReport()
    priority = priority or set()
    try:
        # 0. OddsPapi's own request count (free call), so the budget can't drift.
        usage = parse.account_usage(client.account())
        if usage is not None:
            client.ledger.observe_server_count(usage[0])

        # 1. Fixtures around today.
        for tid in tournaments:
            items = client.fixtures(tid, now - timedelta(days=1), now + timedelta(days=2))
            for raw in items:
                try:
                    state.merge_fixture(parse.fixture_record(raw))
                    report.fixtures_seen += 1
                except parse.ParseError as exc:
                    report.notes.append(f"skipped fixture: {exc}")
            log(f"fixtures: tournament {tid}: {len(items)}")
        state.save()

        # 2. Current prices for upcoming matches.
        payload = client.odds_by_tournaments(tournaments, bookmaker)
        for item in parse.fixtures_in_odds_payload(payload):
            fid = str(item.get("fixtureId"))
            if fid not in state.fixtures or state.start(fid) <= now:
                continue
            for slug, (oa, ob) in parse.winner_prices(item).items():
                snap = {
                    "bookmaker": slug,
                    "odds_a": oa,
                    "odds_b": ob,
                    "captured_at": now.isoformat(timespec="seconds"),
                    "kind": "intermediate",
                }
                report.odds_snapshots += _add_snapshot(state.fixtures[fid], snap)
        log(f"odds: {report.odds_snapshots} new snapshots")
        state.save()

        # 3. Results for a few finished matches.
        waiting = [
            fid
            for fid, f in state.fixtures.items()
            if f["status_id"] == parse.STATUS_FINISHED
            and f.get("result") is None
            and f.get("result_attempts", 0) < MAX_RESULT_ATTEMPTS
        ]
        waiting.sort(
            key=lambda fid: (parse.match_id(fid) not in priority, -state.start(fid).timestamp())
        )
        for fid in waiting[:max_results]:
            entry = state.fixtures[fid]
            entry["result_attempts"] = entry.get("result_attempts", 0) + 1
            try:
                result = parse.parse_scores(client.scores(fid))
            except parse.ParseError as exc:
                report.results_failed += 1
                report.notes.append(f"result {fid}: {exc}")
                continue
            entry["result"] = {
                "sets_a": result.sets_a,
                "sets_b": result.sets_b,
                "set_scores": result.set_scores,
                "best_of": result.best_of,
            }
            report.results_fetched += 1
        log(
            f"results: {report.results_fetched} fetched, "
            f"{len(waiting) - report.results_fetched} waiting"
        )
        state.save()
    except BudgetExceeded as exc:
        report.notes.append(str(exc))
    except OddsPapiError as exc:
        report.notes.append(f"stopped: {exc}")

    # 4. Free price history for finished matches with a result.
    for fid, entry in state.fixtures.items():
        if entry.get("result") is None or entry.get("history_done"):
            continue
        try:
            payload = client.historical_odds(fid, history_bookmakers)
        except (OddsPapiError, BudgetExceeded) as exc:
            report.notes.append(f"history {fid}: {exc}")
            break
        if payload is not None:
            for line in parse.opening_closing(payload, state.start(fid)):
                for kind, a, b, at in (
                    ("opening", line.open_a, line.open_b, line.open_at),
                    ("closing", line.close_a, line.close_b, line.close_at),
                ):
                    _add_snapshot(
                        entry,
                        {
                            "bookmaker": line.bookmaker,
                            "odds_a": a,
                            "odds_b": b,
                            "captured_at": at.isoformat(timespec="seconds"),
                            "kind": kind,
                        },
                    )
        entry["history_done"] = True
        report.histories_fetched += 1
        state.save()
    if report.histories_fetched:
        log(f"history: {report.histories_fetched} matches")
    return report


def database_rows(
    state: LiveState, now: datetime | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Match and odds rows for the importer.

    Kept: upcoming matches, finished matches with a result, cancelled matches.
    Left out: matches that started without a known result.
    """
    now = now or utcnow()
    matches, odds = [], []
    for fid, f in state.fixtures.items():
        start = datetime.fromisoformat(f["start_time"])
        row: dict[str, Any] = {
            "match_id": parse.match_id(fid),
            "start_time": f["start_time"],
            "competition": f["competition"],
            "player_a": f["player_a"],
            "player_b": f["player_b"],
            "player_a_id": f["player_a_id"],
            "player_b_id": f["player_b_id"],
        }
        result = f.get("result")
        if f["status_id"] == parse.STATUS_CANCELLED:
            row["status"] = "cancelled"
        elif result is not None:
            winner = "A" if result["sets_a"] > result["sets_b"] else "B"
            row.update(status="completed", winner=winner, best_of=result["best_of"])
            if result["set_scores"]:
                row["set_scores"] = result["set_scores"]
            else:
                row.update(sets_a=result["sets_a"], sets_b=result["sets_b"])
        elif start > now and f["status_id"] == parse.STATUS_NOT_STARTED:
            row["status"] = "scheduled"
        else:
            continue
        matches.append(row)
        for snap in f.get("odds", []):
            odds.append({"match_id": row["match_id"], **snap})
    return matches, odds


def _write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def load_into_db(
    session: Session, state: LiveState, out_dir: Path, now: datetime | None = None
) -> list[ImportReport]:
    """Write the CSVs, import them, and drop live matches no longer in them."""
    matches, odds = database_rows(state, now)
    matches_csv, odds_csv = out_dir / "matches.csv", out_dir / "odds.csv"
    _write_csv(matches_csv, MATCH_FIELDS, matches)
    _write_csv(odds_csv, ODDS_FIELDS, odds)
    reports = [import_matches(session, matches_csv), import_odds(session, odds_csv)]

    keep = {m["match_id"] for m in matches}
    stale = [
        mid
        for mid in session.scalars(select(Match.external_id).where(Match.external_id.like("OP-%")))
        if mid not in keep
    ]
    if stale:
        session.execute(delete(Match).where(Match.external_id.in_(stale)))
        session.commit()
    return reports
