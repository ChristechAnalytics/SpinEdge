"""WTT official results files -> matches.csv."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from spinedge.ingest.adapters.wtt_results import convert, load_event_names


def _card(
    code: str,
    start: str | None,
    p1: tuple[str, str],
    p2: tuple[str, str],
    games: str = "",
    overall: str = "",
    marks: tuple[str, str] = ("", ""),
    sub: str = "Men Singles",
    best_of: int | None = 5,
) -> dict[str, Any]:
    def comp(p: tuple[str, str], mark: str) -> dict[str, Any]:
        return {"irm": mark, "players": [{"playerId": p[0], "playerName": p[1]}]}

    return {
        "subEventType": sub,
        "match_card": {
            "documentCode": code,
            "venueName": "Lusail Sports Arena",
            "matchConfig": {"bestOfXGames": best_of},
            "matchDateTime": {"startDateUTC": start},
            "competitiors": [comp(p1, marks[0]), comp(p2, marks[1])],
            "resultsGameScores": games,
            "resultOverallScores": overall,
        },
    }


FAN = ("121404", "FAN Zhendong")
FAN_ALT = ("121404", "Zhendong Fan")
LIN = ("121582", "LIN Yun-Ju")
BOLL = ("101222", "BOLL Timo")


def _write_event(raw: Path, event_id: int, cards: list[dict[str, Any]]) -> None:
    raw.mkdir(parents=True, exist_ok=True)
    (raw / f"{event_id}.json").write_text(json.dumps(cards), encoding="utf-8")


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_converts_mens_singles_and_skips_the_rest(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    _write_event(
        raw,
        2410,
        [
            _card(
                "TTEMSINGLES-----------FNL-000100----------",
                "03/07/2021 18:00:00",
                FAN,
                LIN,
                "11-5,11-8,5-11,11-9,0-0",
                "3-1",
            ),
            _card(
                "TTEMSINGLES-----------SFNL-000100---------",
                "03/06/2021 12:00:00",
                FAN_ALT,
                BOLL,
                "",
                "3-0",
                marks=("", "WO"),
            ),
            _card(
                "TTEMSINGLES-----------QFNL-000100---------",
                "03/05/2021 12:00:00",
                LIN,
                BOLL,
                "11-9,3-5",
                "1-0 INJ",
                marks=("", "INJ"),
            ),
            _card(
                "TTEMSINGLES-----------R16--000100---------",
                "01/01/0001 00:00:00",
                LIN,
                FAN,
                "11-5,11-8,11-9",
                "3-0",
            ),
            _card(
                "TTEWSINGLES-----------FNL-000100----------",
                "03/07/2021 16:00:00",
                ("1", "A"),
                ("2", "B"),
                "11-5,11-8,11-9",
                "3-0",
                sub="Women Singles",
            ),
            _card(
                "TTEMDOUBLES-----------FNL-000100----------",
                "03/07/2021 14:00:00",
                FAN,
                LIN,
                "11-5,11-8,11-9",
                "3-0",
                sub="Men Doubles",
            ),
        ],
    )
    out = tmp_path / "matches.csv"
    report = convert(raw, out, {2410: "WTT Star Contender Doha 2021"})

    rows = {r["start_time"][:10]: r for r in _rows(out)}
    assert report.rows_written == 3
    assert report.dropped["no real start time"] == 1

    final = rows["2021-03-07"]
    assert final["player_a"] == "FAN Zhendong"  # most common spelling of id 121404
    assert (final["status"], final["winner"]) == ("completed", "A")
    assert final["set_scores"] == "11-5,11-8,5-11,11-9"
    assert final["competition"] == "WTT Star Contender Doha 2021"
    assert final["start_time"] == "2021-03-07T18:00:00"

    semi = rows["2021-03-06"]
    assert (semi["status"], semi["winner"], semi["set_scores"]) == ("walkover", "A", "")
    assert semi["player_a"] == "FAN Zhendong"

    quarter = rows["2021-03-05"]
    assert (quarter["status"], quarter["winner"]) == ("retired", "A")

    assert [r["start_time"] for r in _rows(out)] == sorted(r["start_time"] for r in _rows(out))


def test_best_of_is_inferred_and_bad_scores_dropped(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    _write_event(
        raw,
        2500,
        [
            _card(
                "TTEMSINGLES-----------R32--000100---------",
                "05/01/2022 10:00:00",
                FAN,
                LIN,
                "11-5,11-8,11-9,11-7",
                "4-0",
                best_of=None,
            ),
            _card(
                "TTEMSINGLES-----------R32--000200---------",
                "05/01/2022 11:00:00",
                BOLL,
                LIN,
                "11-5,9-6,11-9",
                "3-0",
            ),
        ],
    )
    out = tmp_path / "matches.csv"
    report = convert(raw, out)
    rows = _rows(out)
    assert len(rows) == 1
    assert rows[0]["best_of"] == "7"
    assert rows[0]["competition"] == "WTT event 2500, Lusail Sports Arena"
    assert report.dropped["invalid: set # has an impossible score #-#"] == 1


def test_shared_names_are_reported(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    _write_event(
        raw,
        2600,
        [
            _card(
                "TTEMSINGLES-----------R64--000100---------",
                "06/01/2022 10:00:00",
                ("1", "RIVERA Jose"),
                FAN,
                "11-5,11-8,11-9",
                "3-0",
            ),
            _card(
                "TTEMSINGLES-----------R64--000200---------",
                "06/01/2022 11:00:00",
                ("2", "Jose Rivera"),
                LIN,
                "11-5,11-8,11-9",
                "3-0",
            ),
        ],
    )
    report = convert(raw, tmp_path / "matches.csv")
    assert report.shared_names == {"jose rivera": {"1", "2"}}


def test_event_names_file(tmp_path: Path) -> None:
    path = tmp_path / "events_meta.csv"
    path.write_text("event_id,name,tier\n2410,WTT Star Contender Doha,\nx,bad,\n3000,,\n")
    assert load_event_names(path) == {2410: "WTT Star Contender Doha"}
    assert load_event_names(tmp_path / "missing.csv") == {}
