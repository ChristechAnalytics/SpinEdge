"""Load a WTT men's singles results file into the WTT database.

The file uses the normal SpinEdge ``matches.csv`` format (see the backend
README). Player ids in the file are replaced by the shared ``wtt:`` name key
(:func:`spinedge.live.wtt.player_id`), so the same player in the file and in
live OddsPapi data is one player with one rating.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from spinedge.ingest.importer import ImportReport, import_matches, import_odds
from spinedge.live import wtt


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
