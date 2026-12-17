"""Convert WTT official results files to SpinEdge's ``matches.csv``.

Input: a folder of ``<event_id>.json`` files, one per event, as saved by the
results collector (``scripts/spinedge_collect.py scan``). Each file is a list
of match cards.

Only **individual men's singles** are kept (document code ``TTEMSINGLES``,
sub-event ``Men Singles``). Women's events, doubles, youth events and the
singles rubbers inside team ties are skipped.

* Start times come from ``matchDateTime.startDateUTC``. Matches without one,
  or with the placeholder date ``01/01/0001`` some 2021 events use, are
  dropped: a guessed time would put them in the wrong order for the ratings.
* Status: a competitor marked ``WO`` or ``DNS`` gives a walkover to the other
  player; ``INJ``/``RET``/``DNF`` gives a retirement (scores kept).
* Each row goes through the importer's own row validation here, so anything
  the importer would reject is dropped and counted instead.
* Player names appear in several spellings (``FAN Zhendong``,
  ``Zhendong Fan``). Each WTT player id gets its most common spelling, and
  ``spinedge wtt import`` keys players by name (``wtt:`` keys) so they join
  with live OddsPapi data.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from spinedge.ingest.row_schemas import MatchRow
from spinedge.ingest.synthetic import MATCH_COLUMNS
from spinedge.live.wtt import canonical_name

ID_PREFIX = "WTTR-"
SINGLES_DOC_PREFIX = "TTEMSINGLES"
SINGLES_SUBEVENT = "Men Singles"
WALKOVER_MARKS = {"WO", "DNS"}
RETIRED_MARKS = {"INJ", "RET", "DNF"}
EARLIEST_YEAR = 2000
UTC_FORMAT = "%m/%d/%Y %H:%M:%S"


@dataclass
class ResultsReport:
    """What the converter did."""

    events_read: int = 0
    events_used: int = 0
    rows_written: int = 0
    dropped: Counter[str] = field(default_factory=Counter)
    dropped_by_event: Counter[int] = field(default_factory=Counter)
    shared_names: dict[str, set[str]] = field(default_factory=dict)
    """Canonical names used by more than one WTT player id (merged on import)."""

    def summary(self) -> str:
        return (
            f"{self.events_read} event files, {self.events_used} with men's singles -> "
            f"{self.rows_written} matches written, {sum(self.dropped.values())} dropped"
        )


@dataclass
class _Card:
    event_id: int
    code: str
    start: datetime
    venue: str
    ids: tuple[str, str]
    names: tuple[str, str]
    marks: tuple[str, str]
    best_of: int | None
    games: list[tuple[int, int]]
    overall: tuple[int, int] | None


def _parse_start(card: dict[str, Any]) -> datetime | None:
    raw = (card.get("matchDateTime") or {}).get("startDateUTC")
    if not raw:
        return None
    try:
        start = datetime.strptime(raw, UTC_FORMAT)
    except ValueError:
        return None
    return start if start.year >= EARLIEST_YEAR else None


def _parse_games(text: str | None) -> list[tuple[int, int]]:
    """``'11-5,11-8,0-0'`` -> ``[(11, 5), (11, 8)]`` (unplayed ``0-0`` games dropped)."""
    games = []
    for part in (text or "").split(","):
        a, sep, b = part.strip().partition("-")
        if not sep:
            continue
        try:
            pa, pb = int(a), int(b)
        except ValueError:
            continue
        if pa or pb:
            games.append((pa, pb))
    return games


def _parse_overall(text: str | None) -> tuple[int, int] | None:
    """``'3-1'`` or ``'0-3 INJ'`` -> ``(3, 1)`` / ``(0, 3)``."""
    head = (text or "").strip().split(" ")[0]
    a, sep, b = head.partition("-")
    if not sep:
        return None
    try:
        return int(a), int(b)
    except ValueError:
        return None


def _player(competitor: dict[str, Any]) -> tuple[str, str, str] | None:
    """``(player id, name, mark)`` for a singles competitor, else ``None``."""
    players = competitor.get("players") or []
    if len(players) != 1:
        return None
    pl = players[0]
    pid = str(pl.get("playerId") or competitor.get("competitiorId") or "").strip()
    name = (pl.get("playerName") or competitor.get("competitiorName") or "").strip()
    if not pid or not name:
        return None
    mark = (competitor.get("irm") or "").strip().upper()
    return pid, name, "" if mark == "OK" else mark


def _read_card(event_id: int, item: dict[str, Any]) -> _Card | str:
    """A men's singles card, or the reason it can't be used."""
    card = item.get("match_card") or {}
    code = card.get("documentCode") or item.get("documentCode") or ""
    competitors = card.get("competitiors") or []
    if len(competitors) != 2:
        return "not two competitors"
    p1, p2 = _player(competitors[0]), _player(competitors[1])
    if p1 is None or p2 is None:
        return "missing player"
    start = _parse_start(card)
    if start is None:
        return "no real start time"
    best_of = (card.get("matchConfig") or {}).get("bestOfXGames")
    return _Card(
        event_id=event_id,
        code=code,
        start=start,
        venue=(card.get("venueName") or "").strip(),
        ids=(p1[0], p2[0]),
        names=(p1[1], p2[1]),
        marks=(p1[2], p2[2]),
        best_of=best_of if best_of in (3, 5, 7) else None,
        games=_parse_games(card.get("resultsGameScores") or card.get("gameScores")),
        overall=_parse_overall(card.get("resultOverallScores") or card.get("overallScores")),
    )


def _games_won(games: list[tuple[int, int]]) -> tuple[int, int]:
    return sum(a > b for a, b in games), sum(b > a for a, b in games)


def _result(card: _Card) -> dict[str, object] | str:
    """Status, winner and scores for a card, or the reason it can't be used."""
    marks = set(card.marks)
    out_side = next((i for i, m in enumerate(card.marks) if m), None)
    if marks & WALKOVER_MARKS or (not card.games and card.overall and sum(card.overall) > 0):
        if out_side is not None and card.marks[out_side] in WALKOVER_MARKS:
            winner = "B" if out_side == 0 else "A"
        elif card.overall and card.overall[0] != card.overall[1]:
            winner = "A" if card.overall[0] > card.overall[1] else "B"
        else:
            return "walkover without a winner"
        return {"status": "walkover", "winner": winner}

    if not card.games:
        return "no scores"
    won = _games_won(card.games)
    best_of = card.best_of or 2 * max(won) - 1
    scores = ",".join(f"{a}-{b}" for a, b in card.games)

    if marks & RETIRED_MARKS:
        if out_side is None or card.marks[out_side] not in RETIRED_MARKS:
            return "retirement without a retiring player"
        winner = "B" if out_side == 0 else "A"
        return {"status": "retired", "winner": winner, "set_scores": scores, "best_of": best_of}

    if won[0] == won[1]:
        return "unfinished score"
    winner = "A" if won[0] > won[1] else "B"
    return {"status": "completed", "winner": winner, "set_scores": scores, "best_of": best_of}


def _event_cards(path: Path, report: ResultsReport) -> list[_Card]:
    event_id = int(path.stem)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError:
        report.dropped["unreadable file"] += 1
        return []
    cards: list[_Card] = []
    for item in data if isinstance(data, list) else []:
        card = item.get("match_card") or {}
        code = card.get("documentCode") or item.get("documentCode") or ""
        if not code.startswith(SINGLES_DOC_PREFIX) or item.get("subEventType") != SINGLES_SUBEVENT:
            continue
        parsed = _read_card(event_id, item)
        if isinstance(parsed, str):
            report.dropped[parsed] += 1
            report.dropped_by_event[event_id] += 1
        else:
            cards.append(parsed)
    return cards


def _display_names(cards: list[_Card]) -> dict[str, str]:
    """The most common spelling of each player id's name."""
    spellings: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for card in cards:
        for pid, name in zip(card.ids, card.names, strict=True):
            spellings[pid][name] += 1
    return {pid: names.most_common(1)[0][0] for pid, names in spellings.items()}


def convert(
    raw_dir: Path, out_csv: Path, event_names: dict[int, str] | None = None
) -> ResultsReport:
    """Convert every ``<event_id>.json`` in ``raw_dir`` into ``out_csv``.

    Args:
        raw_dir: Folder of results files saved by the collector.
        out_csv: Where to write the ``matches.csv``.
        event_names: Optional event id -> name (else "WTT event <id>, <venue>").
    """
    report = ResultsReport()
    files = sorted(raw_dir.glob("[0-9]*.json"), key=lambda f: int(f.stem))
    cards: list[_Card] = []
    for path in files:
        report.events_read += 1
        found = _event_cards(path, report)
        if found:
            report.events_used += 1
        cards.extend(found)

    names = _display_names(cards)
    by_canonical: defaultdict[str, set[str]] = defaultdict(set)
    for pid, name in names.items():
        by_canonical[canonical_name(name)].add(pid)
    report.shared_names = {k: v for k, v in by_canonical.items() if len(v) > 1}

    venues: dict[int, Counter[str]] = defaultdict(Counter)
    for card in cards:
        venues[card.event_id][card.venue] += 1

    rows: dict[str, dict[str, object]] = {}
    for card in cards:
        result = _result(card)
        if isinstance(result, str):
            report.dropped[result] += 1
            report.dropped_by_event[card.event_id] += 1
            continue
        venue = venues[card.event_id].most_common(1)[0][0]
        competition = (event_names or {}).get(card.event_id) or (
            f"WTT event {card.event_id}, {venue}" if venue else f"WTT event {card.event_id}"
        )
        row: dict[str, object] = {
            "match_id": f"{ID_PREFIX}{card.event_id}-{card.code}",
            "start_time": card.start.isoformat(),
            "competition": competition,
            "competition_type": "tournament",
            "player_a": names[card.ids[0]],
            "player_b": names[card.ids[1]],
            "best_of": 5,
            **result,
        }
        try:
            MatchRow.model_validate({k: str(v) for k, v in row.items()})
        except ValidationError as exc:
            reason = exc.errors()[0]["msg"].removeprefix("Value error, ")
            reason = re.sub(r"\d+", "#", reason)
            report.dropped[f"invalid: {reason}"] += 1
            report.dropped_by_event[card.event_id] += 1
            continue
        if row["match_id"] in rows:
            report.dropped["duplicate match"] += 1
            continue
        rows[str(row["match_id"])] = row

    ordered = sorted(rows.values(), key=lambda r: (str(r["start_time"]), str(r["match_id"])))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=MATCH_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ordered)
    report.rows_written = len(ordered)
    return report


def load_event_names(path: Path) -> dict[int, str]:
    """``event_id,name`` rows from an optional CSV (e.g. the collector's events_meta.csv)."""
    if not path.exists():
        return {}
    names: dict[int, str] = {}
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            name = (row.get("name") or "").strip()
            event = (row.get("event_id") or "").strip()
            if name and event.isdigit():
                names[int(event)] = name
    return names
