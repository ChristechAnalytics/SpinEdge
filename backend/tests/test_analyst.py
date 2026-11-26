"""LLM analyst: schemas, context, prompts, client, cache, log and the adjustment toggle.

The Claude API is never called: a fake ``messages`` object stands in for
``anthropic.Anthropic().beta.messages``.
"""

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from spinedge.analyst.adjust import adjusted_probability, evaluate_adjustment, final_probability
from spinedge.analyst.client import AnalystClient
from spinedge.analyst.context import build_context, market_context
from spinedge.analyst.prompts import input_hash, load_template
from spinedge.analyst.providers import AnthropicProvider, GeminiProvider, ProviderError
from spinedge.analyst.schemas import AnalystView, output_json_schema
from spinedge.analyst.service import AnalystService, view_of
from spinedge.db.models import AnalysisStatus, Competition, Match, Player

START = datetime(2025, 3, 1, 12, 0)

VALID = {
    "summary": "Alice is the stronger player on ratings and form.",
    "market_view": "The line moved 4 points towards Alice in the last hour.",
    "model_vs_market": "Model 62% vs market 60%: a 2-point gap, within noise.",
    "key_factors": [
        {"factor": "Elo difference of 80", "direction": "favours_a", "importance": "high"}
    ],
    "risk_flags": [{"type": "small_sample", "detail": "Bob has 8 rated matches."}],
    "confidence": "medium",
    "suggested_adjustment": None,
}


# --- schemas -----------------------------------------------------------------


def test_valid_output_parses() -> None:
    view = AnalystView.model_validate(VALID)
    assert view.confidence == "medium" and view.suggested_adjustment is None


@pytest.mark.parametrize(
    "change",
    [
        {"suggested_adjustment": {"points": 6.0, "reasoning": "too big"}},
        {"confidence": "certain"},
        {"key_factors": [{"factor": "x", "direction": "up", "importance": "high"}]},
        {"surprise": "extra field"},
    ],
)
def test_invalid_output_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        AnalystView.model_validate({**VALID, **change})


def test_output_schema_is_closed_and_complete() -> None:
    schema = output_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(AnalystView.model_fields)


# --- context ------------------------------------------------------------------


def _snaps() -> pd.DataFrame:
    rows = [
        ("X", "opening", 2.00, 1.80, datetime(2025, 3, 1, 6, 0)),
        ("X", "intermediate", 1.80, 2.00, datetime(2025, 3, 1, 10, 0)),
        ("X", "intermediate", 1.20, 4.50, datetime(2025, 3, 1, 11, 30)),  # after as_of
        ("X", "closing", 1.10, 7.00, datetime(2025, 3, 1, 12, 5)),  # after start
    ]
    return pd.DataFrame(rows, columns=["bookmaker", "kind", "odds_a", "odds_b", "captured_at"])


def test_market_context_respects_decision_time() -> None:
    m = market_context(_snaps(), START, datetime(2025, 3, 1, 11, 0))
    assert m.available and m.bookmakers == 1
    move = m.moves[0]
    assert (move.latest_odds_a, move.latest_odds_b) == (1.80, 2.00)  # 11:30 snapshot excluded
    assert move.move_pp == pytest.approx(
        100 * (1 / 1.8 / (1 / 1.8 + 1 / 2) - 1 / 2 / (1 / 2 + 1 / 1.8)), abs=0.1
    )
    assert move.hours_before_start_of_latest == 2.0


def test_market_context_without_odds() -> None:
    empty = _snaps().iloc[0:0]
    assert market_context(empty, START, START).available is False


def _features() -> pd.Series:
    return pd.Series(
        {
            "elo_a": 1580.0,
            "elo_b": 1500.0,
            "elo_prob_a": 0.61,
            "matches_a": 40,
            "matches_b": 8,
            "form5_a": 0.8,
            "form5_b": 0.4,
            "form10_a": 0.7,
            "form10_b": 0.5,
            "form20_a": 0.65,
            "form20_b": float("nan"),
            "set_win_pct_a": 0.6,
            "set_win_pct_b": 0.45,
            "today_matches_a": 3,
            "today_matches_b": 0,
            "last24h_matches_a": 4,
            "last24h_matches_b": 1,
            "rest_days_a": 0.02,
            "rest_days_b": float("nan"),
            "h2h_matches": 0,
            "h2h_wins_a": 0,
        }
    )


def _match() -> pd.Series:
    return pd.Series(
        {
            "match_id": 1,
            "competition": "Test League",
            "start_time": pd.Timestamp(START),
            "best_of": 5,
            "player_a": "Alice",
            "player_b": "Bob",
        }
    )


def _context(notes: str | None = None, p: float = 0.62):  # type: ignore[no-untyped-def]
    return build_context(
        match=_match(),
        features=_features(),
        snapshots=_snaps(),
        model_probability_a=p,
        as_of=datetime(2025, 3, 1, 11, 0),
        notes=notes,
    )


def test_build_context_fields_and_gaps() -> None:
    ctx = _context(notes="  ")
    assert ctx.player_a.name == "Alice" and ctx.player_a.matches_today == 3
    assert ctx.player_b.form_last20 is None and ctx.notes is None
    assert ctx.as_of_utc == "2025-03-01T11:00Z"
    gaps = " ".join(ctx.data_gaps)
    assert (
        "only 8 rated matches" in gaps
        and "no head-to-head" in gaps
        and "only one bookmaker" in gaps.lower()
    )


# --- prompts ------------------------------------------------------------------


def test_prompt_template_renders_context() -> None:
    template = load_template("v1")
    assert template.tag == "analyst/v1"
    user = template.render_user(_context())
    assert "<match_data>" in user and '"model_probability_a": 0.62' in user
    assert "{context_json}" not in user


def test_input_hash_tracks_inputs() -> None:
    template = load_template("v1")
    assert input_hash(_context(), template) == input_hash(_context(), template)
    assert input_hash(_context(), template) != input_hash(_context(p=0.55), template)


def test_missing_prompt_version(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_template("v99")


# --- client -------------------------------------------------------------------


def _response(text: str = "", stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(
        stop_reason=stop_reason,
        stop_details=SimpleNamespace(category="cyber") if stop_reason == "refusal" else None,
        content=[SimpleNamespace(type="text", text=text)] if text else [],
        model="claude-opus-5-5",
        _request_id="req_test",
        usage=SimpleNamespace(input_tokens=1200, output_tokens=400, cache_read_input_tokens=0),
    )


class FakeMessages:
    """Returns queued responses and records every request."""

    def __init__(self, *responses: SimpleNamespace) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        return self.responses.pop(0)


def _client(fake: FakeMessages) -> AnalystClient:
    provider = AnthropicProvider(fake, model="claude-opus-5-5", effort="medium")
    return AnalystClient(provider, load_template("v1"))


def test_request_shape() -> None:
    fake = FakeMessages(_response(json.dumps(VALID)))
    _client(fake).analyze(_context())
    kw = fake.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"]["effort"] == "medium"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "Alice" not in kw["system"][0]["text"]  # no per-match data in the cached prefix
    assert "temperature" not in kw and "thinking" not in kw


def test_client_ok() -> None:
    result = _client(FakeMessages(_response(json.dumps(VALID)))).analyze(_context())
    assert result.status == AnalysisStatus.OK and result.view is not None
    assert result.usage["input_tokens"] == 1200 and result.request_id == "req_test"


def test_client_refusal_is_not_parsed() -> None:
    result = _client(FakeMessages(_response(stop_reason="refusal"))).analyze(_context())
    assert result.status == AnalysisStatus.REFUSED and "cyber" in (result.error or "")


def test_client_retries_once_on_invalid_output() -> None:
    bad = json.dumps({**VALID, "suggested_adjustment": {"points": 9, "reasoning": "x"}})
    fake = FakeMessages(_response(bad), _response(json.dumps(VALID)))
    assert _client(fake).analyze(_context()).status == AnalysisStatus.OK
    assert len(fake.calls) == 2

    fake = FakeMessages(_response("not json"), _response("still not json"))
    assert _client(fake).analyze(_context()).status == AnalysisStatus.INVALID


# --- service: cache and log -----------------------------------------------------


def _seed_match(session: Session) -> None:
    comp = Competition(external_id="t", name="Test League")
    a, b = Player(external_id="a", name="Alice"), Player(external_id="b", name="Bob")
    session.add_all([comp, a, b])
    session.flush()
    session.add(
        Match(
            id=1,
            external_id="M1",
            competition_id=comp.id,
            start_time=START,
            player_a_id=a.id,
            player_b_id=b.id,
            status="scheduled",
        )
    )
    session.commit()


def test_cache_avoids_repeat_calls_and_logs(session: Session, tmp_path: Path) -> None:
    _seed_match(session)
    fake = FakeMessages(_response(json.dumps(VALID)), _response(json.dumps(VALID)))
    service = AnalystService(session, _client(fake), tmp_path / "logs")

    first = service.analyze(_context())
    second = service.analyze(_context())
    assert first.id == second.id and len(fake.calls) == 1
    assert view_of(second) is not None

    service.analyze(_context(p=0.55))  # new inputs -> new call
    assert len(fake.calls) == 2

    lines = (
        next((tmp_path / "logs").glob("analyst-*.jsonl")).read_text(encoding="utf-8").splitlines()
    )
    entry = json.loads(lines[0])
    assert entry["prompt_version"] == "analyst/v1" and "<match_data>" in entry["user_prompt"]
    assert entry["status"] == "ok" and entry["raw_output"]


def test_errors_are_not_cached(session: Session, tmp_path: Path) -> None:
    _seed_match(session)
    fake = FakeMessages(_response("bad"), _response("bad"), _response(json.dumps(VALID)))
    service = AnalystService(session, _client(fake), tmp_path / "logs")
    assert service.analyze(_context()).status == AnalysisStatus.INVALID
    assert service.analyze(_context()).status == AnalysisStatus.OK  # retried, not served from cache


# --- adjustment toggle ----------------------------------------------------------


def test_final_probability_toggle() -> None:
    view = AnalystView.model_validate(
        {**VALID, "suggested_adjustment": {"points": -4.0, "reasoning": "late move"}}
    )
    assert final_probability(0.60, view, enabled=False) == 0.60
    assert final_probability(0.60, view, enabled=True) == pytest.approx(0.56)
    assert adjusted_probability(0.02, view) == 0.01  # clipped
    assert final_probability(0.60, None, enabled=True) == 0.60


def test_evaluate_adjustment_verdicts() -> None:
    # The model is under-confident: it says 55% / 45% where the truth is 65% / 35%.
    # A +5 / -5 adjustment moves it halfway to the truth.
    group_a = pd.DataFrame(
        {"p_model": 0.55, "adjustment_pp": 5.0, "a_won": [1.0] * 65 + [0.0] * 35}
    )
    group_b = pd.DataFrame(
        {"p_model": 0.45, "adjustment_pp": -5.0, "a_won": [1.0] * 35 + [0.0] * 65}
    )
    helpful = pd.concat([group_a, group_b], ignore_index=True)
    harmful = helpful.assign(adjustment_pp=-helpful["adjustment_pp"])
    none = helpful.assign(adjustment_pp=0.0)

    assert evaluate_adjustment(helpful).improves
    assert not evaluate_adjustment(harmful).improves
    result = evaluate_adjustment(none)
    assert not result.improves and result.n_adjusted == 0 and "off" in result.verdict().lower()


# --- Gemini provider (real google-genai response/error objects, no network) -----


def _gemini_response(text: str = "", finish: str = "STOP", blocked: str | None = None) -> Any:
    from google.genai import types

    feedback = (
        types.GenerateContentResponsePromptFeedback(block_reason=blocked) if blocked else None
    )
    candidates = (
        []
        if blocked
        else [
            types.Candidate(
                content=types.Content(parts=[types.Part(text=text)], role="model"),
                finish_reason=finish,
            )
        ]
    )
    return types.GenerateContentResponse(
        candidates=candidates,
        prompt_feedback=feedback,
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=1300, candidates_token_count=500
        ),
        model_version="gemini-3.8-flash",
        response_id="resp_1",
    )


class FakeModels:
    """Stands in for ``genai.Client().models``: returns or raises queued items."""

    def __init__(self, *items: Any) -> None:
        self.items = list(items)
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _gemini(fake: FakeModels) -> tuple[AnalystClient, GeminiProvider, list[float]]:
    provider = GeminiProvider(fake, model="gemini-3.8-flash")
    waits: list[float] = []
    provider.sleep = waits.append  # type: ignore[assignment]
    return AnalystClient(provider, load_template("v1")), provider, waits


def test_gemini_request_and_ok_reply() -> None:
    fake = FakeModels(_gemini_response(json.dumps(VALID)))
    client, _, _ = _gemini(fake)
    result = client.analyze(_context())
    assert result.status == AnalysisStatus.OK and result.view is not None
    assert result.usage["input_tokens"] == 1300 and result.request_id == "resp_1"

    call = fake.calls[0]
    assert call["model"] == "gemini-3.8-flash"
    assert "<match_data>" in call["contents"]
    config = call["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema == output_json_schema()
    assert "Alice" not in config.system_instruction  # rules only, no match data


def test_gemini_safety_stop_and_blocked_prompt_are_refusals() -> None:
    client, _, _ = _gemini(FakeModels(_gemini_response("", finish="SAFETY")))
    assert client.analyze(_context()).status == AnalysisStatus.REFUSED

    client, _, _ = _gemini(FakeModels(_gemini_response(blocked="PROHIBITED_CONTENT")))
    result = client.analyze(_context())
    assert result.status == AnalysisStatus.REFUSED and "PROHIBITED_CONTENT" in (result.error or "")


def test_gemini_retries_rate_limits_then_succeeds() -> None:
    from google.genai import errors

    busy = errors.ClientError(429, {"error": {"code": 429, "message": "Resource exhausted"}})
    client, _, waits = _gemini(FakeModels(busy, busy, _gemini_response(json.dumps(VALID))))
    assert client.analyze(_context()).status == AnalysisStatus.OK
    assert waits == [10.0, 30.0]


def test_gemini_research_is_not_retried() -> None:
    from google.genai import errors

    quota = errors.ClientError(429, {"error": {"code": 429, "message": "exceeded quota"}})
    fake = FakeModels(quota)
    _, provider, waits = _gemini(fake)
    with pytest.raises(ProviderError, match="429"):
        provider.research("system", "user")
    assert waits == [] and len(fake.calls) == 1


def test_gemini_bad_key_is_an_error_not_retried() -> None:
    from google.genai import errors

    denied = errors.ClientError(403, {"error": {"code": 403, "message": "API key not valid"}})
    fake = FakeModels(denied)
    client, _, waits = _gemini(fake)
    result = client.analyze(_context())
    assert result.status == AnalysisStatus.ERROR and "GEMINI_API_KEY" in (result.error or "")
    assert waits == [] and len(fake.calls) == 1


def test_provider_factory_defaults() -> None:
    from spinedge.analyst.providers import DEFAULT_MODELS, make_provider

    assert DEFAULT_MODELS["gemini"] == "gemini-3.6-flash"
    provider = make_provider("gemini", model=None, effort="medium", api_key="test-key")
    assert provider.name == "gemini" and provider.model == "gemini-3.6-flash"
    with pytest.raises(ValueError):
        make_provider("other", model=None, effort="medium", api_key=None)


def test_gemini_client_is_kept_alive() -> None:
    """Regression: a garbage-collected genai.Client closes its connection."""
    import gc

    from spinedge.analyst.providers import make_provider

    provider = make_provider("gemini", model=None, effort="medium", api_key="test-key")
    gc.collect()
    assert getattr(provider, "_owner", None) is not None


def test_gemini_unexpected_errors_are_not_retried() -> None:
    fake = FakeModels(RuntimeError("Cannot send a request, as the client has been closed."))
    client, _, waits = _gemini(fake)
    result = client.analyze(_context())
    assert result.status == AnalysisStatus.ERROR and "RuntimeError" in (result.error or "")
    assert waits == [] and len(fake.calls) == 1
