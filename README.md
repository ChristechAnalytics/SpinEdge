# SpinEdge

Betting analytics for **WTT tour men's singles**. SpinEdge puts a calibrated win
probability next to the bookmakers' odds for every match, flags prices that look too generous
(value), explains each match with an AI analysis that reads the odds, both
players' recent matches and the web, and keeps a public track record of every
flagged bet so bettors can judge whether to trust it.

**Goal:** help bettors make informed decisions, and prove with a live
forward test (not promises) whether SpinEdge's value flags actually beat the
market.

## Status

| Phase | Scope | State |
|---|---|---|
| 1 | Data layer: schema, CSV importer, synthetic data | ✅ done |
| 2 | Elo ratings and leakage-safe features | ✅ done |
| 3 | LightGBM + calibration, walk-forward backtest, betting simulation | ✅ done (reports: [real data](backend/reports/setka_2022/backtest.md), [synthetic](backend/reports/synthetic/backtest.md)) |
| 3.5 | LLM analyst layer (Gemini or Claude): structured, cached, logged analyses + adjustment toggle | ✅ built; first live run pending |
| 4 | FastAPI endpoints and Next.js dashboard (incl. "Analyst view" panel) | ✅ first version (Docker setup still to update) |
| Bettor app | Value flags, odds and line movement, tracked bets (units/ROI), track record with betting results, AI analysis with recent matches and web research ([journey](frontend/README.md#the-bettors-journey)) | ✅ built |
| WTT men's singles | Imported WTT history + live WTT fixtures, odds and results (OddsPapi free plan, draws found automatically), forward-test track record | ✅ built; needs your WTT results file and a free key ([how](backend/README.md#wtt-mens-singles-the-product)) |

## Repository layout

```
SpinEdge/
├── backend/            Python 3.12: data, ratings, features, models, backtests, API
├── frontend/           Next.js dashboard (Phase 4)
└── docker-compose.yml
```

See [backend/README.md](backend/README.md) for the CSV format, architecture and commands.

## Quick start

```bash
# Local (needs uv: https://docs.astral.sh/uv/)
cd backend
uv sync
uv run spinedge demo      # synthetic data -> SQLite, prints a summary
uv run spinedge features  # leakage-free features + quick sanity check
uv run spinedge backtest  # walk-forward backtest + markdown report with charts
uv run pytest

# The UI: two terminals
uv run spinedge serve     # API on http://127.0.0.1:8077 (docs at /docs)
cd ../frontend && npm install && npm run dev   # UI on http://localhost:3000
```

See [frontend/README.md](frontend/README.md) for the pages and the analyst view.

WTT men's singles (your results file, and a free OddsPapi key in `backend/.env`):

```bash
cd backend
uv run spinedge wtt import --matches path/to/wtt_mens_singles.csv
uv run spinedge live sync      # then: live predict, live serve
```

`spinedge serve` runs the app on demo data (labelled "not WTT").

Using your own data:

```bash
cd backend
uv run spinedge import --matches /path/matches.csv --odds /path/odds.csv
```

## Datasets

| dataset | what | odds | licence |
|---|---|---|---|
| WTT men's singles (`spinedge wtt import` + live) | the product: your results file plus live OddsPapi data | live: yes | yours / OddsPapi terms |
| [`backend/datasets/setka_2022`](backend/datasets/setka_2022/README.md) | demo: **real** Setka Cup results, 7,846 matches, June–July 2022 (not WTT) | no | CC0 |
| synthetic (`spinedge synth`) | demo: simulated year with known ground truth | yes | generated |

**Results on real data:** the model beats Elo by 0.0123 log loss per match
(95% CI 0.008–0.017) and in every test week, and it is far better calibrated
(ECE 0.009 vs 0.051). Market comparison and betting need a dataset with odds,
which the free real data doesn't have.

## Data policy

SpinEdge only imports data files that you supply. It contains no scrapers.

## Responsible gambling

SpinEdge outputs probabilities, not certainties. Betting involves financial
risk. Never stake more than you can afford to lose.
