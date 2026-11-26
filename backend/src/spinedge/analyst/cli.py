"""``spinedge analyst ...`` commands."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Annotated, cast

import pandas as pd
import typer

from spinedge.analyst.adjust import evaluate_adjustment, final_probability
from spinedge.analyst.context import build_context, match_history
from spinedge.analyst.prompts import load_template
from spinedge.analyst.schemas import MatchContext
from spinedge.config import get_settings
from spinedge.db.session import get_engine, init_db, make_session_factory

app = typer.Typer(help="LLM market analyst (Claude API).", no_args_is_help=True)

# Rough planning numbers for the cost estimate (Claude Opus 5.5 list prices, USD per token).
PRICE_IN, PRICE_OUT = 4.0 / 1e6, 20.0 / 1e6  # Claude Opus 5.5 list prices, USD per token
EST_OUTPUT_TOKENS = 2_000  # JSON reply plus thinking
MAX_ERROR_STREAK = 3
"""Stop an evaluation after this many API errors in a row (e.g. no credit, bad key)."""


class _Data:
    """Matches, odds, features and (optionally) walk-forward predictions, loaded once."""

    def __init__(self, predictions: Path | None) -> None:
        from spinedge.db.queries import load_matches, load_odds_snapshots
        from spinedge.features import build_features

        with make_session_factory(get_engine())() as session:
            self.matches = load_matches(session).set_index("match_id", drop=False)
            self.snaps = load_odds_snapshots(session)
        if self.matches.empty:
            typer.secho("No matches in the database. Run `spinedge import` first.", fg="red")
            raise typer.Exit(code=1)
        self.features = build_features(self.matches.reset_index(drop=True), self.snaps)
        self.predictions = pd.read_csv(predictions, index_col="match_id") if predictions else None

    def model_probability(self, match_id: int) -> float:
        """Walk-forward prediction if available, else a model trained on earlier matches only."""
        if self.predictions is not None and match_id in self.predictions.index:
            return float(cast(float, self.predictions.loc[match_id, "p_lgbm"]))
        from spinedge.features.builder import feature_columns
        from spinedge.models.lgbm import LGBMModel

        start = self.features.loc[match_id, "start_time"]
        train = self.features[
            self.features["a_won"].notna() & (self.features["start_time"] < start)
        ]
        if len(train) < 200:
            return float(cast(float, self.features.loc[match_id, "elo_prob_a"]))
        model = LGBMModel(feature_columns(self.features)).fit(train)
        return float(model.predict_proba(self.features.loc[[match_id]])[0])

    def context(self, match_id: int, minutes_before: int, notes: str | None) -> MatchContext:
        if match_id not in self.matches.index:
            raise typer.BadParameter(f"match {match_id} is not in the database")
        match = cast(pd.Series, self.matches.loc[match_id])
        as_of = pd.Timestamp(match["start_time"]) - timedelta(minutes=minutes_before)
        template = load_template(get_settings().llm_prompt_version)
        return build_context(
            match=match,
            features=cast(pd.Series, self.features.loc[match_id]),
            snapshots=self.snaps[self.snaps["match_id"] == match_id],
            model_probability_a=self.model_probability(match_id),
            as_of=as_of.to_pydatetime(),
            notes=notes,
            include_market=template.uses_odds,
            history=match_history(self.matches, self.features, match)
            if template.uses_history
            else None,
        )


def _service(session: object):  # type: ignore[no-untyped-def]
    from spinedge.analyst.client import AnalystClient
    from spinedge.analyst.providers import make_provider
    from spinedge.analyst.service import AnalystService

    s = get_settings()
    template = load_template(s.llm_prompt_version)
    provider = make_provider(
        s.llm_provider, model=s.llm_model, effort=s.llm_effort, api_key=s.llm_api_key
    )
    return AnalystService(session, AnalystClient(provider, template), s.llm_log_dir)  # type: ignore[arg-type]


def _cost_line(provider: str, model: str, calls: int, input_tokens: float) -> str:
    """Spend estimate for the planned calls."""
    per_call = (
        f"~{input_tokens / max(calls, 1):,.0f} input and "
        f"~{EST_OUTPUT_TOKENS:,} output tokens per call"
    )
    if provider == "gemini":
        return (
            f"Estimated cost: $0 on the Gemini free tier ({per_call}). Free-tier limits apply, and "
            "Google may use free-tier content to improve its products."
        )
    cost = input_tokens * PRICE_IN + calls * EST_OUTPUT_TOKENS * PRICE_OUT
    return f"Estimated cost: about ${cost:.2f} with {model} ({per_call})."


MatchArg = Annotated[int, typer.Argument(help="Database match id (see predictions.csv).")]
MinutesOpt = Annotated[int, typer.Option(help="Decision time: minutes before the start.")]
PredOpt = Annotated[
    Path | None, typer.Option(help="predictions.csv from a backtest report (uses p_lgbm).")
]
NotesOpt = Annotated[Path | None, typer.Option(help="Text file with optional context notes.")]


@app.command()
def context(
    match_id: MatchArg,
    as_of_minutes: MinutesOpt = 60,
    predictions: PredOpt = None,
    notes_file: NotesOpt = None,
) -> None:
    """Show the exact input and prompt that would be sent. No API call, no cost."""
    data = _Data(predictions)
    notes = notes_file.read_text(encoding="utf-8") if notes_file else None
    ctx = data.context(match_id, as_of_minutes, notes)
    template = load_template(get_settings().llm_prompt_version)
    typer.echo(f"# prompt {template.tag} (sha {template.sha})\n")
    typer.echo(template.render_user(ctx))


@app.command()
def run(
    match_id: MatchArg,
    as_of_minutes: MinutesOpt = 60,
    predictions: PredOpt = None,
    notes_file: NotesOpt = None,
    refresh: Annotated[bool, typer.Option(help="Ignore the cache and call the API again.")] = False,
) -> None:
    """Analyse one match (cached; calls the Claude API only when inputs are new)."""
    from spinedge.analyst.service import view_of

    data = _Data(predictions)
    notes = notes_file.read_text(encoding="utf-8") if notes_file else None
    ctx = data.context(match_id, as_of_minutes, notes)
    engine = get_engine()
    init_db(engine)
    with make_session_factory(engine)() as session:
        row = _service(session).analyze(ctx, refresh=refresh)
        view = view_of(row)
    if view is None:
        typer.secho(f"Analysis {row.status}: {row.error}", fg="red")
        raise typer.Exit(code=1)
    enabled = get_settings().llm_adjustment == "on"
    shown = final_probability(ctx.model_probability_a, view, enabled=enabled)
    typer.echo("AI-generated analyst view (explains the model; it is not the model):\n")
    typer.echo(view.model_dump_json(indent=2))
    typer.echo(
        f"\nModel P({ctx.player_a.name}) = {ctx.model_probability_a:.1%}; displayed = {shown:.1%} "
        f"(adjustment toggle {'on' if enabled else 'off'})"
    )


@app.command()
def evaluate(
    predictions: Annotated[Path, typer.Option(help="predictions.csv from a backtest report.")],
    sample: Annotated[int, typer.Option(help="Completed matches to analyse.")] = 100,
    as_of_minutes: MinutesOpt = 60,
    seed: Annotated[int, typer.Option(help="Sampling seed.")] = 0,
    out: Annotated[Path | None, typer.Option(help="Folder for the evaluation report.")] = None,
    yes: Annotated[bool, typer.Option(help="Confirm the API spend shown in the estimate.")] = False,
) -> None:
    """Backtest the toggle: model-only vs model + analyst adjustment, on the same matches."""
    from spinedge.analyst.service import view_of

    data = _Data(predictions)
    assert data.predictions is not None
    done = data.predictions[data.predictions["a_won"].notna()]
    ids = done.sample(n=min(sample, len(done)), random_state=seed).index.tolist()
    contexts = [data.context(int(i), as_of_minutes, None) for i in ids]

    engine = get_engine()
    init_db(engine)
    with make_session_factory(engine)() as session:
        service = _service(session)
        todo = [c for c in contexts if service.cached(c) is None]
        template = service.client.template
        est_in = sum(len(template.system) + len(template.render_user(c)) for c in todo) / 4
        s = get_settings()
        typer.echo(
            f"{len(contexts)} matches sampled, {len(contexts) - len(todo)} already cached, "
            f"{len(todo)} need an API call ({s.llm_provider}: {service.client.model})."
        )
        typer.echo(_cost_line(s.llm_provider, service.client.model, len(todo), est_in))
        if todo and not yes:
            typer.secho("Nothing was sent. Re-run with --yes to make these calls.", fg="yellow")
            raise typer.Exit(code=0)

        rows = []
        streak = 0
        for i, ctx in enumerate(contexts, start=1):
            analysis = service.analyze(ctx)
            streak = streak + 1 if analysis.status == "error" else 0
            view = view_of(analysis)
            adj = view.suggested_adjustment.points if view and view.suggested_adjustment else 0.0
            rows.append(
                {
                    "match_id": ctx.match_id,
                    "status": analysis.status,
                    "p_model": ctx.model_probability_a,
                    "adjustment_pp": adj,
                    "confidence": view.confidence if view else None,
                    "a_won": float(cast(float, done.loc[ctx.match_id, "a_won"])),
                    "error": analysis.error,
                }
            )
            if streak >= MAX_ERROR_STREAK:
                typer.secho(
                    f"Stopping after {streak} API errors in a row (the rest were not sent).",
                    fg="red",
                )
                break
            typer.echo(f"  {i}/{len(contexts)}  match {ctx.match_id}: {analysis.status}")

    frame = pd.DataFrame(rows)
    counts = ", ".join(f"{k}={v}" for k, v in frame["status"].value_counts().items())
    typer.echo(f"Results: {counts}")
    for err in frame["error"].dropna().unique()[:3]:
        typer.secho(f"  {err}", fg="yellow")
    ok = frame[frame["status"] == "ok"]
    if ok.empty:
        typer.secho("No successful analyses to evaluate.", fg="red")
        raise typer.Exit(code=1)
    result = evaluate_adjustment(ok)
    out_dir = out or predictions.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out_dir / "llm_adjustment_sample.csv", index=False)
    payload = {
        **asdict(result),
        "improves": result.improves,
        "verdict": result.verdict(),
        "prompt_version": load_template(get_settings().llm_prompt_version).tag,
        "provider": get_settings().llm_provider,
        "model": service.client.model,
        "as_of_minutes": as_of_minutes,
        "status_counts": frame["status"].value_counts().to_dict(),
    }
    (out_dir / "llm_adjustment.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    typer.echo(
        f"\nModel only   : log loss {result.log_loss_model:.4f}, ECE {result.ece_model:.4f}\n"
        f"With analyst : log loss {result.log_loss_adjusted:.4f}, ECE {result.ece_adjusted:.4f}\n"
        f"Paired difference {result.diff_mean:+.4f} "
        f"(95% CI {result.diff_ci_low:+.4f} to {result.diff_ci_high:+.4f}); "
        f"{result.n_adjusted} of {result.n} matches adjusted.\n{result.verdict()}"
    )
