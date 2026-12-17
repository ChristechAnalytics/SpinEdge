"""Past odds backfill, and WTT results matches vs their OddsPapi twins."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from spinedge.db.models import Match, OddsSnapshot
from spinedge.live import backfill
from spinedge.live.history import drop_live_twins, fill_live_results, import_history
from spinedge.live.sync import LiveState
from tests.conftest import CsvWriter
from tests.test_live import NOW, FakeApi, fixture, history, make_client

T1 = NOW - timedelta(days=10)
T2 = NOW - timedelta(days=8)


def _z(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _import_results(session: Session, write_csv: CsvWriter, wtt_dir: Path) -> None:
    rows = [
        {
            "match_id": "WTTR-1-A",
            "start_time": T1.isoformat(),
            "competition": "WTT event 1",
            "player_a": "LIN Yun-Ju",
            "player_b": "Truls MOREGARDH",
            "winner": "A",
            "set_scores": "11-7,11-8,9-11,11-6",
        },
        {
            "match_id": "WTTR-1-B",
            "start_time": T2.isoformat(),
            "competition": "WTT event 1",
            "player_a": "WANG Chuqin",
            "player_b": "Hugo CALDERANO",
            "winner": "B",
            "set_scores": "7-11,8-11,11-9,6-11",
        },
    ]
    import_history(session, write_csv("results.csv", rows), None, wtt_dir)


def _op_fixture(fid: str, start: datetime, status: int, a: str, b: str) -> dict[str, Any]:
    item = fixture(fid, start, status)
    item.update(participant1Name=a, participant2Name=b)
    return item


def _draw(tid: int, name: str) -> dict[str, Any]:
    return {"tournamentId": tid, "tournamentName": name, "futureFixtures": 0}


def test_backfill_links_past_prices_to_results(
    tmp_path: Path, session: Session, write_csv: CsvWriter
) -> None:
    wtt_dir = tmp_path / "wtt"
    _import_results(session, write_csv, wtt_dir)
    fixtures = [
        # OddsPapi lists the players the other way round, 2 hours later.
        _op_fixture("f1", T1 + timedelta(hours=2), 2, "Moregardh, Truls", "Lin, Yun-Ju"),
        # Same players as a results match, but 3 days apart: not the same match.
        _op_fixture("f2", T2 + timedelta(days=3), 2, "Wang, Chuqin", "Calderano, Hugo"),
        # A player with no history.
        _op_fixture("f3", T2, 2, "Nobody, Some", "Wang, Chuqin"),
        # Not finished: no price history asked for.
        _op_fixture("f4", NOW + timedelta(hours=5), 0, "Lin, Yun-Ju", "Wang, Chuqin"),
    ]
    prices = history(
        # Moregardh's price, then Lin's: opening a day before, a closing price after
        # the results match had already started (in-play for the importer).
        [(_z(T1 - timedelta(hours=24)), 3.2), (_z(T1 + timedelta(hours=1)), 3.6)],
        [(_z(T1 - timedelta(hours=24)), 1.35), (_z(T1 + timedelta(hours=1)), 1.28)],
    )
    api = FakeApi(
        {
            "fixtures": lambda p: fixtures if p["tournamentId"] == "100" else [],
            "historical-odds": prices,
        }
    )
    client, _ = make_client(tmp_path, api)
    state = backfill.BackfillState.load(wtt_dir / "backfill_state.json")
    listing = [_draw(100, "WTT Contender Doha, MS"), _draw(101, "WTT Contender Doha, WS")]

    report = backfill.fetch(
        client, state, listing, since=T1 - timedelta(days=30), now=NOW,
        bookmakers=["pinnacle"], max_requests=10,
    )  # fmt: skip
    assert [p["tournamentId"] for e, p in api.calls if e == "fixtures"] == ["100"]
    assert sorted(p["fixtureId"] for e, p in api.calls if e == "historical-odds") == [
        "f1",
        "f2",
        "f3",
    ]
    assert client.ledger.used() == 1  # price history is free

    backfill.load_odds(session, state, T1 - timedelta(days=30), {}, wtt_dir / "odds.csv", report)
    assert report.linked == 1 and len(report.unlinked) == 2
    snaps = session.scalars(select(OddsSnapshot)).all()
    assert len(snaps) == 1  # the closing price came after the start and is left out
    match = session.scalar(select(Match).where(Match.external_id == "WTTR-1-A"))
    assert match is not None and snaps[0].match_id == match.id
    assert snaps[0].kind == "opening"
    assert (snaps[0].odds_a, snaps[0].odds_b) == (1.35, 3.2)  # flipped to Lin v Moregardh


def test_backfill_respects_max_requests_and_resumes(tmp_path: Path) -> None:
    api = FakeApi({"fixtures": [], "historical-odds": None})
    client, _ = make_client(tmp_path, api)
    path = tmp_path / "backfill_state.json"
    listing = [_draw(100 + i, f"WTT Feeder City{i}, MS") for i in range(3)]
    kwargs: dict[str, Any] = {"since": T1, "now": NOW, "bookmakers": ["pinnacle"]}

    first = backfill.fetch(
        client, backfill.BackfillState.load(path), listing, max_requests=2, **kwargs
    )
    assert first.draws_fetched == 2 and first.draws_left == 1

    second = backfill.fetch(
        client, backfill.BackfillState.load(path), listing, max_requests=2, **kwargs
    )
    assert second.draws_fetched == 1 and second.draws_left == 0
    assert [p["tournamentId"] for e, p in api.calls if e == "fixtures"] == ["100", "101", "102"]


def test_live_twins_are_dropped_before_training() -> None:
    t = pd.Timestamp(T1)
    matches = pd.DataFrame(
        {
            "external_id": ["WTTR-1-A", "OP-a", "OP-b", "OP-c"],
            "player_a_id": [1, 2, 1, 1],
            "player_b_id": [2, 1, 2, 3],
            "start_time": [t, t + pd.Timedelta(hours=5), t + pd.Timedelta(days=3), t],
        }
    )
    kept = drop_live_twins(matches)
    assert list(kept["external_id"]) == ["WTTR-1-A", "OP-b", "OP-c"]


def test_results_file_settles_pending_live_matches(
    tmp_path: Path, session: Session, write_csv: CsvWriter
) -> None:
    _import_results(session, write_csv, tmp_path / "wtt")
    state = LiveState.load(tmp_path / "state.json")
    base = {"tournament_id": 1, "competition": "WTT Contender Doha, MS"}
    for fid, start, status, a, b in [
        ("f1", T1 + timedelta(hours=2), 2, "Moregardh, Truls", "Lin, Yun-Ju"),
        ("f2", T2, 3, "Wang, Chuqin", "Calderano, Hugo"),  # cancelled: left alone
        ("f3", NOW + timedelta(hours=3), 0, "Lin, Yun-Ju", "Wang, Chuqin"),  # not started
    ]:
        state.merge_fixture(
            {"fixture_id": fid, "start_time": start.isoformat(), "status_id": status,
             "player_a": a, "player_b": b, "player_a_id": "OP-1", "player_b_id": "OP-2", **base}
        )  # fmt: skip

    assert fill_live_results(session, state, {}, NOW) == 1
    assert state.fixtures["f1"]["result"] == {
        "sets_a": 1,
        "sets_b": 3,
        "set_scores": "7-11,8-11,11-9,6-11",
        "best_of": 5,
    }
    assert state.fixtures["f2"]["result"] is None
    assert state.fixtures["f3"]["result"] is None
