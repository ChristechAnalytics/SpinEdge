"""Convert the Kaggle "One month table tennis dataset" (Setka Cup) to ``matches.csv``.

Source: https://www.kaggle.com/datasets/medaxone/one-month-table-tennis-dataset
(author "Medaxone", licence CC0: Public Domain). One file, ``Setka.csv``,
with Setka Cup men's matches from 2022-06-10 to 2022-07-08.

Input columns::

    "", Date, Player1, Player2, Sets_P1, Sets_P2,
    P1_G1, P2_G1, ... P1_G5, P2_G5, HomeWinner

* ``Date`` is a local start time without a timezone. Setka Cup is played in
  Ukraine, so it is interpreted as Europe/Kyiv time (an assumption: the
  dataset does not say). It only affects the "matches today" feature,
  not ordering or rest times.
* ``P1_Gn`` / ``P2_Gn`` are the points of set ``n`` (``NA`` when not played;
  a few rows use ``0, 0`` for an unplayed set, which is treated the same way).
* ``HomeWinner`` is 1 when Player1 won.

The source has no player ids, so players are identified by their
abbreviated names (e.g. ``"Marchuk M."``). Two different players with the
same surname and initial would be merged; this is a known limitation.

Rows the importer would reject (or silently double count) are dropped here
and reported: exact duplicates of (start time, players) and rows with the
same player on both sides.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from spinedge.ingest.synthetic import MATCH_COLUMNS

SOURCE_TIMEZONE = "Europe/Kyiv"
COMPETITION = "Setka Cup"
ID_PREFIX = "KGL-SETKA-"
REQUIRED = ("Date", "Player1", "Player2", "Sets_P1", "Sets_P2", "HomeWinner")


@dataclass
class ConversionReport:
    """What the converter did."""

    rows_read: int = 0
    rows_written: int = 0
    dropped: list[tuple[int, str]] = field(default_factory=list)
    """``(source line, reason)`` for every dropped row."""

    def summary(self) -> str:
        return (
            f"{self.rows_read} rows read -> {self.rows_written} written, "
            f"{len(self.dropped)} dropped"
        )


def _blank(value: str | None) -> bool:
    return value is None or value.strip() in ("", "NA", "NaN", "nan")


def convert(source: Path, out_csv: Path, *, timezone: str = SOURCE_TIMEZONE) -> ConversionReport:
    """Convert ``Setka.csv`` into SpinEdge's ``matches.csv`` format.

    Args:
        source: Path to the downloaded ``Setka.csv``.
        out_csv: Where to write the converted file.
        timezone: IANA timezone of the source's local start times.
    """
    tz = ZoneInfo(timezone)
    report = ConversionReport()
    seen: set[tuple[str, str, str]] = set()
    out_rows: list[list[object]] = []

    with source.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = set(REQUIRED) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{source.name} is missing columns: {sorted(missing)}")
        for raw in reader:
            line = reader.line_num
            report.rows_read += 1
            a, b = raw["Player1"].strip(), raw["Player2"].strip()
            if a == b:
                report.dropped.append((line, f"same player on both sides ({a})"))
                continue
            first, second = sorted((a, b))
            key = (raw["Date"].strip(), first, second)
            if key in seen:
                report.dropped.append((line, f"duplicate of an earlier row ({a} vs {b})"))
                continue
            seen.add(key)

            local = datetime.strptime(raw["Date"].strip(), "%Y-%m-%d %H:%M:%S")
            start = local.replace(tzinfo=tz).isoformat()
            sets = []
            for n in range(1, 6):
                pa, pb = raw.get(f"P1_G{n}"), raw.get(f"P2_G{n}")
                if _blank(pa) or _blank(pb):
                    break
                assert pa is not None and pb is not None
                points = int(float(pa)), int(float(pb))
                if points == (0, 0):  # placeholder for an unplayed set in a few rows
                    break
                sets.append(f"{points[0]}-{points[1]}")
            source_id = (raw.get("") or str(report.rows_read)).strip()
            out_rows.append(
                [
                    f"{ID_PREFIX}{source_id}",
                    start,
                    COMPETITION,
                    "league",
                    a, "", b, "",
                    5,
                    "completed",
                    "A" if raw["HomeWinner"].strip() == "1" else "B",
                    ",".join(sets),
                    raw["Sets_P1"].strip(),
                    raw["Sets_P2"].strip(),
                ]
            )  # fmt: skip

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(MATCH_COLUMNS)
        writer.writerows(out_rows)
    report.rows_written = len(out_rows)
    return report
