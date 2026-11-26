"""HTTP endpoints. All data comes from the :class:`~spinedge.api.data.DataStore`."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from typing import Annotated, Any, Literal, cast

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import select

from spinedge.analyst.adjust import adjusted_probability, final_probability
from spinedge.analyst.context import build_context, match_history
from spinedge.analyst.prompts import PromptTemplate, input_hash, load_template
from spinedge.analyst.providers import DEFAULT_MODELS
from spinedge.analyst.research import as_context as research_context
from spinedge.analyst.research import (
    failure_message,
    latest_research,
    research_paused,
    run_research,
)
from spinedge.analyst.schemas import MatchContext
from spinedge.analyst.service import view_of
from spinedge.api import schemas as s
from spinedge.api.data import DataStore, clean
from spinedge.backtest.betting import BettingConfig, price_table, simulate, summarize_bets
from spinedge.backtest.metrics import calibration_table, summarize
from spinedge.config import Settings
from spinedge.db.models import MatchAnalysis, MatchResearch, MatchStatus

router = APIRouter()

MODEL_LABELS = {
    "lgbm": "SpinEdge model",
    "elo": "Elo only",
    "market_open": "Opening market",
    "market_close": "Closing market",
}


def _store(request: Request) -> DataStore:
    return cast(DataStore, request.app.state.store)


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _require(store: DataStore, match_id: int) -> None:
    if not store.has(match_id):
        raise HTTPException(status_code=404, detail=f"Match {match_id} not found")


def _winner_side(row: pd.Series) -> Literal["A", "B"] | None:
    if pd.isna(row["winner_id"]):
        return None
    return "A" if int(row["winner_id"]) == int(row["player_a_id"]) else "B"


def _summary(store: DataStore, row: pd.Series) -> s.MatchSummary:
    mid = int(row["match_id"])
    model, market = store.model_prob(mid), store.market_prob(mid)
    prob, source = store.prediction(mid)
    return s.MatchSummary(
        id=mid,
        start_time=row["start_time"],
        competition=str(row["competition"]),
        status=str(row["status"]),
        player_a=s.PlayerRef(id=int(row["player_a_id"]), name=str(row["player_a"])),
        player_b=s.PlayerRef(id=int(row["player_b_id"]), name=str(row["player_b"])),
        winner=_winner_side(row),
        sets_a=clean(row["sets_a"]) if not pd.isna(row["sets_a"]) else None,
        sets_b=clean(row["sets_b"]) if not pd.isna(row["sets_b"]) else None,
        model_prob_a=model,
        market_prob_a=market,
        edge_a=None if model is None or market is None else model - market,
        prob_a=prob,
        prob_source=cast(Literal["model", "rating"] | None, source),
        state=cast(
            Literal["upcoming", "awaiting_result", "finished", "cancelled"], store.state(row)
        ),
        **_prices(store, mid),
    )


def _prices(store: DataStore, mid: int) -> dict[str, Any]:
    """Best odds and the value flag for a match summary."""
    out: dict[str, Any] = {}
    if mid in store.best_odds.index:
        b = cast(dict[str, Any], store.best_odds.loc[mid].to_dict())
        out.update(
            odds_a=float(b["odds_a"]), odds_b=float(b["odds_b"]), bookmakers=int(b["bookmakers"])
        )
    if mid in store.value.index:
        v = cast(dict[str, Any], store.value.loc[mid].to_dict())
        out.update(
            value_side=str(v["side"]),
            value_edge=float(v["edge"]),
            value_price=float(v["price"]),
            value_ev=float(v["ev"]),
        )
    return out


def _int_list(text: str | None) -> list[int] | None:
    if not text:
        return None
    try:
        return [int(x) for x in text.split(",") if x.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="expected comma-separated integers") from exc


# --- matches -----------------------------------------------------------------------


@router.get("/health")
def health(request: Request) -> dict[str, Any]:
    store = _store(request)
    settings = _settings(request)
    dataset_id = hashlib.sha256(
        f"{settings.resolved_database_url}|{settings.dataset_label}".encode()
    ).hexdigest()[:12]
    has_model = "p_lgbm" in store.predictions and bool(store.predictions["p_lgbm"].notna().any())
    return {
        "status": "ok",
        "matches": len(store.matches),
        "dataset": settings.dataset_label,
        "dataset_id": dataset_id,
        "live": store.live,
        "now": store.now.isoformat(),
        "has_model": has_model,
    }


@router.get("/matches", response_model=s.MatchList)
def list_matches(
    request: Request,
    status: Literal["upcoming", "pending", "completed", "all"] = "all",
    competition: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search: Annotated[str | None, Query(description="Player name contains")] = None,
    with_prediction: bool = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    ids: Annotated[str | None, Query(description="Comma-separated match ids")] = None,
    player_ids: Annotated[
        str | None, Query(description="Comma-separated player ids (either side)")
    ] = None,
    value_only: Annotated[
        bool, Query(description="Only matches with a value flag, best expected return first")
    ] = False,
) -> s.MatchList:
    """Matches, newest first (upcoming: soonest first).

    ``upcoming`` = not started yet; ``pending`` = started, result not known yet.
    """
    store = _store(request)
    m = store.matches
    scheduled = m["status"] == MatchStatus.SCHEDULED
    if status == "upcoming":
        m = m[scheduled & (m["start_time"] > store.now)]
    elif status == "pending":
        m = m[scheduled & (m["start_time"] <= store.now)]
    elif status == "completed":
        m = m[m["status"] == MatchStatus.COMPLETED]
    id_list = _int_list(ids)
    if id_list is not None:
        m = m[m.index.isin(id_list)]
    player_list = _int_list(player_ids)
    if player_list is not None:
        m = m[m["player_a_id"].isin(player_list) | m["player_b_id"].isin(player_list)]
    if competition:
        m = m[m["competition"] == competition]
    if date_from:
        m = m[m["start_time"] >= pd.Timestamp(date_from)]
    if date_to:
        m = m[m["start_time"] < pd.Timestamp(date_to) + pd.Timedelta(days=1)]
    if search:
        needle = search.casefold()
        m = m[
            m["player_a"].str.casefold().str.contains(needle, regex=False)
            | m["player_b"].str.casefold().str.contains(needle, regex=False)
        ]
    if with_prediction:
        m = m[m.index.isin(store.predictions.index)]
    if value_only:
        m = m[m.index.isin(store.value.index)]
        m = m.assign(_ev=store.value["ev"].reindex(m.index)).sort_values("_ev", ascending=False)
    else:
        m = m.sort_values("start_time", ascending=status == "upcoming")
    page = m.iloc[offset : offset + limit]
    return s.MatchList(
        items=[_summary(store, row) for _, row in page.iterrows()],
        total=len(m),
        competitions=sorted(store.matches["competition"].unique().tolist()),
        dataset=_settings(request).dataset_label,
        now=store.now.to_pydatetime(),
    )


@router.post("/matches/{match_id}/interest", status_code=204)
def register_interest(request: Request, match_id: int) -> None:
    """A fan picked this match (anonymous). Live syncs fetch these results first."""
    from spinedge.db.models import MatchInterest

    store = _store(request)
    _require(store, match_id)
    with request.app.state.session_factory() as session:
        row = session.get(MatchInterest, match_id)
        if row is None:
            session.add(MatchInterest(match_id=match_id, picks=1))
        else:
            row.picks += 1
        session.commit()


@router.get("/matches/upcoming", response_model=s.MatchList)
def upcoming_matches(
    request: Request,
    competition: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> s.MatchList:
    """Scheduled matches, soonest first."""
    return list_matches(request, status="upcoming", competition=competition, limit=limit)


FACTORS: list[tuple[str, str, str, str, int]] = [
    # (key, label, feature base, format, +1 = higher is better / -1 = lower is better / 0 = neutral)
    ("elo", "Elo rating", "elo", "rating", 1),
    ("form5", "Form, last 5", "form5", "pct", 1),
    ("form20", "Form, last 20", "form20", "pct", 1),
    ("set_win_pct", "Sets won, last 20", "set_win_pct", "pct", 1),
    ("today", "Matches already played today", "today_matches", "count", -1),
    ("last24h", "Matches in last 24 h", "last24h_matches", "count", -1),
    ("rest", "Days since last match", "rest_days", "days", 1),
    ("experience", "Rated matches", "matches", "count", 0),
]


def _factors(f: pd.Series) -> list[s.FactorRow]:
    rows = []
    for key, label, base, fmt, sign in FACTORS:
        a, b = clean(f.get(f"{base}_a")), clean(f.get(f"{base}_b"))
        favours: Literal["A", "B", "even"] | None = None
        if a is not None and b is not None and sign:
            diff = (a - b) * sign
            favours = "even" if abs(diff) < 1e-9 else ("A" if diff > 0 else "B")
        rows.append(
            s.FactorRow(key=key, label=label, value_a=a, value_b=b, format=fmt, favours=favours)
        )
    total, wins_a = int(f["h2h_matches"]), int(f["h2h_wins_a"])
    rows.append(
        s.FactorRow(
            key="h2h",
            label="Head-to-head wins",
            value_a=wins_a,
            value_b=total - wins_a,
            format="count",
            favours=None
            if total == 0
            else ("even" if 2 * wins_a == total else ("A" if 2 * wins_a > total else "B")),
        )
    )
    return rows


def _prediction(store: DataStore, settings: Settings, match_id: int) -> s.Prediction:
    f = store.feature_row(match_id)
    model, market = store.model_prob(match_id), store.market_prob(match_id)
    return s.Prediction(
        match_id=match_id,
        model_prob_a=model,
        elo_prob_a=float(f["elo_prob_a"]),
        market_open_prob_a=clean(f["market_open_prob_a"]),
        market_latest_prob_a=market,
        edge_a=None if model is None or market is None else model - market,
        displayed_prob_a=model,
        llm_adjustment_enabled=settings.llm_adjustment == "on",
    )


@router.get("/matches/{match_id}", response_model=s.MatchDetail)
def match_detail(request: Request, match_id: int) -> s.MatchDetail:
    store, settings = _store(request), _settings(request)
    _require(store, match_id)
    row = store.match(match_id)
    with request.app.state.session_factory() as session:
        from spinedge.db.models import MatchSet

        sets = session.scalars(
            select(MatchSet).where(MatchSet.match_id == match_id).order_by(MatchSet.set_number)
        ).all()
        set_rows = [
            s.SetScore(number=x.set_number, points_a=x.points_a, points_b=x.points_b) for x in sets
        ]

    snaps = store.snapshots_for(match_id).sort_values("captured_at")
    odds = [
        s.OddsPoint(
            bookmaker=str(r["bookmaker"]),
            kind=str(r["kind"]),
            captured_at=r["captured_at"],
            odds_a=float(r["odds_a"]),
            odds_b=float(r["odds_b"]),
            fair_prob_a=(1 / r["odds_a"]) / (1 / r["odds_a"] + 1 / r["odds_b"]),
        )
        for _, r in snaps.iterrows()
        if r["captured_at"] < row["start_time"]
    ]

    a, b = int(row["player_a_id"]), int(row["player_b_id"])
    m = store.matches
    meetings = m[
        (
            ((m["player_a_id"] == a) & (m["player_b_id"] == b))
            | ((m["player_a_id"] == b) & (m["player_b_id"] == a))
        )
        & (m["start_time"] < row["start_time"])
        & (m["status"] == MatchStatus.COMPLETED)
    ].sort_values("start_time", ascending=False)
    h2h = []
    for _, r in meetings.head(10).iterrows():
        winner = r["player_a"] if _winner_side(r) == "A" else r["player_b"]
        flip = int(r["player_a_id"]) != a
        sa, sb = (r["sets_b"], r["sets_a"]) if flip else (r["sets_a"], r["sets_b"])
        score = None if pd.isna(sa) else f"{int(sa)}-{int(sb)}"
        h2h.append(
            s.HeadToHeadMatch(
                id=int(r["match_id"]),
                start_time=r["start_time"],
                winner_name=str(winner),
                score=score,
            )
        )

    return s.MatchDetail(
        match=_summary(store, row),
        best_of=int(row["best_of"]),
        sets=set_rows,
        prediction=_prediction(store, settings, match_id),
        factors=_factors(store.feature_row(match_id)),
        odds=odds,
        head_to_head=h2h,
        dataset=settings.dataset_label,
    )


@router.get("/predict/{match_id}", response_model=s.Prediction)
def predict(request: Request, match_id: int) -> s.Prediction:
    store = _store(request)
    _require(store, match_id)
    return _prediction(store, _settings(request), match_id)


# --- players -----------------------------------------------------------------------


PLAYER_SORTS: dict[str, tuple[list[str], list[bool]]] = {
    "rating": (["elo"], [False]),
    "matches": (["played", "elo"], [False, False]),
    "win_rate": (["win_rate", "played"], [False, False]),
    "name": (["name"], [True]),
}


def _player_row(r: pd.Series) -> s.PlayerRow:
    return s.PlayerRow(
        id=int(r["id"]),
        name=str(r["name"]),
        elo=float(r["elo"]),
        rank=None if pd.isna(r["rank"]) else int(r["rank"]),
        played=int(r["played"]),
        wins=int(r["wins"]),
        losses=int(r["losses"]),
        win_rate=clean(r["win_rate"]),
        form=list(r["form"]),
        competition=str(r["competition"]),
        last_played=None if pd.isna(r["last_played"]) else r["last_played"],
        next_match_id=None if pd.isna(r["next_match_id"]) else int(r["next_match_id"]),
        next_match_time=None if pd.isna(r["next_match_time"]) else r["next_match_time"],
    )


@router.get("/players", response_model=s.PlayerList)
def list_players(
    request: Request,
    search: str | None = None,
    sort: Literal["rating", "matches", "win_rate", "name"] = "rating",
    ranked_only: bool = False,
    ids: Annotated[str | None, Query(description="Comma-separated player ids")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> s.PlayerList:
    """Players with rating, record, form and their next match."""
    table = _store(request).players
    if table.empty:
        return s.PlayerList(items=[], total=0, ranked=0)
    ranked = int(table["rank"].notna().sum())
    t = table
    id_list = _int_list(ids)
    if id_list is not None:
        t = t[t.index.isin(id_list)]
    if ranked_only:
        t = t[t["rank"].notna()]
    if search:
        t = t[t["name"].str.casefold().str.contains(search.casefold(), regex=False)]
    cols, asc = PLAYER_SORTS[sort]
    t = t.sort_values(cols, ascending=asc, na_position="last")
    page = t.iloc[offset : offset + limit]
    return s.PlayerList(
        items=[_player_row(r) for _, r in page.iterrows()], total=len(t), ranked=ranked
    )


@router.get("/players/{player_id}", response_model=s.PlayerProfile)
def player_profile(request: Request, player_id: int) -> s.PlayerProfile:
    store = _store(request)
    pm = store.player_matches(player_id).sort_values("start_time")
    if pm.empty:
        raise HTTPException(status_code=404, detail=f"Player {player_id} not found")
    first = pm.iloc[0]
    name = first["player_a"] if int(first["player_a_id"]) == player_id else first["player_b"]

    feats = store.features.loc[pm.index]
    is_a = pm["player_a_id"] == player_id
    elo_series = feats["elo_a"].where(is_a, feats["elo_b"])
    history = [
        s.RatingPoint(time=t, elo=float(e))
        for t, e in zip(pm["start_time"], elo_series, strict=True)
    ]

    done = pm[pm["status"] == MatchStatus.COMPLETED]
    won = done["winner_id"] == player_id
    sets_for = done["sets_a"].where(done["player_a_id"] == player_id, done["sets_b"]).fillna(0)
    sets_against = done["sets_b"].where(done["player_a_id"] == player_id, done["sets_a"]).fillna(0)
    total_sets = float(sets_for.sum() + sets_against.sum())

    is_upcoming = (pm["status"] == MatchStatus.SCHEDULED) & (pm["start_time"] > store.now)
    upcoming = [_summary(store, r) for _, r in pm[is_upcoming].head(10).iterrows()]
    recent = []
    for _, r in pm[~is_upcoming].sort_values("start_time", ascending=False).head(20).iterrows():
        me_a = int(r["player_a_id"]) == player_id
        opp = s.PlayerRef(
            id=int(r["player_b_id"] if me_a else r["player_a_id"]),
            name=str(r["player_b"] if me_a else r["player_a"]),
        )
        result = None if pd.isna(r["winner_id"]) else int(r["winner_id"]) == player_id
        sa, sb = (r["sets_a"], r["sets_b"]) if me_a else (r["sets_b"], r["sets_a"])
        score = None if pd.isna(sa) else f"{int(sa)}-{int(sb)}"
        recent.append(
            s.PlayerMatch(
                id=int(r["match_id"]),
                start_time=r["start_time"],
                opponent=opp,
                won=result,
                score=score,
                status=str(r["status"]),
            )
        )

    current = feats.iloc[-1]
    last_is_a = bool(is_a.iloc[-1])
    info = store.players.loc[player_id] if player_id in store.players.index else None
    rank = None if info is None or pd.isna(info["rank"]) else int(info["rank"])
    return s.PlayerProfile(
        player=s.PlayerRef(id=player_id, name=str(name)),
        rank=rank,
        ranked_players=int(store.players["rank"].notna().sum()) if not store.players.empty else 0,
        competition="" if info is None else str(info["competition"]),
        upcoming=upcoming,
        elo=float(current["elo_a"] if last_is_a else current["elo_b"]),
        matches_played=len(done),
        wins=int(won.sum()),
        losses=int(len(done) - won.sum()),
        win_rate=float(won.mean()) if len(done) else None,
        set_win_pct=float(sets_for.sum() / total_sets) if total_sets else None,
        form_last10=[bool(x) for x in won.tail(10)],
        rating_history=history,
        recent_matches=recent,
    )


# --- track record --------------------------------------------------------------------


HISTORY_MAX = 1000


@router.get("/track-record", response_model=s.TrackRecord)
def track_record(
    request: Request, history_limit: Annotated[int, Query(ge=1, le=HISTORY_MAX)] = 200
) -> s.TrackRecord:
    """Out-of-sample predictions vs outcomes, calibration and simulated ROI.

    The data is fixed while the server runs, so this is computed once and cached.
    """
    cached: s.TrackRecord | None = getattr(request.app.state, "track_record", None)
    if cached is None:
        cached = _compute_track_record(_store(request), _settings(request))
        request.app.state.track_record = cached
    return cached.model_copy(update={"history": cached.history[:history_limit]})


def _compute_track_record(store: DataStore, settings: Settings) -> s.TrackRecord:
    history_limit = HISTORY_MAX
    preds = store.predictions
    done = preds[preds["a_won"].notna()] if "a_won" in preds else preds.iloc[0:0]
    has_market = "p_market_close" in done and done["p_market_close"].notna().any()
    if has_market:
        done = done[done["p_market_close"].notna()]
    y = done["a_won"]

    metrics, calibration = [], []
    for name in ("lgbm", "elo", "market_open", "market_close"):
        col = f"p_{name}"
        if col not in done or done[col].isna().any() or done.empty:
            continue
        m = summarize(done[col], y)
        metrics.append(
            s.ModelMetrics(
                name=name,
                label=MODEL_LABELS[name],
                log_loss=m["log_loss"],
                brier=m["brier"],
                accuracy=m["accuracy"],
                ece=m["ece"],
            )
        )
        if name in ("lgbm", "elo") or (name == "market_close" and has_market):
            for b in calibration_table(done[col], y).to_dict("records"):
                calibration.append(
                    s.CalibrationBin(
                        model=name,
                        mean_pred=b["mean_pred"],
                        observed=b["observed"],
                        count=int(b["count"]),
                    )
                )

    roi_points: list[s.RoiPoint] = []
    betting = None
    if has_market and not store.snapshots.empty:
        cfg = BettingConfig()
        prices = price_table(store.snapshots, store.features["start_time"])
        bets = simulate(preds, prices, "p_lgbm", cfg)
        summary = summarize_bets(bets, cfg)
        betting = s.BettingSummary(
            bets=int(summary["bets"]),
            roi=clean(summary["roi"]),
            roi_ci_low=clean(summary["roi_ci_low"]),
            roi_ci_high=clean(summary["roi_ci_high"]),
            clv=clean(summary["clv"]),
            max_drawdown=float(summary["max_drawdown"]),
            edge_threshold=cfg.edge_threshold,
        )
        if not bets.empty:
            daily = bets.assign(day=bets["start_time"].dt.floor("D")).groupby("day")
            cum = daily["profit"].sum().cumsum()
            counts = daily.size().cumsum()
            roi_points = [
                s.RoiPoint(time=t, cumulative_profit=float(v), bets=int(n))
                for t, v, n in zip(cum.index, cum.to_numpy(), counts.to_numpy(), strict=True)
            ]

    bands = _confidence_bands(done) if "p_lgbm" in done and not done.empty else []

    recent = done.sort_values("start_time", ascending=False).head(history_limit)
    history = []
    for raw_id, r in recent.iterrows():
        mid = int(cast(int, raw_id))
        if not store.has(mid):
            continue
        row = store.match(mid)
        history.append(
            s.HistoryRow(
                id=mid,
                start_time=row["start_time"],
                player_a=str(row["player_a"]),
                player_b=str(row["player_b"]),
                model_prob_a=float(r["p_lgbm"]),
                market_prob_a=clean(r.get("p_market_close")),
                a_won=bool(r["a_won"] == 1),
            )
        )
    return s.TrackRecord(
        dataset=settings.dataset_label,
        matches=len(done),
        metrics=metrics,
        calibration=calibration,
        roi=roi_points,
        betting=betting,
        history=history,
        confidence_bands=bands,
    )


BANDS = ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01))


def _confidence_bands(done: pd.DataFrame) -> list[s.ConfidenceBand]:
    """How often SpinEdge's favourite won, by how strongly it was favoured."""
    p = done["p_lgbm"].astype(float)
    fav_p = p.where(p >= 0.5, 1 - p)
    fav_won = (done["a_won"] == 1).where(p >= 0.5, done["a_won"] == 0)
    out = []
    for lo, hi in BANDS:
        mask = (fav_p >= lo) & (fav_p < hi)
        n = int(mask.sum())
        if n == 0:
            continue
        out.append(
            s.ConfidenceBand(
                low=lo,
                high=min(hi, 1.0),
                matches=n,
                predicted=float(fav_p[mask].mean()),
                favourite_won=float(fav_won[mask].mean()),
            )
        )
    return out


# --- analyst -----------------------------------------------------------------------


def _research_available(
    store: DataStore, settings: Settings, template: PromptTemplate, match_id: int
) -> str | None:
    """None when web research can run for this match, else the reason it can't."""
    if not template.uses_web:
        return "This analysis prompt doesn't use web research."
    if not settings.analyst_web_research:
        return "Web research is switched off (SPINEDGE_ANALYST_WEB_RESEARCH)."
    if not store.live:
        return "Web research is only used with live data (this dataset is historical or simulated)."
    if store.state(store.match(match_id)) != "upcoming":
        return "Web research is only done before a match starts, so it can't contain the result."
    if settings.llm_provider != "gemini":
        return "Web research currently needs the Gemini provider."
    return None


def _context(
    store: DataStore,
    settings: Settings,
    match_id: int,
    template: PromptTemplate,
    research: MatchResearch | None = None,
) -> MatchContext:
    row = store.match(match_id)
    model = store.model_prob(match_id)
    f = store.feature_row(match_id)
    as_of = pd.Timestamp(row["start_time"]) - timedelta(minutes=settings.analyst_as_of_minutes)
    history = match_history(store.matches, store.features, row) if template.uses_history else None
    return build_context(
        match=row,
        features=f,
        snapshots=store.snapshots_for(match_id),
        model_probability_a=model if model is not None else float(f["elo_prob_a"]),
        as_of=as_of.to_pydatetime(),
        include_market=template.uses_odds,
        history=history,
        web_research=research_context(research) if template.uses_web else None,
    )


def _research_info(row: MatchResearch | None) -> s.ResearchInfo | None:
    if row is None:
        return None
    return s.ResearchInfo(
        status=row.status,
        searched_at=row.created_at,
        findings=row.findings,
        sources=[s.WebSourceOut(**x) for x in json.loads(row.sources_json or "[]")],
        queries=json.loads(row.queries_json or "[]"),
        error=row.error,
    )


def _analyst_response(
    settings: Settings,
    ctx: MatchContext,
    row: MatchAnalysis | None,
    model_name: str,
    tag: str,
    research: MatchResearch | None,
    research_unavailable: str | None,
) -> s.AnalystResponse:
    view = view_of(row)
    enabled = settings.llm_adjustment == "on"
    p = ctx.model_probability_a
    return s.AnalystResponse(
        match_id=ctx.match_id,
        status=row.status if row else "none",
        provider=settings.llm_provider,
        model=row.model if row else model_name,
        prompt_version=row.prompt_version if row else tag,
        created_at=row.created_at if row else None,
        view=view,
        error=row.error if row else None,
        model_prob_a=p,
        adjusted_prob_a=adjusted_probability(p, view) if view else None,
        displayed_prob_a=final_probability(p, view, enabled=enabled),
        llm_adjustment_enabled=enabled,
        as_of_minutes=settings.analyst_as_of_minutes,
        research=_research_info(research),
        web_research_unavailable=research_unavailable,
    )


@router.get("/analyst/{match_id}", response_model=s.AnalystResponse)
def get_analysis(request: Request, match_id: int) -> s.AnalystResponse:
    """The cached analysis for the match's current inputs. Never calls an LLM."""
    store, settings = _store(request), _settings(request)
    _require(store, match_id)
    template = load_template(settings.llm_prompt_version)
    model_name = settings.llm_model or DEFAULT_MODELS[settings.llm_provider]
    with request.app.state.session_factory() as session:
        research = latest_research(session, match_id) if template.uses_web else None
        ctx = _context(store, settings, match_id, template, research)
        row = session.scalars(
            select(MatchAnalysis).where(
                MatchAnalysis.match_id == match_id,
                MatchAnalysis.prompt_version == template.tag,
                MatchAnalysis.model == model_name,
                MatchAnalysis.input_hash == input_hash(ctx, template),
            )
        ).first()
        unavailable = _research_available(store, settings, template, match_id)
        if unavailable is None and research is None and research_paused(session):
            unavailable = failure_message("429 quota")
        return _analyst_response(
            settings, ctx, row, model_name, template.tag, research, unavailable
        )


@router.post("/analyst/{match_id}", response_model=s.AnalystResponse)
def generate_analysis(request: Request, match_id: int, refresh: bool = False) -> s.AnalystResponse:
    """Generate (or return the cached) analysis. Calls the configured LLM when needed.

    For upcoming live matches with a web-research prompt, a Google Search research
    step runs first (once per match, or again with ``refresh``).
    """
    from spinedge.analyst.client import AnalystClient
    from spinedge.analyst.providers import make_provider
    from spinedge.analyst.service import AnalystService

    store, settings = _store(request), _settings(request)
    _require(store, match_id)
    template = load_template(settings.llm_prompt_version)
    provider = make_provider(
        settings.llm_provider,
        model=settings.llm_model,
        effort=settings.llm_effort,
        api_key=settings.llm_api_key,
    )
    unavailable = _research_available(store, settings, template, match_id)
    with request.app.state.session_factory() as session:
        research = latest_research(session, match_id) if template.uses_web else None
        if unavailable is None and (refresh or research is None):
            if research_paused(session):
                unavailable = failure_message("429 quota")
            else:
                fresh = run_research(
                    session,
                    provider,
                    template,
                    store.match(match_id),
                    now=store.now.to_pydatetime(),
                    log_dir=settings.llm_log_dir,
                )
                if fresh.status == "ok":
                    research = fresh
                elif research is None:
                    unavailable = failure_message(fresh.error)
        ctx = _context(store, settings, match_id, template, research)
        service = AnalystService(session, AnalystClient(provider, template), settings.llm_log_dir)
        row = service.analyze(ctx, refresh=refresh)
        return _analyst_response(
            settings, ctx, row, provider.model, template.tag, research, unavailable
        )
