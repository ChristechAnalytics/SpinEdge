"""Web research for upcoming matches (LLM with Google Search grounding).

Research runs **only before a match starts**, so it can never contain the
result; :func:`run_research` refuses otherwise. Each run is stored in
``match_research`` with its findings, the cited sources and the search
queries, and the latest successful row is passed to the analyst as untrusted
``web_research`` context. Every call is also appended to the analyst log.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from spinedge.analyst.prompts import PromptTemplate
from spinedge.analyst.providers import LLMProvider, ProviderError
from spinedge.analyst.schemas import WebResearch, WebSourceRef
from spinedge.db.models import MatchResearch
from spinedge.timeutils import utcnow

RESEARCH_SYSTEM = (
    "You are a careful sports researcher. You search the web and report only facts you "
    "found, with their sources and dates. You never guess and never give betting tips."
)


class ResearchNotAllowed(ValueError):
    """Research was requested for a match that has already started."""


def latest_research(session: Session, match_id: int) -> MatchResearch | None:
    """The most recent successful research for a match."""
    return session.scalars(
        select(MatchResearch)
        .where(MatchResearch.match_id == match_id, MatchResearch.status == "ok")
        .order_by(MatchResearch.created_at.desc(), MatchResearch.id.desc())
    ).first()


QUOTA_PAUSE = timedelta(hours=1)
"""After a quota error, web research is skipped for this long instead of failing again."""


def is_quota_error(error: str | None) -> bool:
    """True for a provider rate-limit or quota error (HTTP 429)."""
    return bool(error) and ("429" in str(error) or "quota" in str(error).lower())


def research_paused(session: Session) -> bool:
    """True when web research hit a quota error recently, for any match."""
    since = utcnow() - QUOTA_PAUSE
    rows = session.scalars(
        select(MatchResearch.error).where(
            MatchResearch.status == "error", MatchResearch.created_at >= since
        )
    ).all()
    return any(is_quota_error(e) for e in rows)


def failure_message(error: str | None) -> str:
    """Why web research is missing from an analysis, in plain words."""
    if is_quota_error(error):
        return (
            "Web research skipped: the Google Search quota on your Gemini key is used up "
            "(it usually resets within a day). This analysis uses the odds and match "
            "history only."
        )
    return f"Web research failed ({error}). This analysis uses the odds and match history only."


def as_context(row: MatchResearch | None) -> WebResearch | None:
    """Research row -> analyst context (None when there is none)."""
    if row is None or not row.findings:
        return None
    sources = [WebSourceRef(**s) for s in json.loads(row.sources_json or "[]")]
    return WebResearch(
        searched_at_utc=f"{row.created_at:%Y-%m-%dT%H:%MZ}",
        findings=row.findings,
        sources=sources,
    )


def research_prompt(template: PromptTemplate, match: pd.Series) -> str:
    if not template.research:
        raise ValueError(f"prompt {template.tag} has no research.md")
    return (
        template.research.replace("{player_a}", str(match["player_a"]))
        .replace("{player_b}", str(match["player_b"]))
        .replace("{competition}", str(match["competition"]))
        .replace("{start_time}", f"{pd.Timestamp(match['start_time']):%Y-%m-%d %H:%M}")
    )


def run_research(
    session: Session,
    provider: LLMProvider,
    template: PromptTemplate,
    match: pd.Series,
    now: datetime,
    log_dir: Path | None = None,
) -> MatchResearch:
    """Search the web about an upcoming match and store the result (ok or error)."""
    start = pd.Timestamp(match["start_time"]).to_pydatetime()
    if start <= now:
        raise ResearchNotAllowed("Web research is only done before a match starts.")
    prompt = research_prompt(template, match)
    row = MatchResearch(match_id=int(match["match_id"]), model=provider.model, status="ok")
    try:
        reply = provider.research(RESEARCH_SYSTEM, prompt)
        row.findings = reply.text or "No relevant information found."
        row.sources_json = json.dumps([asdict(s) for s in reply.sources])
        row.queries_json = json.dumps(reply.queries)
    except ProviderError as exc:
        row.status = "error"
        row.error = str(exc)
    session.add(row)
    session.commit()
    if log_dir is not None:
        _log(log_dir, row, prompt)
    return row


def _log(log_dir: Path, row: MatchResearch, prompt: str) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    entry = {
        "time": now.isoformat(),
        "kind": "research",
        "match_id": row.match_id,
        "model": row.model,
        "status": row.status,
        "prompt": prompt,
        "findings": row.findings,
        "sources": json.loads(row.sources_json or "[]"),
        "queries": json.loads(row.queries_json or "[]"),
        "error": row.error,
    }
    with (log_dir / f"analyst-{now:%Y-%m-%d}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
