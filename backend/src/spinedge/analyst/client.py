"""Calls the Claude API for one match analysis.

Request shape (Anthropic Python SDK, ``client.beta.messages.create``):

* ``model`` from settings (default ``claude-opus-5-5``), effort via
  ``output_config.effort`` (default ``medium``). Thinking is left at the model's
  adaptive default.
* Structured outputs: ``output_config.format`` with the JSON schema from
  :func:`spinedge.analyst.schemas.output_json_schema`; the reply is then
  validated again with Pydantic (which also enforces the ±5-point cap).
* The system prompt has no per-match data and carries ``cache_control``, so it
  can be served from the prompt cache across matches.
* Server-side refusal fallback (``fallbacks="default"``) is enabled; a final
  ``stop_reason == "refusal"`` is recorded as such, never parsed.

The SDK client is injected so tests (and the evaluation's dry runs) can use a
fake; nothing here is called at import time.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol, cast

from pydantic import ValidationError

from spinedge.analyst.prompts import PromptTemplate
from spinedge.analyst.schemas import AnalystView, MatchContext, output_json_schema
from spinedge.db.models import AnalysisStatus

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 16_000
MAX_ATTEMPTS = 2
"""One retry when the reply fails validation (never on refusals or API errors)."""


class MessagesAPI(Protocol):
    """The slice of ``anthropic.Anthropic().beta.messages`` we use."""

    def create(self, **kwargs: Any) -> Any: ...


@dataclass
class AnalystResult:
    """Outcome of one analysis attempt (stored and logged as-is)."""

    status: AnalysisStatus
    view: AnalystView | None = None
    raw_output: str | None = None
    error: str | None = None
    served_model: str | None = None
    request_id: str | None = None
    usage: dict[str, int | None] = field(default_factory=dict)


def _usage(response: Any) -> dict[str, int | None]:
    usage = getattr(response, "usage", None)
    return {
        "input_tokens": getattr(usage, "input_tokens", None),
        "output_tokens": getattr(usage, "output_tokens", None),
        "cache_read_tokens": getattr(usage, "cache_read_input_tokens", None),
    }


def _text(response: Any) -> str:
    """Concatenate the text blocks of a response (structured output is one text block)."""
    return "".join(b.text for b in response.content if getattr(b, "type", None) == "text")


class AnalystClient:
    """Builds the request, calls the API and validates the reply."""

    def __init__(
        self,
        messages: MessagesAPI,
        template: PromptTemplate,
        *,
        model: str,
        effort: str = "medium",
    ) -> None:
        self.messages = messages
        self.template = template
        self.model = model
        self.effort = effort

    def request(self, context: MatchContext) -> dict[str, Any]:
        """Keyword arguments for ``beta.messages.create`` (also used for logging)."""
        return {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
            "system": [
                {
                    "type": "text",
                    "text": self.template.system,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": self.template.render_user(context)}],
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": output_json_schema()},
            },
        }

    def analyze(self, context: MatchContext) -> AnalystResult:
        """Run the analysis; never raises for API or validation problems."""
        import anthropic  # deferred: the SDK is only needed when actually calling

        kwargs = self.request(context)
        result = AnalystResult(status=AnalysisStatus.ERROR)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self.messages.create(**kwargs)
            except anthropic.BadRequestError as exc:
                return AnalystResult(AnalysisStatus.ERROR, error=f"bad request: {exc.message}")
            except anthropic.AuthenticationError:
                return AnalystResult(
                    AnalysisStatus.ERROR,
                    error="authentication failed: set ANTHROPIC_API_KEY in backend/.env",
                )
            except anthropic.RateLimitError as exc:
                return AnalystResult(AnalysisStatus.ERROR, error=f"rate limited: {exc.message}")
            except anthropic.APIStatusError as exc:
                return AnalystResult(
                    AnalysisStatus.ERROR, error=f"API error {exc.status_code}: {exc.message}"
                )
            except anthropic.APIConnectionError as exc:
                return AnalystResult(AnalysisStatus.ERROR, error=f"connection error: {exc}")

            result = AnalystResult(
                status=AnalysisStatus.ERROR,
                served_model=getattr(response, "model", None),
                request_id=getattr(response, "_request_id", None),
                usage=_usage(response),
            )
            if response.stop_reason == "refusal":
                details = getattr(response, "stop_details", None)
                category = getattr(details, "category", None)
                result.status = AnalysisStatus.REFUSED
                result.error = f"model declined (category: {category})"
                return result
            if response.stop_reason == "max_tokens":
                result.status = AnalysisStatus.INVALID
                result.error = "reply hit max_tokens before finishing"
                return result

            result.raw_output = _text(response)
            try:
                result.view = AnalystView.model_validate(json.loads(result.raw_output))
                result.status = AnalysisStatus.OK
                return result
            except (json.JSONDecodeError, ValidationError) as exc:
                result.status = AnalysisStatus.INVALID
                result.error = f"invalid output (attempt {attempt}): {exc}"
                log.warning("analyst output failed validation: %s", exc)
        return result


def make_client(
    template: PromptTemplate, *, model: str, effort: str, api_key: str | None
) -> AnalystClient:
    """Create an :class:`AnalystClient` backed by the real Anthropic SDK."""
    import anthropic

    sdk = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    messages = cast(MessagesAPI, sdk.beta.messages)
    return AnalystClient(messages, template, model=model, effort=effort)
