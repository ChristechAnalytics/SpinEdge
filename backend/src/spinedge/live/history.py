"""Load a WTT men's singles results file into the WTT database.

The file uses the normal SpinEdge ``matches.csv`` format (see the backend
README). Player ids in the file are replaced by the shared ``wtt:`` name key
(:func:`spinedge.live.wtt.player_id`), so the same player in the file and in
live OddsPapi data is one player with one rating.

Once live sync and new results files cover the same event, one match exists
twice: ``OP-...`` from OddsPapi and ``WTTR-...`` from the results files. The
results match is the record of the result:

* :func:`drop_live_twins` removes the OddsPapi copy before training, so the
  match counts once in ratings and features;
* :func:`fill_live_results` copies results onto pending OddsPapi fixtures, so
  the forward-test predictions settle without spending ``/scores`` requests.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from spinedge.db.models import Match, MatchSet, Player
from spinedge.ingest.importer import ImportReport, import_matches, import_odds
from spinedge.live import parse, wtt
from spinedge.live.sync import LiveState

RESULTS_PREFIX = "WTTR-"
"""External id prefix of matches from WTT official results files."""
LIVE_PREFIX = "OP-"
LINK_WINDOW = timedelta(hours=36)
"""Largest start-time gap between an OddsPapi fixture and its results match."""


@dataclass
class PreparedFile:
    """A copy of the results file with shared player keys."""

    path: Path
    rows: int
    players: int


def prepare_matches(source: Path, out: Path, aliases: dict[str, str]) -> PreparedFile:
    """Copy ``source`` to ``out`` with ``player_a_id``/``player_b_id`` set to ``wtt:`` keys."""
    with source.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        fields = [f.strip() for f in reader.fieldnames or []]
        rows = [{k.strip(): v for k, v in row.items() if k is not None} for row in reader]
    for col in ("player_a_id", "player_b_id"):
        if col not in fields:
            fields.append(col)
    players: set[str] = set()
    for row in rows:
        for side in ("a", "b"):
            name = (row.get(f"player_{side}") or "").strip()
            key = wtt.player_id(name, aliases) if name else ""
            row[f"player_{side}_id"] = key
            players.add(key)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return PreparedFile(out, len(rows), len(players - {""}))


def import_history(
    session: Session,
    matches: Path,
    odds: Path | None,
    wtt_dir: Path,
) -> tuple[PreparedFile, list[ImportReport]]:
    """Prepare and import a WTT results file (and optional odds file)."""
    aliases = wtt.load_aliases(wtt_dir / "player_aliases.csv")
    prepared = prepare_matches(matches, wtt_dir / "history_matches.csv", aliases)
    reports = [import_matches(session, prepared.path)]
    if odds is not None:
        reports.append(import_odds(session, odds))
    return prepared, reports


@dataclass(frozen=True)
class ResultMatch:
    """A WTT results match, as needed to link an OddsPapi fixture to it."""

    pk: int
    external_id: str
    start: datetime
    key_a: str


def results_index(session: Session, since: datetime) -> dict[frozenset[str], list[ResultMatch]]:
    """WTT results matches from ``since`` on, keyed by their pair of ``wtt:`` player keys."""
    pa, pb = aliased(Player), aliased(Player)
    rows = session.execute(
        select(Match.id, Match.external_id, Match.start_time, pa.external_id, pb.external_id)
        .join(pa, Match.player_a_id == pa.id)
        .join(pb, Match.player_b_id == pb.id)
        .where(Match.external_id.like(f"{RESULTS_PREFIX}%"))
        .where(Match.start_time >= since - LINK_WINDOW)
    )
    index: dict[frozenset[str], list[ResultMatch]] = {}
    for pk, ext, start, key_a, key_b in rows:
        index.setdefault(frozenset((key_a, key_b)), []).append(ResultMatch(pk, ext, start, key_a))
    return index


def find_twin(
    index: dict[frozenset[str], list[ResultMatch]], key_a: str, key_b: str, start: datetime
) -> ResultMatch | None:
    """The results match for a fixture: same players, nearest start within the window."""
    candidates = [
        m for m in index.get(frozenset((key_a, key_b)), []) if abs(m.start - start) <= LINK_WINDOW
    ]
    return min(candidates, key=lambda m: abs(m.start - start)) if candidates else None


def drop_live_twins(matches: pd.DataFrame) -> pd.DataFrame:
    """``matches`` without OddsPapi matches that also exist as a WTT results match."""
    ext = matches["external_id"].astype(str)
    live = matches[ext.str.startswith(LIVE_PREFIX)]
    history = matches[ext.str.startswith(RESULTS_PREFIX)]
    if live.empty or history.empty:
        return matches
    starts: dict[frozenset[int], list[pd.Timestamp]] = {}
    for a, b, start in zip(
        history["player_a_id"], history["player_b_id"], history["start_time"], strict=True
    ):
        starts.setdefault(frozenset((a, b)), []).append(start)
    window = pd.Timedelta(LINK_WINDOW)
    twins = [
        idx
        for idx, a, b, start in zip(
            live.index, live["player_a_id"], live["player_b_id"], live["start_time"], strict=True
        )
        if any(abs(start - t) <= window for t in starts.get(frozenset((a, b)), ()))
    ]
    return matches.drop(index=twins)


def fill_live_results(
    session: Session, state: LiveState, aliases: dict[str, str], now: datetime
) -> int:
    """Copy results from WTT results matches onto started OddsPapi fixtures without one.

    Returns how many fixtures got a result (the caller saves and reloads the state).
    """
    pending = [
        (fid, f)
        for fid, f in state.fixtures.items()
        if f.get("result") is None
        and f["status_id"] != parse.STATUS_CANCELLED
        and datetime.fromisoformat(f["start_time"]) < now
    ]
    if not pending:
        return 0
    since = min(datetime.fromisoformat(f["start_time"]) for _, f in pending)
    index = results_index(session, since)
    filled = 0
    for _, f in pending:
        key_a = wtt.player_id(f["player_a"], aliases)
        key_b = wtt.player_id(f["player_b"], aliases)
        twin = find_twin(index, key_a, key_b, datetime.fromisoformat(f["start_time"]))
        if twin is None:
            continue
        match = session.get(Match, twin.pk)
        if match is None or match.sets_a is None or match.sets_b is None:
            continue  # walkovers have no score to copy
        flipped = twin.key_a != key_a
        sets = session.scalars(
            select(MatchSet).where(MatchSet.match_id == twin.pk).order_by(MatchSet.set_number)
        ).all()
        points = [(s.points_b, s.points_a) if flipped else (s.points_a, s.points_b) for s in sets]
        sets_a, sets_b = (match.sets_b, match.sets_a) if flipped else (match.sets_a, match.sets_b)
        f["result"] = {
            "sets_a": sets_a,
            "sets_b": sets_b,
            "set_scores": ",".join(f"{a}-{b}" for a, b in points),
            "best_of": match.best_of,
        }
        filled += 1
    return filled
