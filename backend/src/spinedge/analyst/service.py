"""Cached analyses with a full review log.

* **Cache:** results are stored in ``match_analyses`` keyed by (match, prompt
  version, model, input hash). Repeat requests for unchanged inputs cost
  nothing. Successful and refused analyses are cached; errors and invalid
  replies are not, so they are retried next time.
* **Log:** every API call appends one JSON line to
  ``<llm_log_dir>/analyst-YYYY-MM-DD.jsonl`` with the exact user prompt, the
  prompt version and hash, the raw output, status, usage and request id.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from spinedge.analyst.client import AnalystClient, AnalystResult
from spinedge.analyst.prompts import context_json, input_hash
from spinedge.analyst.schemas import AnalystView, MatchContext
from spinedge.db.models import AnalysisStatus, MatchAnalysis

CACHED_STATUSES = (AnalysisStatus.OK, AnalysisStatus.REFUSED)


class AnalystService:
    """Get an analysis for a match, from the cache when possible."""

    def __init__(self, session: Session, client: AnalystClient, log_dir: Path) -> None:
        self.session = session
        self.client = client
        self.log_dir = log_dir

    def cached(self, context: MatchContext) -> MatchAnalysis | None:
        """The stored analysis for exactly these inputs, if any."""
        key = input_hash(context, self.client.template)
        return self.session.scalars(
            select(MatchAnalysis).where(
                MatchAnalysis.match_id == context.match_id,
                MatchAnalysis.prompt_version == self.client.template.tag,
                MatchAnalysis.model == self.client.model,
                MatchAnalysis.input_hash == key,
                MatchAnalysis.status.in_(CACHED_STATUSES),
            )
        ).first()

    def analyze(self, context: MatchContext, *, refresh: bool = False) -> MatchAnalysis:
        """Return a cached analysis or call the API (``refresh`` forces a new call)."""
        if not refresh and (hit := self.cached(context)) is not None:
            return hit
        result = self.client.analyze(context)
        self._log(context, result)
        return self._store(context, result)

    def _store(self, context: MatchContext, result: AnalystResult) -> MatchAnalysis:
        key = input_hash(context, self.client.template)
        row = self.session.scalars(
            select(MatchAnalysis).where(
                MatchAnalysis.match_id == context.match_id,
                MatchAnalysis.prompt_version == self.client.template.tag,
                MatchAnalysis.model == self.client.model,
                MatchAnalysis.input_hash == key,
            )
        ).first()
        if row is None:
            row = MatchAnalysis(
                match_id=context.match_id,
                prompt_version=self.client.template.tag,
                model=self.client.model,
                input_hash=key,
            )
            self.session.add(row)
        row.status = result.status
        row.context_json = context_json(context)
        row.output_json = result.view.model_dump_json() if result.view else result.raw_output
        row.error = result.error
        row.served_model = result.served_model
        row.request_id = result.request_id
        row.input_tokens = result.usage.get("input_tokens")
        row.output_tokens = result.usage.get("output_tokens")
        row.cache_read_tokens = result.usage.get("cache_read_tokens")
        row.created_at = datetime.now(UTC).replace(tzinfo=None)
        self.session.commit()
        return row

    def _log(self, context: MatchContext, result: AnalystResult) -> None:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now(UTC)
        entry = {
            "time": now.isoformat(),
            "match_id": context.match_id,
            "prompt_version": self.client.template.tag,
            "prompt_sha": self.client.template.sha,
            "model": self.client.model,
            "effort": self.client.effort,
            "input_hash": input_hash(context, self.client.template),
            "user_prompt": self.client.template.render_user(context),
            "status": result.status,
            "raw_output": result.raw_output,
            "error": result.error,
            "served_model": result.served_model,
            "request_id": result.request_id,
            "usage": result.usage,
        }
        path = self.log_dir / f"analyst-{now:%Y-%m-%d}.jsonl"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def view_of(row: MatchAnalysis | None) -> AnalystView | None:
    """Parse a stored analysis back into an :class:`AnalystView` (None unless status ok)."""
    if row is None or row.status != AnalysisStatus.OK or not row.output_json:
        return None
    return AnalystView.model_validate_json(row.output_json)
