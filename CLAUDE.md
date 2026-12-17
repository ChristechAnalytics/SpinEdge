# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

SpinEdge is betting analytics for **WTT tour men's singles only** (all tiers, qualifying included). It puts a calibrated win probability next to bookmakers' odds, flags value (model ≥3 points above the margin-free market and positive EV at the best price), adds an LLM analysis (with Gemini Google Search research for upcoming live matches), and keeps a forward-test track record. Monorepo: `backend/` (Python 3.12, uv, FastAPI) and `frontend/` (Next.js 16).

## Commands

Backend (run from `backend/`; on this Windows machine use `.venv/Scripts/python -m ...` if `uv run` is unavailable, and `uv sync` can fail while `spinedge.exe` is locked by a running server; use `uv pip install` then):

```bash
uv run pytest                                   # all tests
uv run pytest tests/test_api.py::test_name      # one test
uv run ruff check . && uv run ruff format .     # lint/format (line length 100)
uv run mypy src                                 # strict

uv run spinedge demo                            # reset DB with synthetic data
uv run spinedge backtest                        # walk-forward -> reports/latest/
uv run spinedge serve                           # API on :8077 (demo data, synthetic predictions)
uv run spinedge --db data/setka_2022.db backtest --out reports/setka_2022 --min-train-days 7 --warmup-days 3 --period W-MON   # real data
uv run spinedge wtt convert-results              # WTT results JSON (data/raw, from scripts/spinedge_collect.py scan) -> data/wtt/results_matches.csv
uv run spinedge wtt import --matches file.csv    # WTT history into data/wtt/wtt.db (player ids -> shared wtt: keys)
uv run spinedge live sync | live predict | live serve | live status   # live WTT data (costs OddsPapi requests, except predict/serve/status)
uv run spinedge live backfill-odds --since 2025-01-01   # past prices for WTT results matches (~1 request per draw, resumable)
uv run spinedge analyst context <match_id> --predictions reports/synthetic/predictions.csv   # see the prompt, free
```

Frontend (from `frontend/`): `npm run dev` (:3000), `npx next typegen && npx tsc --noEmit`, `npx eslint src`. Don't run `npm run build` while `npm run dev` is running (both write `.next/`). Next 16 has breaking changes vs. older versions: read `frontend/node_modules/next/dist/docs/` before writing Next code (see `frontend/AGENTS.md`).

## Architecture

**Pipeline (backend/src/spinedge):** `ingest/` (CSV importer with validation, rejects to `data/rejects/`; `synthetic.py` generator; Setka adapter) → `db/` (SQLAlchemy, SQLite) → `ratings/elo.py` → `features/builder.py` → `models/lgbm.py` → `backtest/`. All entry points are Typer commands in `cli.py`, with `analyst/cli.py`, `live/cli.py` and `wtt` (in `live/cli.py`) as sub-apps.

- **Leakage rules are the core invariant.** `features/builder.py` processes matches in start-time order, grouped by identical start time: features for a group are computed before its results update state. Market features only use odds captured strictly before the start; `market_close_prob_a` is excluded when betting at opening odds (`CLOSING_LINE_FEATURES`). Validation is walk-forward only (`backtest/walkforward.py`), never random splits.
- **Model:** LightGBM boosts from a prior log-odds (opening market, else Elo) and learns corrections; trains on mirrored rows so P(A)+P(B)=1; the newest 20% of training rows fit a Platt/isotonic calibrator (`models/calibration.py`).
- `backend/notebooks/how_the_model_is_trained.ipynb` walks through training on the Setka data and is committed with outputs. Re-run it with `python -m nbconvert --execute --inplace ...` (not `python -m jupyter nbconvert`, which may pick up a global Jupyter); kernel `spinedge` lives in `.venv/share/jupyter`.
- **Predictions are files, not live inference.** `backtest` writes `predictions.csv`; `live predict` trains on every finished match in the WTT database (history + live) (needs `SPINEDGE_LIVE_MIN_TRAIN_MATCHES`, 300) and writes `data/wtt/predictions.csv` plus a frozen `predictions_log.csv` for the forward test. The API serves whichever predictions file `SPINEDGE_PREDICTIONS_PATH` points to, falling back to an Elo "rating estimate" (`prob_source="rating"`, never value-flagged).
- **API (`api/`):** `DataStore` (`api/data.py`) loads everything once at startup; restart the server after a sync/predict. Its `now` is the real clock for live data (external ids prefixed `OP-`) and a fixed time for historical datasets. Match states: upcoming / awaiting_result / finished / cancelled.
- **Datasets are separate SQLite files:** `data/wtt/wtt.db` (the product: imported WTT men's singles history + live OddsPapi data), and demo-only `data/spinedge.db` (synthetic) and `data/setka_2022.db` (Setka, no odds), labelled "not WTT" in the UI. `--db` or `SPINEDGE_DATABASE_URL` selects; `live serve` swaps both DB and predictions path. The old `data/live/` (Czech Liga Pro) is unused.
- **WTT (`live/wtt.py`, `live/history.py`):** each sync finds the men's singles draws via `/tournaments` (names are inconsistent: `, MS`, `, Singles`, or a bare event name; see `is_mens_singles`). Players from history files and OddsPapi share `wtt:<canonical name>` keys (order/accent/hyphen-insensitive), with `data/wtt/player_aliases.csv` for exceptions; never key WTT players by OddsPapi id.
- **Live (`live/`):** OddsPapi free plan, 250 requests/month. Every billable call is counted in `data/wtt/usage.json` and stops at `SPINEDGE_LIVE_MONTHLY_BUDGET`; raw responses are saved in `data/wtt/raw/` so they can be re-parsed for free. Sync writes CSVs and loads them through the normal importer. Started matches without a result stay "scheduled" (shown as result pending) to keep ids stable. Results files (`WTTR-` ids) are the record of results: `drop_live_twins` (`live/history.py`) removes the `OP-` copy of the same match before training (backtest, features, live predict), and `wtt import` copies results onto pending `OP-` fixtures in `state.json`. `live backfill-odds` (`live/backfill.py`) links past OddsPapi fixtures to `WTTR-` matches the same way (same players, ±36 h).
- **Analyst (`analyst/`):** provider abstraction (`providers.py`, Gemini default, Anthropic optional), versioned prompts in `backend/prompts/analyst/vN/` with `meta.json` flags (`uses_odds`, `uses_history`, `uses_web`); v4 (WTT men's singles) is the default. Analyses are cached by input hash and logged to `data/llm_logs/*.jsonl` (check there first when analyses fail). Web research (`research.py`) runs only for upcoming live matches with Gemini, gets one attempt, and pauses for an hour after a quota (429) error; its failure never blocks the analysis. The LLM's probability adjustment is shown but only applied when `SPINEDGE_LLM_ADJUSTMENT=on`.
- **Config:** `config.py` pydantic-settings, `SPINEDGE_` prefix, reads `backend/.env` (API keys: `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `ODDSPAPI_API_KEY`). Tests read `.env` too, so set settings explicitly in fixtures.

**Frontend (`frontend/src`):** App Router pages under `app/` (home, matches, match detail, players, `/me` tracked bets, `/accuracy` track record, `/about`), all data via `lib/api.ts` (TanStack Query) from `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8077`). Tracked bets/follows live in localStorage (`lib/fan-store.ts`, key `spinedge.fan.v1`, namespaced by the API's `dataset_id`); settled in units by `lib/scoring.ts`. `cacheComponents` is on, so `useSearchParams` must sit inside Suspense.

## Project rules

- Data policy: no scrapers. Data comes from user-supplied files or licensed APIs; web research uses the LLM provider's own search grounding.
- Keep the responsible-gambling notice (frontend footer, READMEs).
- Commits: straight to `main`, short plain-English messages, no AI co-author or attribution lines.
