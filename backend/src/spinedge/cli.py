"""Command-line interface: ``spinedge --help``."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer
from sqlalchemy import func, select

from spinedge.config import BACKEND_DIR, DATA_DIR, get_settings
from spinedge.db.models import Match, OddsSnapshot, Player
from spinedge.db.session import get_engine, init_db, make_session_factory
from spinedge.ingest.importer import CsvFormatError, ImportReport, import_matches, import_odds
from spinedge.ingest.synthetic import SynthConfig, generate

app = typer.Typer(help="SpinEdge data and modelling tools.", no_args_is_help=True)

SAMPLE_DIR = DATA_DIR / "sample"
REJECTS_DIR = DATA_DIR / "rejects"


@app.callback()
def main(
    db: Annotated[
        Path | None,
        typer.Option(help="SQLite file to use instead of the configured database."),
    ] = None,
) -> None:
    """SpinEdge data and modelling tools."""
    if db is not None:
        os.environ["SPINEDGE_DATABASE_URL"] = f"sqlite:///{db.resolve().as_posix()}"
        get_settings.cache_clear()


@app.command("convert-setka")
def convert_setka(
    source: Annotated[Path, typer.Argument(help="Setka.csv from the Kaggle dataset.")],
    out: Annotated[Path, typer.Option(help="Converted matches.csv.")] = BACKEND_DIR
    / "datasets"
    / "setka_2022"
    / "matches.csv",
) -> None:
    """Convert the Kaggle one-month Setka Cup dataset (CC0) to matches.csv."""
    from spinedge.ingest.adapters.kaggle_setka import convert

    report = convert(source, out)
    typer.secho(report.summary(), fg="green")
    for line, reason in report.dropped:
        typer.echo(f"  dropped source line {line}: {reason}")
    typer.echo(f"Wrote {out}")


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
    from spinedge.live.history import drop_live_twins

    engine = get_engine()
    with make_session_factory(engine)() as session:
        matches = drop_live_twins(load_matches(session))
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
def backtest(
    out: Annotated[Path, typer.Option(help="Report folder.")] = BACKEND_DIR / "reports" / "latest",
    threshold: Annotated[float, typer.Option(help="Minimum edge to bet, e.g. 0.03.")] = 0.03,
    price_source: Annotated[str, typer.Option(help="best | average price across books.")] = "best",
    kelly_fraction: Annotated[float, typer.Option(help="Fraction of full Kelly.")] = 0.25,
    max_stake: Annotated[float, typer.Option(help="Hard cap per bet, share of bankroll.")] = 0.02,
    calibration: Annotated[str, typer.Option(help="platt | isotonic | none.")] = "platt",
    min_train_days: Annotated[int, typer.Option(help="History before the first fold.")] = 90,
    warmup_days: Annotated[int, typer.Option(help="Initial days never used for training.")] = 30,
    min_train_matches: Annotated[
        int, typer.Option(help="Skip test periods with fewer training matches than this.")
    ] = 500,
    period: Annotated[
        str, typer.Option(help="Test-period length: MS = monthly, W-MON = weekly.")
    ] = "MS",
    data_note: Annotated[str, typer.Option(help="Note shown at the top of the report.")] = "",
) -> None:
    """Walk-forward backtest: model vs baselines, betting simulation, markdown report."""
    from spinedge.backtest.betting import BettingConfig
    from spinedge.backtest.report import default_models, row, run_backtest, write_report
    from spinedge.backtest.walkforward import WalkForwardConfig
    from spinedge.db.queries import load_matches, load_odds_snapshots
    from spinedge.features import build_features
    from spinedge.live.history import drop_live_twins

    if price_source not in ("best", "average"):
        raise typer.BadParameter("price-source must be 'best' or 'average'")
    if calibration not in ("platt", "isotonic", "none"):
        raise typer.BadParameter("calibration must be 'platt', 'isotonic' or 'none'")

    with make_session_factory(get_engine())() as session:
        matches = drop_live_twins(load_matches(session))
        snaps = load_odds_snapshots(session)
    if matches.empty:
        typer.secho("No matches in the database. Run `spinedge import` first.", fg="red")
        raise typer.Exit(code=1)

    typer.echo(f"Building features for {len(matches):,} matches...")
    table = build_features(matches, snaps)
    has_odds = bool(table["market_close_prob_a"].notna().any())
    if not has_odds:
        typer.secho("No odds in this data: market baselines and betting are skipped.", fg="yellow")
    typer.echo("Running walk-forward validation (one model per test period)...")
    result = run_backtest(
        table,
        snaps,
        WalkForwardConfig(
            min_train_days=min_train_days,
            warmup_days=warmup_days,
            min_train_matches=min_train_matches,
            period=period,
            models=default_models(calibration, has_odds=has_odds),  # type: ignore[arg-type]
        ),
        BettingConfig(
            edge_threshold=threshold,
            price_source=price_source,  # type: ignore[arg-type]
            kelly_fraction=kelly_fraction,
            max_stake_fraction=max_stake,
        ),
    )
    synthetic = matches["external_id"].astype(str).str.startswith("SYN-").all()
    note = (
        "**Synthetic data.** The simulator's opening line is deliberately noisy and its "
        "closing line is close to the truth. So betting at opening odds *should* find value "
        "(a positive control) and betting at closing odds should not (a negative control). "
        "These results show the pipeline works. They are not evidence of an edge in real "
        "markets."
        if synthetic
        else data_note
    )
    path = write_report(result, out, data_note=note, n_matches=len(matches))
    typer.secho(f"Report written to {path}", fg="green")
    m, v = result.metrics, result.vs_reference
    for name in m.index:
        typer.echo(
            f"  {name:<16} log loss {m.loc[name, 'log_loss']:.4f}  "
            f"vs {result.reference} {v.loc[name, 'mean']:+.4f}"
        )
    if result.has_odds:
        s = row(result.scenarios, "opening/flat")
        typer.echo(
            f"  bets (opening, flat): {int(s['bets'])}  ROI {s['roi']:+.1%}  CLV {s['clv']:+.1%}"
        )


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Interface to bind.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port.")] = 8077,
    predictions: Annotated[
        Path | None, typer.Option(help="predictions.csv to serve (default: synthetic report).")
    ] = None,
    label: Annotated[str | None, typer.Option(help="Dataset name shown in the UI.")] = None,
    reload: Annotated[bool, typer.Option(help="Restart on code changes (development).")] = False,
) -> None:
    """Run the API for the frontend (docs at http://127.0.0.1:8077/docs)."""
    import uvicorn

    if predictions is not None:
        os.environ["SPINEDGE_PREDICTIONS_PATH"] = str(predictions.resolve())
    if label is not None:
        os.environ["SPINEDGE_DATASET_LABEL"] = label
    get_settings.cache_clear()
    uvicorn.run("spinedge.api.main:app", host=host, port=port, reload=reload)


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


from spinedge.analyst.cli import app as analyst_app  # noqa: E402

app.add_typer(analyst_app, name="analyst")

from spinedge.live.cli import app as live_app  # noqa: E402
from spinedge.live.cli import wtt_app  # noqa: E402

app.add_typer(live_app, name="live")
app.add_typer(wtt_app, name="wtt")


if __name__ == "__main__":
    app()
