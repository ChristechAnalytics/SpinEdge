"""LLM providers behind one small interface: Anthropic (Claude) and Google (Gemini).

Each provider turns (system prompt, user message, JSON schema) into a
:class:`RawReply`, or raises :class:`ProviderError`. Everything else
(validation, retries, caching, logging, the adjustment toggle) is shared and
lives in :mod:`spinedge.analyst.client` and :mod:`spinedge.analyst.service`.

SDKs are imported lazily, inside the methods that call them, so the rest of
the app never pays their import time.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

log = logging.getLogger(__name__)

Stop = Literal["complete", "refusal", "max_tokens"]
MAX_OUTPUT_TOKENS = 16_000


@dataclass
class RawReply:
    """A provider's reply in a common shape."""

    text: str
    stop: Stop
    detail: str | None = None
    """Why it was refused (when ``stop == "refusal"``)."""
    served_model: str | None = None
    request_id: str | None = None
    usage: dict[str, int | None] = field(default_factory=dict)


@dataclass
class WebSource:
    """A web page the research step cited."""

    title: str
    url: str


@dataclass
class ResearchReply:
    """Free-text findings from a web-search-grounded call, with its sources."""

    text: str
    sources: list[WebSource] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    served_model: str | None = None


class ProviderError(Exception):
    """The API call failed (auth, quota, rate limit, network, bad request...)."""


class LLMProvider(Protocol):
    """What the analyst needs from an LLM API."""

    name: str
    model: str
    effort: str

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> RawReply: ...

    def research(self, system: str, user: str) -> ResearchReply: ...


# --- Anthropic ----------------------------------------------------------------

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    """Claude via ``client.beta.messages.create``.

    Structured outputs (``output_config.format``), effort via ``output_config``,
    the system prompt marked for prompt caching, and server-side refusal
    fallback (``fallbacks="default"``). Thinking stays at the model's adaptive
    default.
    """

    name = "anthropic"

    def __init__(self, messages: Any, *, model: str, effort: str = "medium") -> None:
        self.messages = messages
        self.model = model
        self.effort = effort

    def research(self, system: str, user: str) -> ResearchReply:
        return _anthropic_research(system, user)

    def request(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Keyword arguments for ``beta.messages.create``."""
        return {
            "model": self.model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user}],
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        }

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> RawReply:
        import anthropic

        try:
            response = self.messages.create(**self.request(system, user, schema))
        except anthropic.AuthenticationError as exc:
            raise ProviderError("authentication failed: check ANTHROPIC_API_KEY") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError(f"rate limited: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(f"connection error: {exc}") from exc

        usage = getattr(response, "usage", None)
        reply = RawReply(
            text="".join(b.text for b in response.content if getattr(b, "type", None) == "text"),
            stop="complete",
            served_model=getattr(response, "model", None),
            request_id=getattr(response, "_request_id", None),
            usage={
                "input_tokens": getattr(usage, "input_tokens", None),
                "output_tokens": getattr(usage, "output_tokens", None),
                "cache_read_tokens": getattr(usage, "cache_read_input_tokens", None),
            },
        )
        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            reply.stop = "refusal"
            reply.detail = f"category: {getattr(details, 'category', None)}"
        elif response.stop_reason == "max_tokens":
            reply.stop = "max_tokens"
        return reply


# --- Google Gemini --------------------------------------------------------------

GEMINI_REFUSALS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"}
RETRY_STATUS = {429, 500, 503}
RETRY_WAITS = (10.0, 30.0, 60.0)
REQUEST_TIMEOUT_MS = 120_000
"""Per-request HTTP timeout for Gemini (2 minutes)."""
"""Seconds to wait before each retry of a rate-limited or overloaded request."""


def _anthropic_research(system: str, user: str) -> ResearchReply:
    raise ProviderError(
        "Web research currently needs the Gemini provider (SPINEDGE_LLM_PROVIDER=gemini)"
    )


class GeminiProvider:
    """Gemini via ``client.models.generate_content`` (``google-genai`` SDK).

    JSON output is constrained with ``response_mime_type="application/json"``
    plus ``response_json_schema``. Thinking is left at the model's default.
    Rate-limit (429) and overload (5xx) responses are retried with waits of
    10, 30 and 60 seconds, which matters on the free tier. Web research is
    optional, so it gets one attempt: the analysis goes ahead without it.
    """

    name = "gemini"

    def __init__(
        self, models: Any, *, model: str, effort: str = "default", owner: Any = None
    ) -> None:
        self.models = models
        self._owner = owner
        """The ``genai.Client`` that ``models`` belongs to. Holding a reference keeps it
        alive: a garbage-collected client closes its HTTP connection."""
        self.model = model
        self.effort = effort
        self.sleep = time.sleep

    def config(self, system: str, schema: dict[str, Any]) -> Any:
        """The ``GenerateContentConfig`` for a request."""
        from google.genai import types

        return types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> RawReply:
        return self._reply(self._generate(user, self.config(system, schema)))

    def research(self, system: str, user: str) -> ResearchReply:
        """Free-text answer grounded in Google Search, with the pages it used."""
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(google_search=types.GoogleSearch())],
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        response = self._generate(user, config, waits=())
        reply = self._reply(response)
        if reply.stop == "refusal":
            raise ProviderError(f"research refused ({reply.detail})")
        candidates = getattr(response, "candidates", None) or []
        meta = getattr(candidates[0], "grounding_metadata", None) if candidates else None
        sources: list[WebSource] = []
        seen: set[str] = set()
        for chunk in getattr(meta, "grounding_chunks", None) or []:
            web = getattr(chunk, "web", None)
            url = getattr(web, "uri", None)
            if url and url not in seen:
                seen.add(url)
                title = getattr(web, "title", None) or getattr(web, "domain", None) or url
                sources.append(WebSource(title=str(title), url=str(url)))
        queries = [str(q) for q in (getattr(meta, "web_search_queries", None) or [])]
        return ResearchReply(
            text=reply.text.strip(),
            sources=sources,
            queries=queries,
            served_model=reply.served_model,
        )

    def _generate(self, contents: str, config: Any, waits: tuple[float, ...] = RETRY_WAITS) -> Any:
        """``generate_content`` with retries for rate limits, overload and network errors."""
        import httpx2  # the HTTP library google-genai uses
        from google.genai import errors

        for attempt, wait in enumerate((0.0, *waits)):
            if wait:
                log.warning("Gemini busy or rate limited; retrying in %.0fs", wait)
                self.sleep(wait)
            try:
                return self.models.generate_content(
                    model=self.model, contents=contents, config=config
                )
            except errors.APIError as exc:
                retryable = exc.code in RETRY_STATUS and attempt < len(waits)
                if not retryable:
                    hint = " (check GEMINI_API_KEY)" if exc.code in (401, 403) else ""
                    raise ProviderError(f"API error {exc.code}: {exc.message}{hint}") from exc
            except httpx2.TransportError as exc:  # network problems: worth retrying
                if attempt >= len(waits):
                    raise ProviderError(f"connection error: {exc}") from exc
            except Exception as exc:  # anything else is a bug or misconfiguration
                raise ProviderError(f"{type(exc).__name__}: {exc}") from exc
        raise ProviderError("gave up after retries")  # pragma: no cover

    def _reply(self, response: Any) -> RawReply:
        usage = getattr(response, "usage_metadata", None)
        reply = RawReply(
            text="",
            stop="complete",
            served_model=getattr(response, "model_version", None),
            request_id=getattr(response, "response_id", None),
            usage={
                "input_tokens": getattr(usage, "prompt_token_count", None),
                "output_tokens": getattr(usage, "candidates_token_count", None),
                "cache_read_tokens": getattr(usage, "cached_content_token_count", None),
            },
        )
        feedback = getattr(response, "prompt_feedback", None)
        block = getattr(feedback, "block_reason", None)
        if block:
            reply.stop = "refusal"
            reply.detail = f"prompt blocked: {getattr(block, 'value', block)}"
            return reply
        candidates = getattr(response, "candidates", None) or []
        finish = getattr(candidates[0], "finish_reason", None) if candidates else None
        finish_name = str(getattr(finish, "value", finish or ""))
        if finish_name in GEMINI_REFUSALS:
            reply.stop = "refusal"
            reply.detail = f"finish reason: {finish_name}"
            return reply
        if finish_name == "MAX_TOKENS":
            reply.stop = "max_tokens"
        reply.text = response.text or ""
        return reply


# --- factory ------------------------------------------------------------------

# gemini-3.6-flash: stable, free tier. (gemini-3.8-flash returned 503 "high demand" on
# 2026-11-24; set SPINEDGE_LLM_MODEL=gemini-3.8-flash to try it.)
DEFAULT_MODELS = {"anthropic": "claude-opus-5-5", "gemini": "gemini-3.6-flash"}


def make_provider(
    provider: str, *, model: str | None, effort: str, api_key: str | None
) -> LLMProvider:
    """Create a provider backed by the real SDK."""
    if provider not in DEFAULT_MODELS:
        raise ValueError(
            f"Unknown LLM provider: {provider!r} (use one of {sorted(DEFAULT_MODELS)})"
        )
    model = model or DEFAULT_MODELS[provider]
    if provider == "anthropic":
        import anthropic

        sdk = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        return AnthropicProvider(sdk.beta.messages, model=model, effort=effort)
    if provider == "gemini":
        from google import genai
        from google.genai import types

        # Without a timeout a stalled request can hang forever; a timeout is retried.
        http = types.HttpOptions(timeout=REQUEST_TIMEOUT_MS)
        kwargs: dict[str, Any] = {"http_options": http}
        if api_key:
            kwargs["api_key"] = api_key
        client = genai.Client(**kwargs)
        return GeminiProvider(client.models, model=model, owner=client)
    raise ValueError(f"Unknown LLM provider: {provider!r}")
