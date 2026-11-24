"""Command-line interface: ``spinedge --help``."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import func, select

from spinedge.config import DATA_DIR
from spinedge.db.models import Match, OddsSnapshot, Player
from spinedge.db.session import get_engine, init_db, make_session_factory
from spinedge.ingest.importer import CsvFormatError, ImportReport, import_matches, import_odds
from spinedge.ingest.synthetic import SynthConfig, generate

app = typer.Typer(help="SpinEdge data and modelling tools.", no_args_is_help=True)

SAMPLE_DIR = DATA_DIR / "sample"
REJECTS_DIR = DATA_DIR / "rejects"


@app.command("init-db")
def init_db_cmd(
    reset: Annotated[bool, typer.Option(help="Drop all tables first (deletes data).")] = False,
) -> None:
    """Create the database tables."""
    engine = get_engine()
    init_db(engine, reset=reset)
    typer.echo(f"Database ready at {engine.url.render_as_string(hide_password=True)}")


@app.command()
def synth(
    out: Annotated[Path, typer.Option(help="Output folder.")] = SAMPLE_DIR,
    players: Annotated[int, typer.Option(help="Number of players.")] = 80,
    days: Annotated[int, typer.Option(help="Number of days to simulate.")] = 365,
    seed: Annotated[int, typer.Option(help="Random seed.")] = 42,
) -> None:
    """Generate a synthetic dataset (matches.csv, odds.csv and ground truth)."""
    result = generate(out, SynthConfig(n_players=players, days=days, seed=seed))
    statuses = ", ".join(f"{k}={v}" for k, v in sorted(result.status_counts.items()))
    typer.echo(f"Wrote {result.n_matches} matches ({statuses}) and {result.n_odds} odds rows")
    typer.echo(f"  {result.matches_csv}\n  {result.odds_csv}")


@app.command("import")
def import_cmd(
    matches: Annotated[Path | None, typer.Option(help="matches.csv to import.")] = None,
    odds: Annotated[Path | None, typer.Option(help="odds.csv to import (after matches).")] = None,
    rejects_dir: Annotated[Path, typer.Option(help="Where to write rejected rows.")] = REJECTS_DIR,
) -> None:
    """Validate and load CSV files. Re-running the same file updates rows in place."""
    if matches is None and odds is None:
        raise typer.BadParameter("pass --matches and/or --odds")
    engine = get_engine()
    init_db(engine)
    factory = make_session_factory(engine)

    reports: list[ImportReport] = []
    try:
        with factory() as session:
            if matches is not None:
                reports.append(import_matches(session, matches))
            if odds is not None:
                reports.append(import_odds(session, odds))
    except CsvFormatError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc

    for report in reports:
        colour = typer.colors.YELLOW if report.rejects else typer.colors.GREEN
        typer.secho(report.summary(), fg=colour)
        if report.rejects:
            path = rejects_dir / f"rejects_{Path(report.file).stem}.csv"
            report.write_rejects(path)
            for r in report.rejects[:5]:
                typer.echo(f"  line {r.line} [{r.match_id}]: {r.reason}")
            if len(report.rejects) > 5:
                typer.echo(f"  ... {len(report.rejects) - 5} more")
            typer.echo(f"  all rejects written to {path}")


@app.command()
def stats() -> None:
    """Print row counts for the main tables."""
    engine = get_engine()
    init_db(engine)
    with make_session_factory(engine)() as session:
        n_players = session.scalar(select(func.count()).select_from(Player))
        n_odds = session.scalar(select(func.count()).select_from(OddsSnapshot))
        by_status = session.execute(select(Match.status, func.count()).group_by(Match.status)).all()
        span = session.execute(select(func.min(Match.start_time), func.max(Match.start_time))).one()
    typer.echo(f"players: {n_players}")
    typer.echo(
        "matches: " + ", ".join(f"{s}={n}" for s, n in by_status) if by_status else "matches: 0"
    )
    typer.echo(f"odds snapshots: {n_odds}")
    if span[0] is not None:
        typer.echo(f"date range: {span[0]:%Y-%m-%d} -> {span[1]:%Y-%m-%d}")


@app.command()
def features(
    out: Annotated[Path, typer.Option(help="Where to write the feature table.")] = DATA_DIR
    / "features.csv",
    warmup: Annotated[
        int, typer.Option(help="Days skipped in the quick check while ratings settle.")
    ] = 60,
) -> None:
    """Build leakage-free features for every match and run a quick sanity check."""
    import math

    import pandas as pd

    from spinedge.db.queries import load_matches, load_odds_snapshots
    from spinedge.features import build_features

    engine = get_engine()
    with make_session_factory(engine)() as session:
        matches = load_matches(session)
        snaps = load_odds_snapshots(session)
    if matches.empty:
        typer.secho("No matches in the database. Run `spinedge import` first.", fg="red")
        raise typer.Exit(code=1)

    table = build_features(matches, snaps)
    out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(out)
    typer.echo(f"Wrote {len(table)} rows x {table.shape[1]} columns to {out}")

    start = table["start_time"].min() + pd.Timedelta(days=warmup)
    done = table[table["a_won"].notna() & (table["start_time"] >= start)]
    typer.echo(f"\nQuick check on {len(done)} completed matches after a {warmup}-day warm-up")
    typer.echo("(Phase 3 does the proper walk-forward evaluation.)")
    typer.echo(f"{'probability':<22}{'log loss':>10}{'brier':>10}{'accuracy':>10}")
    for col in ("elo_prob_a", "market_open_prob_a", "market_close_prob_a"):
        sub = done[done[col].notna()]
        if sub.empty:
            continue
        p = sub[col].clip(1e-6, 1 - 1e-6)
        y = sub["a_won"]
        logloss = float(-(y * p.map(math.log) + (1 - y) * (1 - p).map(math.log)).mean())
        brier = float(((p - y) ** 2).mean())
        acc = float(((p > 0.5) == (y == 1)).mean())
        typer.echo(f"{col:<22}{logloss:>10.4f}{brier:>10.4f}{acc:>10.3f}")


@app.command()
def demo(
    days: Annotated[int, typer.Option(help="Days to simulate.")] = 365,
    seed: Annotated[int, typer.Option(help="Random seed.")] = 42,
) -> None:
    """Reset the database, generate synthetic data, import it and print stats."""
    init_db_cmd(reset=True)
    synth(out=SAMPLE_DIR, players=80, days=days, seed=seed)
    import_cmd(
        matches=SAMPLE_DIR / "matches.csv",
        odds=SAMPLE_DIR / "odds.csv",
        rejects_dir=REJECTS_DIR,
    )
    stats()


if __name__ == "__main__":
    app()
