"""Live data: OddsPapi client limits, parsers, sync into the database, prediction log."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from spinedge.db.models import Match, OddsSnapshot
from spinedge.live import parse
from spinedge.live.client import BudgetExceeded, OddsPapiClient, OddsPapiError, UsageLedger
from spinedge.live.predict import update_log
from spinedge.live.sync import LiveState, database_rows, fetch, load_into_db

NOW = datetime(2026, 11, 24, 12, 0, 0)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def fixture(fid: str, start: datetime, status: int, p1: int = 1, p2: int = 2) -> dict[str, Any]:
    return {
        "fixtureId": fid,
        "participant1Id": p1,
        "participant2Id": p2,
        "participant1Name": f"Player {p1}",
        "participant2Name": f"Player {p2}",
        "sportId": 25,
        "tournamentId": 36349,
        "tournamentName": "Liga Pro",
        "categoryName": "Czech Republic",
        "statusId": status,
        "startTime": _iso(start),
        "hasOdds": True,
    }


def winner_market(
    price_a: float, price_b: float, changed: str = "2026-11-24T11:00:00Z"
) -> dict[str, Any]:
    def player(price: float) -> dict[str, Any]:
        return {"players": {"0": {"active": True, "price": price, "changedAt": changed}}}

    return {
        "251": {"marketActive": True, "outcomes": {"251": player(price_a), "252": player(price_b)}}
    }


def odds_item(fid: str, books: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {"fixtureId": fid, "bookmakerOdds": books}


def history(
    entries_a: list[tuple[str, float]], entries_b: list[tuple[str, float]]
) -> dict[str, Any]:
    def side(entries: list[tuple[str, float]]) -> dict[str, Any]:
        return {
            "players": {"0": [{"createdAt": t, "price": p, "active": True} for t, p in entries]}
        }

    return {
        "fixtureId": "x",
        "bookmakers": {
            "pinnacle": {
                "markets": {"251": {"outcomes": {"251": side(entries_a), "252": side(entries_b)}}}
            }
        },
    }


class FakeApi:
    """httpx transport that serves canned responses and records calls."""

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        endpoint = request.url.path.rsplit("/", 1)[-1]
        params = dict(request.url.params)
        self.calls.append((endpoint, params))
        handler = self.routes.get(endpoint)
        body = handler(params) if callable(handler) else handler
        if isinstance(body, httpx.Response):
            return body
        if body is None:
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND", "message": "none"}})
        return httpx.Response(200, json=body)


def make_client(
    tmp_path: Path, api: FakeApi, budget: int = 100
) -> tuple[OddsPapiClient, list[float]]:
    sleeps: list[float] = []
    ledger = UsageLedger.load(tmp_path / "usage.json", budget)
    http = httpx.Client(base_url="https://api.test/v4", transport=httpx.MockTransport(api))
    client = OddsPapiClient(
        "secret-key", ledger, raw_dir=tmp_path / "raw", http=http, sleep=sleeps.append
    )
    return client, sleeps


# --- client --------------------------------------------------------------------


def test_budget_blocks_calls_before_sending(tmp_path: Path) -> None:
    api = FakeApi({"tournaments": []})
    client, _ = make_client(tmp_path, api, budget=2)
    client.tournaments()
    client.tournaments()
    with pytest.raises(BudgetExceeded):
        client.tournaments()
    assert len(api.calls) == 2
    assert UsageLedger.load(tmp_path / "usage.json", 2).used() == 2


def test_free_endpoints_and_rejected_keys_are_not_counted(tmp_path: Path) -> None:
    api = FakeApi(
        {
            "account": {"plan": "free"},
            "historical-odds": {"bookmakers": {}},
            "scores": httpx.Response(
                401, json={"error": {"code": "INVALID_API_KEY", "message": "bad"}}
            ),
            "odds": httpx.Response(
                400, json={"error": {"code": "INVALID_PARAMETER", "message": "x"}}
            ),
        }
    )
    client, _ = make_client(tmp_path, api)
    client.account()
    client.historical_odds("id1", ["pinnacle"])
    with pytest.raises(OddsPapiError, match="INVALID_API_KEY"):
        client.scores("id1")
    with pytest.raises(OddsPapiError, match="INVALID_PARAMETER"):
        client.get("odds", {"fixtureId": "id1"})
    assert client.ledger.by_endpoint() == {"odds": 1}  # processed errors still cost a request


def test_key_is_sent_but_never_saved(tmp_path: Path) -> None:
    api = FakeApi({"tournaments": [{"tournamentId": 1}]})
    client, _ = make_client(tmp_path, api)
    client.tournaments()
    assert api.calls[0][1]["apiKey"] == "secret-key"
    saved = list((tmp_path / "raw").rglob("*.json"))
    assert len(saved) == 1
    assert "secret-key" not in saved[0].read_text() + saved[0].name
    assert "secret-key" not in (tmp_path / "usage.json").read_text()


def test_calls_to_one_endpoint_are_paced(tmp_path: Path) -> None:
    api = FakeApi({"historical-odds": {"bookmakers": {}}})
    client, sleeps = make_client(tmp_path, api)
    client.historical_odds("a", ["pinnacle"])
    client.historical_odds("b", ["pinnacle"])
    assert len(sleeps) == 1 and 5.0 < sleeps[0] <= 6.0


def test_404_means_no_data(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path, FakeApi({"fixtures": None}))
    assert client.fixtures(1, NOW, NOW) == []


# --- parsers ---------------------------------------------------------------------


def test_parse_scores_documented_shape() -> None:
    payload = {
        "fixtureId": "id1",
        "scores": {
            "0": {"participant1Score": 3, "participant2Score": 1},
            "1": {"participant1Score": 11, "participant2Score": 9},
            "2": {"participant1Score": 8, "participant2Score": 11},
            "3": {"participant1Score": 11, "participant2Score": 7},
            "4": {"participant1Score": 12, "participant2Score": 10},
        },
    }
    r = parse.parse_scores(payload)
    assert (r.sets_a, r.sets_b, r.best_of, r.winner) == (3, 1, 5, "A")
    assert r.set_scores == "11-9,8-11,11-7,12-10"


def test_parse_scores_example_shape_with_periods() -> None:
    payload = {
        "fixtureId": "id1",
        "scores": {
            "periods": {
                "result": {"participant1Score": 0, "participant2Score": 3},
                "p1": {"participant1Score": 5, "participant2Score": 11},
                "p2": {"participant1Score": 9, "participant2Score": 11},
                "p3": {"participant1Score": 10, "participant2Score": 12},
            }
        },
    }
    r = parse.parse_scores(payload)
    assert (r.sets_a, r.sets_b, r.winner) == (0, 3, "B")


def test_parse_scores_falls_back_to_set_counts() -> None:
    payload = {"scores": {"0": {"participant1Score": 3, "participant2Score": 2}}}
    r = parse.parse_scores(payload)
    assert (r.sets_a, r.sets_b, r.set_points, r.best_of) == (3, 2, (), 5)


def test_parse_scores_rejects_unknown_shape() -> None:
    with pytest.raises(parse.ParseError, match="keys"):
        parse.parse_scores({"scores": {"foo": 1}})


def test_winner_prices_skip_suspended_and_internal_feeds() -> None:
    item = odds_item(
        "id1",
        {
            "pinnacle": {"markets": winner_market(1.5, 2.6)},
            "bet365": {"suspended": True, "markets": winner_market(1.4, 2.8)},
            "pinnacle+30": {"markets": winner_market(1.5, 2.6)},
            "1xbet": {"markets": {"999": {}}},
        },
    )
    assert parse.winner_prices(item) == {"pinnacle": (1.5, 2.6)}


def test_odds_payload_list_or_keyed() -> None:
    item = odds_item("id1", {})
    assert parse.fixtures_in_odds_payload([item]) == [item]
    assert parse.fixtures_in_odds_payload({"id1": item}) == [item]
    assert parse.fixtures_in_odds_payload(item) == [item]


def test_opening_closing_ignores_prices_after_the_start() -> None:
    start = datetime(2026, 11, 23, 18, 0)
    payload = history(
        [
            ("2026-11-23T10:00:00+00:00", 1.80),
            ("2026-11-23T17:55:00+00:00", 1.60),
            ("2026-11-23T18:05:00+00:00", 1.01),
        ],
        [("2026-11-23T10:05:00+00:00", 2.00), ("2026-11-23T17:50:00+00:00", 2.40)],
    )
    [line] = parse.opening_closing(payload, start)
    assert (line.open_a, line.open_b) == (1.80, 2.00)
    assert line.open_at == datetime(2026, 11, 23, 10, 5)
    assert (line.close_a, line.close_b) == (1.60, 2.40)
    assert line.close_at < start


# --- sync ------------------------------------------------------------------------


def live_api() -> FakeApi:
    up = NOW + timedelta(hours=3)
    done = NOW - timedelta(hours=20)
    started = NOW - timedelta(minutes=30)
    return FakeApi(
        {
            "fixtures": [
                fixture("id-up", up, 0, 1, 2),
                fixture("id-done", done, 2, 3, 4),
                fixture("id-live", started, 1, 5, 6),
                fixture("id-gone", done, 3, 7, 8),
            ],
            "odds-by-tournaments": [
                odds_item("id-up", {"pinnacle": {"markets": winner_market(1.7, 2.1)}}),
                odds_item("id-live", {"pinnacle": {"markets": winner_market(1.2, 4.0)}}),
            ],
            "scores": {
                "fixtureId": "id-done",
                "scores": {
                    "0": {"participant1Score": 3, "participant2Score": 0},
                    "1": {"participant1Score": 11, "participant2Score": 5},
                    "2": {"participant1Score": 11, "participant2Score": 6},
                    "3": {"participant1Score": 11, "participant2Score": 7},
                },
            },
            "historical-odds": history(
                [("2026-11-23T09:00:00+00:00", 1.5), ("2026-11-23T15:30:00+00:00", 1.4)],
                [("2026-11-23T09:00:00+00:00", 2.5), ("2026-11-23T15:30:00+00:00", 2.9)],
            ),
        }
    )


def run_sync(tmp_path: Path, api: FakeApi) -> tuple[LiveState, Any]:
    client, _ = make_client(tmp_path, api)
    state = LiveState.load(tmp_path / "state.json")
    report = fetch(
        client, state, tournaments=[36349], bookmaker="pinnacle",
        history_bookmakers=["pinnacle"], max_results=5, now=NOW,
    )  # fmt: skip
    return state, report


def test_sync_collects_fixtures_odds_results_and_history(tmp_path: Path) -> None:
    api = live_api()
    state, report = run_sync(tmp_path, api)
    assert report.fixtures_seen == 4
    assert report.odds_snapshots == 1  # the started match's price is ignored
    assert report.results_fetched == 1 and report.histories_fetched == 1
    assert [c[0] for c in api.calls].count("scores") == 1
    done = state.fixtures["id-done"]
    assert done["result"]["set_scores"] == "11-5,11-6,11-7"
    assert {o["kind"] for o in done["odds"]} == {"opening", "closing"}
    assert state.fixtures["id-live"]["odds"] == []


def test_sync_respects_the_budget(tmp_path: Path) -> None:
    api = live_api()
    client, _ = make_client(tmp_path, api, budget=1)
    state = LiveState.load(tmp_path / "state.json")
    report = fetch(
        client, state, tournaments=[36349], bookmaker="pinnacle",
        history_bookmakers=["pinnacle"], max_results=5, now=NOW,
    )  # fmt: skip
    assert [c[0] for c in api.calls] == ["account", "fixtures"]
    assert any("budget" in n.lower() for n in report.notes)
    assert len(state.fixtures) == 4  # what was fetched is kept


def test_database_rows_keep_started_matches_as_pending(tmp_path: Path) -> None:
    state, _ = run_sync(tmp_path, live_api())
    matches, odds = database_rows(state)
    by_id = {m["match_id"]: m for m in matches}
    assert set(by_id) == {"OP-id-up", "OP-id-done", "OP-id-live", "OP-id-gone"}
    assert by_id["OP-id-up"]["status"] == "scheduled"
    assert by_id["OP-id-live"]["status"] == "scheduled"  # started, result pending
    assert by_id["OP-id-done"]["winner"] == "A"
    assert by_id["OP-id-gone"]["status"] == "cancelled"
    assert {o["match_id"] for o in odds} == {"OP-id-up", "OP-id-done"}


def test_load_into_db_keeps_ids_stable(tmp_path: Path, session: Session) -> None:
    state, _ = run_sync(tmp_path, live_api())
    reports = load_into_db(session, state, tmp_path)
    assert all(not r.rejects for r in reports), [r.rejects for r in reports]
    assert session.scalar(select(Match).where(Match.external_id == "OP-id-done")).sets_a == 3
    assert len(session.scalars(select(OddsSnapshot)).all()) == 3
    before = dict(session.execute(select(Match.external_id, Match.id)).all())

    # The upcoming match finishes and its result arrives: same row, now completed.
    state.fixtures["id-up"].update(
        status_id=2, result={"sets_a": 1, "sets_b": 3, "set_scores": "", "best_of": 5}
    )
    load_into_db(session, state, tmp_path)
    after = dict(session.execute(select(Match.external_id, Match.id)).all())
    assert after == before
    up = session.scalar(select(Match).where(Match.external_id == "OP-id-up"))
    assert up.status == "completed" and up.sets_b == 3


def test_predicted_matches_get_their_results_first(tmp_path: Path) -> None:
    done = NOW - timedelta(hours=5)
    api = FakeApi(
        {
            "fixtures": [
                fixture(f"id{i}", done - timedelta(minutes=i), 2, 2 * i, 2 * i + 1)
                for i in range(1, 6)
            ],
            "odds-by-tournaments": [],
            "scores": lambda p: {"scores": {"0": {"participant1Score": 3, "participant2Score": 1}}},
            "historical-odds": None,
        }
    )
    client, _ = make_client(tmp_path, api)
    state = LiveState.load(tmp_path / "state.json")
    fetch(
        client, state, tournaments=[1], bookmaker="pinnacle", history_bookmakers=["pinnacle"],
        max_results=1, priority={"OP-id4"}, now=NOW,
    )  # fmt: skip
    asked = [p["fixtureId"] for e, p in api.calls if e == "scores"]
    assert asked == ["id4"]


# --- prediction log ---------------------------------------------------------------


def test_prediction_log_freezes_started_matches() -> None:
    log = pd.DataFrame(
        {
            "external_id": ["OP-a", "OP-b"],
            "start_time": [NOW - timedelta(hours=1), NOW + timedelta(hours=1)],
            "p_lgbm": [0.6, 0.4],
            "predicted_at": [NOW - timedelta(hours=2)] * 2,
            "trained_on": [500, 500],
        }
    )
    new = pd.DataFrame(
        {
            "external_id": ["OP-a", "OP-b", "OP-c"],
            "start_time": [
                NOW - timedelta(hours=1),
                NOW + timedelta(hours=1),
                NOW + timedelta(hours=2),
            ],
            "p_lgbm": [0.9, 0.45, 0.7],
            "predicted_at": [NOW] * 3,
            "trained_on": [510] * 3,
        }
    )
    merged, frozen = update_log(log, new, NOW)
    p = merged.set_index("external_id")["p_lgbm"]
    assert frozen == 1
    assert p["OP-a"] == 0.6  # already started: unchanged
    assert p["OP-b"] == 0.45 and p["OP-c"] == 0.7


def test_raw_responses_are_valid_json(tmp_path: Path) -> None:
    run_sync(tmp_path, live_api())
    for path in (tmp_path / "raw").rglob("*.json"):
        json.loads(path.read_text())


def test_rate_limited_calls_wait_and_retry(tmp_path: Path) -> None:
    replies = [
        httpx.Response(
            429, json={"error": {"code": "RATE_LIMITED", "message": "slow", "retryMs": 7000}}
        ),
        httpx.Response(200, json={"bookmakers": {}}),
    ]
    api = FakeApi({"historical-odds": lambda p: replies.pop(0)})
    client, sleeps = make_client(tmp_path, api)
    assert client.historical_odds("id1", ["sbobet"]) == {"bookmakers": {}}
    assert 7.0 < max(sleeps) < 8.0


def test_ledger_follows_the_server_count(tmp_path: Path) -> None:
    ledger = UsageLedger.load(tmp_path / "usage.json", 240)
    ledger.record("fixtures")
    ledger.observe_server_count(5)  # 4 requests made elsewhere (e.g. a manual test)
    assert ledger.used() == 5
    ledger.record("odds")
    ledger.observe_server_count(6)
    assert ledger.used() == 6
    assert UsageLedger.load(tmp_path / "usage.json", 240).used() == 6


def test_account_usage_reads_the_active_subscription() -> None:
    payload = {
        "current_subscription_id": "s2",
        "subscriptions": [
            {"subscription_id": "s1", "is_active": False, "request_count": 99, "request_limit": 1},
            {"subscription_id": "s2", "is_active": True, "request_count": 4, "request_limit": 250},
        ],
    }
    assert parse.account_usage(payload) == (4, 250)
    assert parse.account_usage({"subscriptions": []}) is None


def test_parse_scores_real_table_tennis_response() -> None:
    def score(a: int, b: int) -> dict[str, Any]:
        return {"participant1Score": a, "participant2Score": b, "updatedAt": "x", "startedAt": "x"}

    payload = {
        "fixtureId": "id2503634977113768",
        "scores": {
            "periods": {
                "result": score(3, 0),
                "p1": score(11, 7),
                "p2": score(11, 3),
                "p3": score(11, 6),
                "fulltime": score(3, 0),
            }
        },
    }
    r = parse.parse_scores(payload)
    assert (r.sets_a, r.sets_b, r.set_scores) == (3, 0, "11-7,11-3,11-6")


def test_in_play_history_gives_no_pre_match_lines() -> None:
    start = datetime(2026, 11, 23, 18, 30)
    payload = history([("2026-11-23T18:40:20.183Z", 2.1)], [("2026-11-23T18:40:20.183Z", 1.66)])
    assert parse.opening_closing(payload, start) == []
