"""Web research for upcoming live matches: only before the start, stored with sources,
passed to the analyst as untrusted context."""

import json
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from spinedge.analyst.providers import ProviderError, RawReply, ResearchReply, WebSource
from spinedge.analyst.research import ResearchNotAllowed, run_research
from spinedge.api.main import create_app
from spinedge.config import Settings
from spinedge.db.session import get_engine, init_db, make_session_factory
from spinedge.ingest.importer import import_matches
from spinedge.timeutils import utcnow
from tests.conftest import CsvWriter

VIEW = {
    "summary": "A is favoured.",
    "market_view": "No big move.",
    "model_vs_market": "Close.",
    "key_factors": [{"factor": "Rating", "direction": "favours_a", "importance": "high"}],
    "risk_flags": [],
    "confidence": "low",
    "suggested_adjustment": None,
}


class FakeProvider:
    name = "gemini"
    model = "fake-model"
    effort = "default"

    def __init__(self, fail_research: bool = False) -> None:
        self.prompts: list[str] = []
        self.research_calls = 0
        self.fail_research = fail_research

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> RawReply:
        self.prompts.append(user)
        return RawReply(text=json.dumps(VIEW), stop="complete", served_model="fake-model")

    def research(self, system: str, user: str) -> ResearchReply:
        self.research_calls += 1
        if self.fail_research:
            raise ProviderError("quota")
        return ResearchReply(
            text="- Player One withdrew from a tournament last week (league site).",
            sources=[WebSource(title="League news", url="https://example.org/news")],
            queries=["Player One table tennis"],
        )


def _live_rows() -> list[dict[str, object]]:
    now = utcnow()
    rows: list[dict[str, object]] = []
    for i in range(6):
        rows.append(
            {
                "match_id": f"OP-past{i}",
                "start_time": (now - timedelta(days=1, hours=i)).isoformat(),
                "competition": "Liga Pro",
                "player_a": "Player One" if i % 2 == 0 else "Player Two",
                "player_b": "Player Three",
                "status": "completed",
                "winner": "A",
                "set_scores": "11-5,11-6,11-7",
            }
        )
    rows.append(
        {
            "match_id": "OP-next",
            "start_time": (now + timedelta(hours=3)).isoformat(),
            "competition": "Liga Pro",
            "player_a": "Player One",
            "player_b": "Player Two",
            "status": "scheduled",
        }
    )
    return rows


@pytest.fixture
def live_client(tmp_path: Path, write_csv: CsvWriter) -> Iterator[TestClient]:
    db = tmp_path / "live.db"
    engine = get_engine(f"sqlite:///{db.as_posix()}")
    init_db(engine)
    with make_session_factory(engine)() as session:
        report = import_matches(session, write_csv("matches.csv", _live_rows()))
        assert not report.rejects
    engine.dispose()
    settings = Settings(
        database_url=f"sqlite:///{db.as_posix()}",
        predictions_path=tmp_path / "none.csv",
        dataset_label="Live test",
        llm_provider="gemini",
        llm_model="fake-model",
        llm_prompt_version="v3",
        llm_log_dir=tmp_path / "logs",
    )
    with TestClient(create_app(settings)) as c:
        yield c


def _upcoming_id(client: TestClient) -> int:
    return int(client.get("/matches", params={"status": "upcoming"}).json()["items"][0]["id"])


def test_research_runs_once_before_the_analysis(
    live_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeProvider()
    monkeypatch.setattr("spinedge.analyst.providers.make_provider", lambda *a, **k: fake)
    mid = _upcoming_id(live_client)

    before = live_client.get(f"/analyst/{mid}").json()
    assert before["web_research_unavailable"] is None and before["research"] is None

    made = live_client.post(f"/analyst/{mid}").json()
    assert made["status"] == "ok" and fake.research_calls == 1
    assert made["research"]["sources"] == [
        {"title": "League news", "url": "https://example.org/news"}
    ]
    ctx = json.loads(fake.prompts[0].split("<match_data>")[1].split("</match_data>")[0])
    assert "withdrew" in ctx["web_research"]["findings"]
    assert ctx["recent_matches_a"], "player history is included"

    # A second request reuses the stored research and the cached analysis.
    again = live_client.post(f"/analyst/{mid}").json()
    cached = live_client.get(f"/analyst/{mid}").json()
    assert fake.research_calls == 1 and len(fake.prompts) == 1
    assert again["status"] == cached["status"] == "ok" and cached["research"] is not None

    # refresh=true searches again.
    live_client.post(f"/analyst/{mid}", params={"refresh": True})
    assert fake.research_calls == 2


def test_failed_research_does_not_block_the_analysis(
    live_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeProvider(fail_research=True)
    monkeypatch.setattr("spinedge.analyst.providers.make_provider", lambda *a, **k: fake)
    made = live_client.post(f"/analyst/{_upcoming_id(live_client)}").json()
    assert made["status"] == "ok" and made["research"] is None
    ctx = json.loads(fake.prompts[0].split("<match_data>")[1].split("</match_data>")[0])
    assert ctx["web_research"] is None
    assert "quota" in made["web_research_unavailable"]


def test_quota_error_pauses_research(
    live_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeProvider(fail_research=True)
    monkeypatch.setattr("spinedge.analyst.providers.make_provider", lambda *a, **k: fake)
    match_id = _upcoming_id(live_client)
    live_client.post(f"/analyst/{match_id}")
    again = live_client.post(f"/analyst/{match_id}?refresh=true").json()
    # The quota error pauses research: no second search, and the reason is shown.
    assert fake.research_calls == 1
    assert again["status"] == "ok" and "quota" in again["web_research_unavailable"]
    shown = live_client.get(f"/analyst/{match_id}").json()
    assert "quota" in shown["web_research_unavailable"]


def test_no_research_for_finished_matches(
    live_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeProvider()
    monkeypatch.setattr("spinedge.analyst.providers.make_provider", lambda *a, **k: fake)
    done = live_client.get("/matches", params={"status": "completed", "limit": 1}).json()
    made = live_client.post(f"/analyst/{done['items'][0]['id']}").json()
    assert fake.research_calls == 0
    assert "before a match starts" in made["web_research_unavailable"]


def test_run_research_refuses_started_matches(live_client: TestClient) -> None:
    store = live_client.app.state.store  # type: ignore[attr-defined]
    factory = live_client.app.state.session_factory  # type: ignore[attr-defined]
    from spinedge.analyst.prompts import load_template

    past = store.matches[store.matches["status"] == "completed"].iloc[0]
    with factory() as session, pytest.raises(ResearchNotAllowed):
        run_research(session, FakeProvider(), load_template("v3"), past, now=utcnow())
