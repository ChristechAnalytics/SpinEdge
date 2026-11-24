"""Runs one match analysis through any provider and validates the reply.

The provider (Claude or Gemini, see :mod:`spinedge.analyst.providers`) makes
the API call with the JSON schema from
:func:`spinedge.analyst.schemas.output_json_schema`. This module then:

* parses and validates the reply with Pydantic (which also enforces the
  ±5-point cap), retrying once if it is invalid;
* records refusals as ``refused`` without parsing them;
* turns API failures into an ``error`` result instead of raising.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from pydantic import ValidationError

from spinedge.analyst.prompts import PromptTemplate
from spinedge.analyst.providers import LLMProvider, ProviderError
from spinedge.analyst.schemas import AnalystView, MatchContext, output_json_schema
from spinedge.db.models import AnalysisStatus

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 2
"""One retry when the reply fails validation (never on refusals or API errors)."""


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


class AnalystClient:
    """Renders the prompt, calls the provider and validates the reply."""

    def __init__(self, provider: LLMProvider, template: PromptTemplate) -> None:
        self.provider = provider
        self.template = template

    @property
    def model(self) -> str:
        """Model id (part of the cache key)."""
        return self.provider.model

    @property
    def effort(self) -> str:
        """Effort setting, as logged."""
        return self.provider.effort

    def analyze(self, context: MatchContext) -> AnalystResult:
        """Run the analysis; never raises for API or validation problems."""
        user = self.template.render_user(context)
        schema = output_json_schema()
        result = AnalystResult(status=AnalysisStatus.ERROR)
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                reply = self.provider.complete(self.template.system, user, schema)
            except ProviderError as exc:
                return AnalystResult(AnalysisStatus.ERROR, error=str(exc))

            result = AnalystResult(
                status=AnalysisStatus.ERROR,
                raw_output=reply.text or None,
                served_model=reply.served_model,
                request_id=reply.request_id,
                usage=reply.usage,
            )
            if reply.stop == "refusal":
                result.status = AnalysisStatus.REFUSED
                result.error = f"model declined ({reply.detail})"
                return result
            if reply.stop == "max_tokens":
                result.status = AnalysisStatus.INVALID
                result.error = "reply hit the output limit before finishing"
                return result
            try:
                result.view = AnalystView.model_validate(json.loads(reply.text))
                result.status = AnalysisStatus.OK
                return result
            except (json.JSONDecodeError, ValidationError) as exc:
                result.status = AnalysisStatus.INVALID
                result.error = f"invalid output (attempt {attempt}): {exc}"
                log.warning("analyst output failed validation: %s", exc)
        return result
