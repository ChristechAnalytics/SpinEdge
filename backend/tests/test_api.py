"""API endpoints against a small synthetic dataset (no LLM calls: a fake provider is used)."""

import json
from collections.abc import Iterator
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from spinedge.analyst.providers import RawReply
from spinedge.api.main import create_app
from spinedge.config import Settings
from spinedge.db.queries import load_matches, load_odds_snapshots
from spinedge.db.session import get_engine, init_db, make_session_factory
from spinedge.features import build_features
from spinedge.ingest.importer import import_matches, import_odds
from spinedge.ingest.synthetic import SynthConfig, generate

VALID_VIEW = {
    "summary": "A is favoured on rating.",
    "market_view": "The line barely moved.",
    "model_vs_market": "Model and market agree within 2 points.",
    "key_factors": [{"factor": "Elo gap", "direction": "favours_a", "importance": "high"}],
    "risk_flags": [],
    "confidence": "medium",
    "suggested_adjustment": {"points": 3.0, "reasoning": "late move"},
}


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    tmp = tmp_path_factory.mktemp("api")
    db = tmp / "api.db"
    engine = get_engine(f"sqlite:///{db.as_posix()}")
    init_db(engine)
    data = generate(tmp / "data", SynthConfig(n_players=24, days=40, groups_per_day=3, seed=3))
    with make_session_factory(engine)() as session:
        import_matches(session, data.matches_csv)
        import_odds(session, data.odds_csv)
        matches, snaps = load_matches(session), load_odds_snapshots(session)
    engine.dispose()

    # Stand-in for walk-forward predictions: model = Elo, plus the market baselines.
    feats = build_features(matches, snaps)
    preds = pd.DataFrame(
        {
            "start_time": feats["start_time"],
            "status": feats["status"],
            "a_won": feats["a_won"],
            "p_lgbm": feats["elo_prob_a"],
            "p_elo": feats["elo_prob_a"],
            "p_market_open": feats["market_open_prob_a"],
            "p_market_close": feats["market_close_prob_a"],
        }
    )
    preds_path = tmp / "predictions.csv"
    preds.to_csv(preds_path)

    settings = Settings(
        database_url=f"sqlite:///{db.as_posix()}",
        predictions_path=preds_path,
        dataset_label="Test data",
        llm_provider="gemini",
        llm_model="fake-model",
        llm_log_dir=tmp / "logs",
    )
    with TestClient(create_app(settings)) as c:
        yield c


def _first_id(client: TestClient, status: str) -> int:
    return int(
        client.get("/matches", params={"status": status, "limit": 1}).json()["items"][0]["id"]
    )


def test_health(client: TestClient) -> None:
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["dataset"] == "Test data" and body["matches"] > 0


def test_matches_list_filters_and_paging(client: TestClient) -> None:
    body = client.get("/matches", params={"limit": 5}).json()
    assert len(body["items"]) == 5 and body["total"] > 5 and body["competitions"]
    times = [m["start_time"] for m in body["items"]]
    assert times == sorted(times, reverse=True)  # newest first

    comp = body["competitions"][0]
    filtered = client.get("/matches", params={"competition": comp, "limit": 50}).json()
    assert {m["competition"] for m in filtered["items"]} == {comp}

    name = body["items"][0]["player_a"]["name"].split()[0]
    found = client.get("/matches", params={"search": name}).json()["items"]
    assert all(
        name.lower() in (m["player_a"]["name"] + m["player_b"]["name"]).lower() for m in found
    )


def test_upcoming_matches(client: TestClient) -> None:
    items = client.get("/matches/upcoming").json()["items"]
    assert items and all(m["status"] == "scheduled" for m in items)
    assert [m["start_time"] for m in items] == sorted(m["start_time"] for m in items)
    first = items[0]
    assert first["model_prob_a"] is not None and first["market_prob_a"] is not None
    assert first["edge_a"] == pytest.approx(first["model_prob_a"] - first["market_prob_a"])


def test_match_detail(client: TestClient) -> None:
    mid = _first_id(client, "completed")
    body = client.get(f"/matches/{mid}").json()
    start = body["match"]["start_time"]
    assert body["match"]["winner"] in ("A", "B")
    assert body["sets"] and body["odds"]
    assert all(o["captured_at"] < start for o in body["odds"])  # no in-play odds
    keys = {f["key"] for f in body["factors"]}
    assert {"elo", "form5", "today", "rest", "h2h"} <= keys
    assert all(h["start_time"] < start for h in body["head_to_head"])
    assert body["prediction"]["llm_adjustment_enabled"] is False


def test_missing_match_is_404(client: TestClient) -> None:
    assert client.get("/matches/999999").status_code == 404
    assert client.get("/predict/999999").status_code == 404
    assert client.get("/analyst/999999").status_code == 404


def test_predict(client: TestClient) -> None:
    mid = _first_id(client, "upcoming")
    p = client.get(f"/predict/{mid}").json()
    assert 0 < p["model_prob_a"] < 1 and p["displayed_prob_a"] == p["model_prob_a"]


def test_player_profile(client: TestClient) -> None:
    mid = _first_id(client, "completed")
    pid = client.get(f"/matches/{mid}").json()["match"]["player_a"]["id"]
    body = client.get(f"/players/{pid}").json()
    assert body["matches_played"] == body["wins"] + body["losses"]
    assert body["rating_history"] and len(body["form_last10"]) <= 10
    assert client.get("/players/999999").status_code == 404


def test_track_record(client: TestClient) -> None:
    body = client.get("/track-record", params={"history_limit": 20}).json()
    names = {m["name"] for m in body["metrics"]}
    assert {"lgbm", "market_close"} <= names
    assert body["calibration"] and len(body["history"]) == 20
    assert body["betting"] is not None and body["betting"]["edge_threshold"] == 0.03


class FakeProvider:
    name = "gemini"
    model = "fake-model"
    effort = "default"

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> RawReply:
        self.calls += 1
        return RawReply(text=json.dumps(VALID_VIEW), stop="complete", served_model="fake-model")


def test_analyst_get_then_generate(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeProvider()
    monkeypatch.setattr("spinedge.analyst.providers.make_provider", lambda *a, **k: fake)
    mid = _first_id(client, "upcoming")

    before = client.get(f"/analyst/{mid}").json()
    assert before["status"] == "none" and before["ai_generated"] is True and fake.calls == 0

    made = client.post(f"/analyst/{mid}").json()
    assert made["status"] == "ok" and made["view"]["confidence"] == "medium"
    assert made["adjusted_prob_a"] == pytest.approx(made["model_prob_a"] + 0.03)
    assert made["displayed_prob_a"] == made["model_prob_a"]  # toggle is off

    again = client.post(f"/analyst/{mid}").json()
    cached = client.get(f"/analyst/{mid}").json()
    assert fake.calls == 1  # second POST and the GET came from the cache
    assert again["status"] == cached["status"] == "ok"
