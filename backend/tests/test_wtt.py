"""WTT men's singles: draw detection, player identity, discovery and history + live."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from spinedge.db.models import Match, Player
from spinedge.db.queries import load_matches, load_odds_snapshots
from spinedge.features import build_features
from spinedge.live import wtt
from spinedge.live.history import import_history
from spinedge.live.predict import predict_upcoming
from spinedge.live.sync import LiveState, database_rows, fetch, load_into_db
from tests.conftest import CsvWriter
from tests.test_live import NOW, FakeApi, fixture, make_client

# --- which tournaments are men's singles -------------------------------------------

SIBLINGS = [
    "WTT Contender Doha, MS",
    "WTT Contender Doha, WS",
    "WTT Contender Doha, MD",
    "WTT Contender Doha, XD",
    "WTT Star Contender Doha, Singles",
    "WTT Star Contender Doha,Women, Singles",
    "WTT Star Contender Doha, Mixed, Doubles",
    "WTT Contender Tunis",
    "WTT Contender Tunis, Women",
    "WTT Contender Tunis, Doubles",
    "WTT Contender Tunis, Mixed Doubles",
    "WTT Champions Macao",
    "WTT Champions Macao, MS",
    "WTT Champions Macao, WS",
    "WTT Series",
    "WTT Series Women",
    "Czech Liga Pro",
    "World Championships, MS",
]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("WTT Contender Doha, MS", True),
        ("WTT Star Contender Doha, Singles", True),
        ("WTT Contender Tunis", True),  # bare name next to ", Women": the men's draw
        ("WTT Champions Macao, MS", True),
        ("WTT Champions Macao", False),  # umbrella next to an explicit ", MS"
        ("WTT Contender Doha, WS", False),
        ("WTT Contender Doha, XD", False),
        ("WTT Star Contender Doha,Women, Singles", False),
        ("WTT Contender Tunis, Women", False),
        ("WTT Contender Tunis, Mixed Doubles", False),
        ("WTT Series", False),
        ("Czech Liga Pro", False),
        ("World Championships, MS", False),  # ITTF, not WTT
    ],
)
def test_is_mens_singles(name: str, expected: bool) -> None:
    assert wtt.is_mens_singles(name, SIBLINGS) is expected


def test_one_mens_singles_draw_per_event_in_the_real_listing() -> None:
    saved = sorted(
        (Path(__file__).parents[1] / "data" / "live" / "raw").glob("*/*tournaments_sportId-25.json")
    )
    if not saved:
        pytest.skip("no saved /tournaments response on this machine")
    rows = json.loads(saved[-1].read_text(encoding="utf-8"))
    by_id: dict[int, str] = {t["tournamentId"]: t["tournamentName"] for t in rows}
    picked = wtt.mens_singles_ids(rows, active_only=False)
    names = [by_id[i] for i in picked]
    assert len(picked) > 50
    assert all(n.startswith("WTT") for n in names)
    assert not any(w in n.lower() for n in names for w in ("women", "double", ", ws", ", xd"))


def test_only_draws_with_fixtures_are_active() -> None:
    rows = [
        {"tournamentId": 1, "tournamentName": "WTT Feeder Doha, MS", "futureFixtures": 12},
        {"tournamentId": 2, "tournamentName": "WTT Feeder Doha, WS", "futureFixtures": 12},
        {"tournamentId": 3, "tournamentName": "WTT Feeder Lima, MS", "futureFixtures": 0},
    ]
    assert wtt.mens_singles_ids(rows) == [1]
    assert wtt.mens_singles_ids(rows, active_only=False) == [1, 3]


# --- player identity ----------------------------------------------------------------


def test_one_key_for_every_spelling() -> None:
    keys = {
        wtt.player_id(n)
        for n in ("Lin Yun-Ju", "Lin, Yun-Ju", "YUN-JU LIN", "Lin Yun Ju", "Lin,  Yun-ju")
    }
    assert keys == {"wtt:ju lin yun"}
    assert wtt.player_id("Truls Möregårdh") == wtt.player_id("Moregardh, Truls")
    assert wtt.player_id("Wang Chuqin") != wtt.player_id("Wang Chuqing")


def test_aliases_join_transliterations(tmp_path: Path) -> None:
    path = tmp_path / "player_aliases.csv"
    path.write_text("name,alias_of\nChuqing Wang,Wang Chuqin\n", encoding="utf-8")
    aliases = wtt.load_aliases(path)
    assert wtt.player_id("Wang, Chuqing", aliases) == wtt.player_id("Wang Chuqin")
    assert wtt.load_aliases(tmp_path / "missing.csv") == {}


# --- discovery during a sync ---------------------------------------------------------


def _draw(tid: int, name: str, future: int = 10) -> dict[str, Any]:
    return {"tournamentId": tid, "tournamentName": name, "futureFixtures": future}


def test_sync_discovers_wtt_draws_and_batches_odds(tmp_path: Path) -> None:
    draws = [_draw(100 + i, f"WTT Feeder City{i}, MS") for i in range(7)]
    api = FakeApi(
        {
            "tournaments": [*draws, _draw(200, "WTT Feeder City0, WS"), _draw(36349, "Liga Pro")],
            "fixtures": [],
            "odds-by-tournaments": [],
        }
    )
    client, _ = make_client(tmp_path, api)
    state = LiveState.load(tmp_path / "state.json")
    fetch(
        client, state, tournaments=None, bookmaker="pinnacle",
        history_bookmakers=["pinnacle"], max_results=5, now=NOW,
    )  # fmt: skip
    asked = [int(p["tournamentId"]) for e, p in api.calls if e == "fixtures"]
    assert asked == [100 + i for i in range(7)]
    batches = [p["tournamentIds"].split(",") for e, p in api.calls if e == "odds-by-tournaments"]
    assert [len(b) for b in batches] == [5, 2]
    assert client.ledger.by_endpoint()["tournaments"] == 1


def test_recent_draws_are_followed_after_they_finish(tmp_path: Path) -> None:
    api = FakeApi({"tournaments": [], "fixtures": [], "odds-by-tournaments": []})
    client, _ = make_client(tmp_path, api)
    state = LiveState.load(tmp_path / "state.json")
    state.merge_fixture(
        {
            "fixture_id": "f1", "start_time": (NOW - timedelta(days=1)).isoformat(),
            "status_id": 2, "tournament_id": 77, "competition": "WTT Feeder X, MS",
            "player_a": "A", "player_b": "B", "player_a_id": "OP-1", "player_b_id": "OP-2",
        }
    )  # fmt: skip
    report = fetch(
        client, state, tournaments=None, bookmaker="pinnacle",
        history_bookmakers=["pinnacle"], max_results=0, now=NOW,
    )  # fmt: skip
    assert [int(p["tournamentId"]) for e, p in api.calls if e == "fixtures"] == [77]
    assert not report.notes


def test_quiet_period_says_no_event_is_on(tmp_path: Path) -> None:
    api = FakeApi({"tournaments": [], "fixtures": [], "odds-by-tournaments": []})
    client, _ = make_client(tmp_path, api)
    report = fetch(
        client, LiveState.load(tmp_path / "state.json"), tournaments=None,
        bookmaker="pinnacle", history_bookmakers=["pinnacle"], max_results=5, now=NOW,
    )  # fmt: skip
    assert any("no WTT men's singles event" in n for n in report.notes)
    assert [e for e, _ in api.calls] == ["account", "tournaments"]


# --- history file + live data ----------------------------------------------------------

PLAYERS = ["Wang Chuqin", "Lin Yun-Ju", "Truls Möregårdh", "Hugo Calderano", "Tomokazu Harimoto"]


def _history_rows(n: int) -> list[dict[str, object]]:
    start = NOW - timedelta(days=200)
    rows: list[dict[str, object]] = []
    for i in range(n):
        a, b = PLAYERS[i % 5], PLAYERS[(i + 1 + i // 5) % 5]
        if a == b:
            b = PLAYERS[(i + 2) % 5]
        rows.append(
            {
                "match_id": f"H{i}",
                "start_time": (start + timedelta(hours=6 * i)).isoformat(),
                "competition": "WTT Contender Doha, MS",
                "player_a": a,
                "player_b": b,
                "player_a_id": f"source-{i}",  # replaced by the shared wtt: key
                "winner": "A" if i % 3 else "B",
                "set_scores": "11-7,11-8,9-11,11-6" if i % 3 else "7-11,8-11,11-9,6-11",
            }
        )
    return rows


def test_history_and_live_share_players_and_train_the_model(
    tmp_path: Path, session: Session, write_csv: CsvWriter
) -> None:
    source = write_csv("wtt.csv", _history_rows(320))
    prepared, reports = import_history(session, source, None, tmp_path / "wtt")
    assert reports[0].inserted == 320 and prepared.players == 5

    # OddsPapi spells names "Surname, First" and has its own player ids.
    up = fixture("id-up", NOW + timedelta(hours=3), 0, 1, 2)
    up.update(participant1Name="Lin, Yun-Ju", participant2Name="Moregardh, Truls")
    state = LiveState.load(tmp_path / "state.json")
    api = FakeApi({"fixtures": [up], "odds-by-tournaments": []})
    client, _ = make_client(tmp_path, api)
    fetch(
        client, state, tournaments=[1], bookmaker="pinnacle",
        history_bookmakers=["pinnacle"], max_results=0, now=NOW,
    )  # fmt: skip
    rows, _ = database_rows(state)
    assert rows[0]["player_a_id"] == wtt.player_id("Lin Yun-Ju")
    load_into_db(session, state, tmp_path / "wtt")

    assert session.scalar(select(func.count()).select_from(Player)) == 5  # no duplicates
    live = session.scalar(select(Match).where(Match.external_id == "OP-id-up"))
    assert live is not None and live.player_a.name == "Lin Yun-Ju"  # history's spelling kept

    matches = load_matches(session)
    features = build_features(matches, load_odds_snapshots(session))
    report = predict_upcoming(
        matches, features, tmp_path / "log.csv", tmp_path / "pred.csv", 300, now=NOW
    )
    assert report.skipped_reason is None
    assert report.trained_on == 320 and report.predicted == 1
