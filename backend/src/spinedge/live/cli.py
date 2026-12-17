"""``spinedge live ...``: live data from OddsPapi's free plan."""

from __future__ import annotations

import os
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

import typer

from spinedge.config import DATA_DIR, Settings, get_settings
from spinedge.live.client import BudgetExceeded, OddsPapiClient, OddsPapiError, UsageLedger
from spinedge.timeutils import utcnow

app = typer.Typer(
    help="Live WTT men's singles fixtures, odds and results (OddsPapi free plan).",
    no_args_is_help=True,
)
wtt_app = typer.Typer(help="WTT men's singles history (results files).", no_args_is_help=True)


@wtt_app.command("convert-results")
def convert_results(
    raw: Annotated[
        Path, typer.Option(help="Folder of <event_id>.json results files from the collector.")
    ] = DATA_DIR / "raw",
    out: Annotated[Path, typer.Option(help="matches.csv to write.")] = DATA_DIR
    / "wtt"
    / "results_matches.csv",
    names: Annotated[
        Path, typer.Option(help="Optional event_id,name CSV to name the events.")
    ] = DATA_DIR / "events_meta.csv",
) -> None:
    """Turn WTT official results files into a men's singles matches.csv."""
    from spinedge.ingest.adapters.wtt_results import convert, load_event_names

    if not raw.is_dir():
        typer.secho(f"No folder {raw}. Run the collector's scan first.", fg="red", err=True)
        raise typer.Exit(code=1)
    report = convert(raw, out, load_event_names(names))
    typer.secho(report.summary(), fg="green")
    for reason, n in report.dropped.most_common():
        typer.echo(f"  dropped {n}: {reason}")
    worst = ", ".join(f"{e} ({n})" for e, n in report.dropped_by_event.most_common(5))
    if worst:
        typer.echo(f"  most dropped in events: {worst}")
    if report.shared_names:
        typer.secho(
            f"  {len(report.shared_names)} names are used by more than one WTT player id "
            "and will be merged into one player:",
            fg="yellow",
        )
        for name, ids in list(report.shared_names.items())[:10]:
            typer.echo(f"    {name}: ids {', '.join(sorted(ids))}")
    typer.echo(f"Wrote {out}\nNext: `spinedge wtt import --matches {out}`")


@wtt_app.command("import")
def import_wtt(
    matches: Annotated[Path, typer.Option(help="WTT men's singles results (matches.csv format).")],
    odds: Annotated[Path | None, typer.Option(help="Optional odds.csv for those matches.")] = None,
) -> None:
    """Load WTT history into the WTT database (re-running updates rows in place)."""
    from spinedge.db.session import get_engine, init_db, make_session_factory
    from spinedge.ingest.importer import CsvFormatError
    from spinedge.live import wtt
    from spinedge.live.history import fill_live_results, import_history
    from spinedge.live.sync import LiveState, load_into_db

    settings = get_settings()
    live = settings.live_dir
    engine = get_engine(settings.live_database_url)
    init_db(engine)
    filled = 0
    try:
        with make_session_factory(engine)() as session:
            prepared, reports = import_history(session, matches, odds, live)
            if (live / "state.json").exists():
                state = LiveState.load(live / "state.json")
                aliases = wtt.load_aliases(live / "player_aliases.csv")
                filled = fill_live_results(session, state, aliases, utcnow())
                if filled:
                    state.save()
                    load_into_db(session, state, live)
    except CsvFormatError as exc:
        typer.secho(str(exc), fg="red", err=True)
        raise typer.Exit(code=1) from exc
    if filled:
        typer.secho(f"{filled} live matches got their result from this file.", fg="green")
    typer.echo(f"{prepared.rows} rows, {prepared.players} players -> {prepared.path}")
    for report in reports:
        typer.secho(report.summary(), fg="yellow" if report.rejects else "green")
        if report.rejects:
            out = settings.live_dir / f"rejects_{Path(report.file).stem}.csv"
            report.write_rejects(out)
            for r in report.rejects[:5]:
                typer.echo(f"  line {r.line} [{r.match_id}]: {r.reason}")
            typer.echo(f"  all rejects written to {out}")
    typer.echo(
        "Next: `spinedge --db "
        f"{settings.live_database_url.removeprefix('sqlite:///')} backtest --out reports/wtt` "
        "to measure the model, then `spinedge live predict`."
    )


def _client(settings: Settings) -> OddsPapiClient:
    secret = settings.oddspapi_api_key
    key = secret.get_secret_value().strip() if secret else ""
    if not key:
        typer.secho("ODDSPAPI_API_KEY is missing. Add it to backend/.env.", fg="red", err=True)
        raise typer.Exit(code=1)
    ledger = UsageLedger.load(settings.live_dir / "usage.json", settings.live_monthly_budget)
    return OddsPapiClient(key, ledger, raw_dir=settings.live_dir / "raw")


def _shape(value: Any, depth: int = 0) -> str:
    """Short description of a JSON value's structure (keys, not data)."""
    if depth > 3:
        return "..."
    if isinstance(value, dict):
        keys = list(value)[:12]
        inner = ", ".join(f"{k}: {_shape(value[k], depth + 1)}" for k in keys[:6])
        more = f", +{len(value) - 6} keys" if len(value) > 6 else ""
        return "{" + inner + more + "}"
    if isinstance(value, list):
        return f"[{len(value)} x {_shape(value[0], depth + 1)}]" if value else "[]"
    return type(value).__name__


@app.command()
def check(
    tournament: Annotated[
        int | None,
        typer.Option(help="Tournament to test (default: the first WTT men's singles draw on now)."),
    ] = None,
) -> None:
    """Confirm the key works and what the free plan returns. Uses about 4 requests."""
    from spinedge.live import parse, wtt

    settings = get_settings()
    now = utcnow()
    with _client(settings) as client:
        typer.echo(f"Budget: {client.ledger.used()} of {client.ledger.budget} used this month")
        try:
            usage = parse.account_usage(client.account())
            if usage is not None:
                client.ledger.observe_server_count(usage[0])
                typer.echo(f"\n/account (free): OddsPapi counts {usage[0]} of {usage[1]} requests")

            tours = client.tournaments()
            typer.secho(
                f"\n/tournaments?sportId=25: {len(tours)} table tennis tournaments", bold=True
            )
            busiest = sorted(
                tours,
                key=lambda t: -(t.get("upcomingFixtures") or 0) - (t.get("futureFixtures") or 0),
            )
            for t in busiest[:15]:
                typer.echo(
                    f"  {t.get('tournamentId'):>6}  {t.get('categoryName', '')} / "
                    f"{t.get('tournamentName', '')}  (next 24h: {t.get('upcomingFixtures', 0)})"
                )
            draws = wtt.mens_singles_ids(tours)
            names = {t.get("tournamentId"): t.get("tournamentName") for t in tours}
            typer.secho(f"\nWTT men's singles draws on now: {len(draws)}", bold=True)
            for d in draws:
                typer.echo(f"  {d:>6}  {names.get(d)}")
            candidates = settings.tournament_ids or draws
            tid = tournament or (candidates[0] if candidates else None)
            if tid is None:
                typer.secho(
                    "\nNo WTT men's singles event is on, so fixtures and odds were not "
                    "checked. Try again during an event, or pass --tournament.",
                    fg="yellow",
                )
                typer.echo(f"Budget: {client.ledger.used()} of {client.ledger.budget} used")
                return

            fixtures = client.fixtures(tid, now - timedelta(days=1), now + timedelta(days=1))
            statuses = Counter(f.get("statusId") for f in fixtures)
            typer.secho(f"\n/fixtures tournament {tid}: {len(fixtures)} fixtures", bold=True)
            typer.echo(
                f"  by statusId (0 upcoming, 1 live, 2 finished, 3 cancelled): {dict(statuses)}"
            )
            if fixtures:
                typer.echo(f"  item shape: {_shape(fixtures[0])}")

            odds = client.odds_by_tournaments([tid], settings.live_bookmaker)
            items = parse.fixtures_in_odds_payload(odds)
            typer.secho(
                f"\n/odds-by-tournaments ({settings.live_bookmaker}): {len(items)} fixtures",
                bold=True,
            )
            markets: Counter[str] = Counter()
            priced = 0
            for item in items:
                for book in (item.get("bookmakerOdds") or {}).values():
                    markets.update((book.get("markets") or {}).keys())
                priced += bool(parse.winner_prices(item))
            typer.echo(
                f"  payload type: {type(odds).__name__}; "
                f"most common market ids: {markets.most_common(5)}"
            )
            typer.echo(f"  with winner prices (market {parse.WINNER_MARKET}): {priced}")

            finished = [f for f in fixtures if f.get("statusId") == parse.STATUS_FINISHED]
            if finished:
                fid = str(finished[0]["fixtureId"])
                scores = client.scores(fid)
                typer.secho(f"\n/scores {fid}:", bold=True)
                typer.echo(f"  shape: {_shape(scores)}")
                try:
                    r = parse.parse_scores(scores)
                    typer.secho(
                        f"  parsed: {r.sets_a}-{r.sets_b} ({r.set_scores or 'no set points'})",
                        fg="green",
                    )
                except parse.ParseError as exc:
                    typer.secho(f"  could not parse: {exc}", fg="yellow")
                hist = client.historical_odds(fid, settings.live_history_bookmakers.split(","))
                start = parse.parse_time(finished[0]["startTime"])
                lines = parse.opening_closing(hist, start) if hist else []
                typer.secho("\n/historical-odds (free):", bold=True)
                for line in lines:
                    typer.echo(
                        f"  {line.bookmaker}: open {line.open_a}/{line.open_b} -> "
                        f"close {line.close_a}/{line.close_b}"
                    )
                if not lines:
                    typer.echo(f"  no winner prices found; shape: {_shape(hist)}")
        except (OddsPapiError, BudgetExceeded) as exc:
            typer.secho(f"\nStopped: {exc}", fg="red")
        typer.echo(f"\nBudget: {client.ledger.used()} of {client.ledger.budget} used this month")
        typer.echo(f"Raw responses saved under {settings.live_dir / 'raw'}")


def picked_matches(database_url: str) -> set[str]:
    """External ids of live matches that fans have picked (fetch these results first)."""
    from sqlalchemy import select

    from spinedge.db.models import Match, MatchInterest
    from spinedge.db.session import get_engine, init_db, make_session_factory

    engine = get_engine(database_url)
    init_db(engine)
    with make_session_factory(engine)() as session:
        rows = session.scalars(
            select(Match.external_id).join(MatchInterest, MatchInterest.match_id == Match.id)
        ).all()
    engine.dispose()
    return set(rows)


@app.command()
def sync(
    results: Annotated[
        int | None, typer.Option(help="Most results to fetch (default from settings).")
    ] = None,
) -> None:
    """Fetch fixtures, odds and results, and load them into the live database."""
    from spinedge.db.session import get_engine, init_db, make_session_factory
    from spinedge.live.predict import load_log
    from spinedge.live.sync import LiveState, fetch, load_into_db

    settings = get_settings()
    live = settings.live_dir
    state = LiveState.load(live / "state.json")
    priority = set(load_log(live / "predictions_log.csv")["external_id"])
    priority |= picked_matches(settings.live_database_url)
    with _client(settings) as client:
        report = fetch(
            client,
            state,
            tournaments=settings.tournament_ids,
            bookmaker=settings.live_bookmaker,
            history_bookmakers=settings.live_history_bookmakers.split(","),
            max_results=settings.live_results_per_sync if results is None else results,
            priority=priority,
            log=typer.echo,
        )
        used, budget = client.ledger.used(), client.ledger.budget
    for note in report.notes:
        typer.secho(f"  note: {note}", fg="yellow")

    engine = get_engine(settings.live_database_url)
    init_db(engine)
    with make_session_factory(engine)() as session:
        for r in load_into_db(session, state, live):
            typer.secho(r.summary(), fg="yellow" if r.rejects else "green")
            for rej in r.rejects[:5]:
                typer.echo(f"  line {rej.line} [{rej.match_id}]: {rej.reason}")
    typer.echo(f"Budget: {used} of {budget} requests used this month")


@app.command("backfill-odds")
def backfill_odds(
    since: Annotated[
        str, typer.Option(help="Earliest match date (YYYY-MM-DD) to find prices for.")
    ] = "2025-01-01",
    max_requests: Annotated[
        int, typer.Option(help="Most billable requests to spend (1 per WTT men's singles draw).")
    ] = 100,
    fresh_listing: Annotated[
        bool, typer.Option(help="Download the tournament list (1 request) instead of reusing one.")
    ] = False,
) -> None:
    """Find bookmaker prices for past WTT matches and add them to the WTT history.

    Re-run to continue: draws and fixtures already done are skipped. Price
    history is free but slow (one fixture every 6 seconds); Ctrl+C is safe.
    """
    from spinedge.db.session import get_engine, init_db, make_session_factory
    from spinedge.live import backfill, wtt

    settings = get_settings()
    live = settings.live_dir
    start = datetime.fromisoformat(since)
    state = backfill.BackfillState.load(live / "backfill_state.json")
    with _client(settings) as client:
        listing = (
            None
            if fresh_listing
            else backfill.latest_saved_listing(live / "raw", DATA_DIR / "live" / "raw")
        )
        if listing is None:
            listing = client.tournaments()
        try:
            report = backfill.fetch(
                client,
                state,
                listing,
                since=start,
                now=utcnow(),
                bookmakers=settings.live_history_bookmakers.split(","),
                max_requests=max_requests,
                log=typer.echo,
            )
        except KeyboardInterrupt:
            state.save()
            typer.secho("Stopped; progress saved. Re-run to continue.", fg="yellow")
            raise typer.Exit(code=130) from None
        used, budget = client.ledger.used(), client.ledger.budget

    engine = get_engine(settings.live_database_url)
    init_db(engine)
    aliases = wtt.load_aliases(live / "player_aliases.csv")
    with make_session_factory(engine)() as session:
        backfill.load_odds(session, state, start, aliases, live / "backfill_odds.csv", report)

    typer.secho(
        f"{report.draws_fetched} draws fetched ({report.draws_left} left), "
        f"{report.histories_fetched} price histories ({report.histories_left} left)",
        fg="green",
    )
    for note in report.notes:
        typer.secho(f"  note: {note}", fg="yellow")
    total = report.linked + len(report.unlinked)
    typer.echo(
        f"Linked {report.linked} of {total} priced fixtures to WTT results; "
        f"{report.odds_rows} odds rows"
    )
    if report.unlinked:
        typer.echo("  not linked (often a name spelling; see player_aliases.csv):")
        for line in report.unlinked[:10]:
            typer.echo(f"    {line}")
    for r in report.imports:
        typer.secho(r.summary(), fg="yellow" if r.rejects else "green")
        for rej in r.rejects[:5]:
            typer.echo(f"  line {rej.line} [{rej.match_id}]: {rej.reason}")
    typer.echo(f"Budget: {used} of {budget} requests used this month")
    typer.echo(
        "Next: `spinedge --db "
        f"{settings.live_database_url.removeprefix('sqlite:///')} backtest --out reports/wtt`"
    )


@app.command()
def predict() -> None:
    """Predict upcoming live matches and update predictions.csv (no API calls)."""
    from spinedge.db.queries import load_matches, load_odds_snapshots
    from spinedge.db.session import get_engine, make_session_factory
    from spinedge.features import build_features
    from spinedge.live.history import drop_live_twins
    from spinedge.live.predict import predict_upcoming

    settings = get_settings()
    with make_session_factory(get_engine(settings.live_database_url))() as session:
        matches = drop_live_twins(load_matches(session))
        snaps = load_odds_snapshots(session)
    if matches.empty:
        typer.secho("The live database is empty. Run `spinedge live sync` first.", fg="red")
        raise typer.Exit(code=1)
    features = build_features(matches, snaps)
    report = predict_upcoming(
        matches,
        features,
        settings.live_dir / "predictions_log.csv",
        settings.live_dir / "predictions.csv",
        settings.live_min_train_matches,
    )
    if report.skipped_reason:
        typer.secho(f"No model predictions yet: {report.skipped_reason}.", fg="yellow")
        typer.echo("The UI still shows upcoming matches with market odds.")
    else:
        typer.secho(
            f"Predicted {report.predicted} upcoming matches (model trained on "
            f"{report.trained_on} results).",
            fg="green",
        )


def unlinked_players(database_url: str) -> list[str]:
    """Players in live matches who have no match in the imported WTT history."""
    from spinedge.db.queries import load_matches
    from spinedge.db.session import get_engine, init_db, make_session_factory

    engine = get_engine(database_url)
    init_db(engine)
    with make_session_factory(engine)() as session:
        matches = load_matches(session)
    engine.dispose()
    if matches.empty:
        return []
    live = matches["external_id"].astype(str).str.startswith("OP-")
    if live.all():
        return []  # no history imported: nothing to link to
    history = set(matches.loc[~live, "player_a_id"]) | set(matches.loc[~live, "player_b_id"])
    names: dict[int, str] = {}
    for side in ("a", "b"):
        for pid, name in zip(
            matches.loc[live, f"player_{side}_id"], matches.loc[live, f"player_{side}"], strict=True
        ):
            if pid not in history:
                names[int(pid)] = str(name)
    return sorted(names.values())


@app.command()
def status() -> None:
    """Budget used this month and what the live data holds (no API calls)."""
    from spinedge.live.sync import LiveState

    settings = get_settings()
    ledger = UsageLedger.load(settings.live_dir / "usage.json", settings.live_monthly_budget)
    typer.echo(f"Budget: {ledger.used()} of {ledger.budget} used this month {ledger.by_endpoint()}")
    state = LiveState.load(settings.live_dir / "state.json")
    f = state.fixtures.values()
    now = utcnow().isoformat()
    typer.echo(
        f"Fixtures: {len(state.fixtures)} known, "
        f"{sum(x['start_time'] > now and x['status_id'] == 0 for x in f)} upcoming, "
        f"{sum(x.get('result') is not None for x in f)} with results, "
        f"{sum(x['status_id'] == 2 and x.get('result') is None for x in f)} finished without result"
    )
    _report_unlinked_players(settings)
    log = settings.live_dir / "predictions_log.csv"
    if log.exists():
        from spinedge.live.predict import load_log

        typer.echo(f"Predictions logged: {len(load_log(log))}")


@app.command()
def serve(
    port: Annotated[int, typer.Option(help="Port.")] = 8077,
) -> None:
    """Run the API on the live data (same as `spinedge serve` with live settings)."""
    import uvicorn

    settings = get_settings()
    os.environ["SPINEDGE_DATABASE_URL"] = settings.live_database_url
    os.environ["SPINEDGE_PREDICTIONS_PATH"] = str(settings.live_dir / "predictions.csv")
    os.environ.setdefault("SPINEDGE_DATASET_LABEL", "WTT men's singles")
    get_settings.cache_clear()
    uvicorn.run("spinedge.api.main:app", host="127.0.0.1", port=port)


def _report_unlinked_players(settings: Settings) -> None:
    missing = unlinked_players(settings.live_database_url)
    if missing:
        typer.secho(
            f"Live players with no match in the WTT history: {len(missing)} "
            f"(new players, or a different spelling): {', '.join(missing[:10])}"
            + (" ..." if len(missing) > 10 else ""),
            fg="yellow",
        )
        typer.echo(
            f"  Different spelling? Add 'name,alias_of' rows to "
            f"{settings.live_dir / 'player_aliases.csv'} and run `spinedge live sync`."
        )
