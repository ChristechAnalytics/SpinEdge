"""Load versioned prompt templates from ``backend/prompts/analyst/<version>/``."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from spinedge.analyst.schemas import MatchContext
from spinedge.config import BACKEND_DIR

PROMPTS_DIR = BACKEND_DIR / "prompts" / "analyst"


@dataclass(frozen=True)
class PromptTemplate:
    """A versioned pair of system and user templates."""

    version: str
    system: str
    user: str
    uses_odds: bool = True
    """Whether the input includes bookmaker odds (set in the version's ``meta.json``)."""
    uses_history: bool = False
    """Whether the input lists each player's recent matches and earlier meetings."""
    uses_web: bool = False
    """Whether web research (Google Search) is gathered before upcoming matches."""
    research: str | None = None
    """Instructions for the web research step (``research.md``), when ``uses_web``."""

    @property
    def tag(self) -> str:
        """Identifier stored with every analysis, e.g. ``analyst/v1``."""
        return f"analyst/{self.version}"

    @property
    def sha(self) -> str:
        """Short content hash, to detect a template edited in place."""
        digest = hashlib.sha256((self.system + "\0" + self.user).encode("utf-8"))
        return digest.hexdigest()[:12]

    def render_user(self, context: MatchContext) -> str:
        """The per-match user message."""
        return self.user.replace("{context_json}", context_json(context))


def context_json(context: MatchContext) -> str:
    """Deterministic JSON for a context (stable bytes -> stable cache keys)."""
    return context.model_dump_json(indent=2)


def input_hash(context: MatchContext, template: PromptTemplate) -> str:
    """Cache key component: changes when the inputs or the template change."""
    payload = context_json(context) + "\0" + template.sha
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_template(version: str, root: Path = PROMPTS_DIR) -> PromptTemplate:
    """Read ``system.md`` and ``user.md`` of a prompt version."""
    folder = root / version
    if not folder.is_dir():
        available = sorted(p.name for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
        raise FileNotFoundError(f"No prompt version {version!r} in {root} (have: {available})")
    system = (folder / "system.md").read_text(encoding="utf-8").strip()
    user = (folder / "user.md").read_text(encoding="utf-8").strip()
    if "{context_json}" not in user:
        raise ValueError(f"{folder / 'user.md'} must contain the {{context_json}} placeholder")
    research_path = folder / "research.md"
    research = research_path.read_text(encoding="utf-8").strip() if research_path.exists() else None
    meta_path = folder / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    return PromptTemplate(
        version=version,
        system=system,
        user=user,
        uses_odds=bool(meta.get("uses_odds", True)),
        uses_history=bool(meta.get("uses_history", False)),
        uses_web=bool(meta.get("uses_web", False)),
        research=research,
    )
