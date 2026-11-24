# SpinEdge

Table tennis match analytics. SpinEdge estimates win probabilities and
compares them with bookmaker odds.

**v1 goal:** find out whether a model can produce well-calibrated
probabilities and find value against bookmaker closing odds. Platform
features come after that question has an honest answer.

## Status

| Phase | Scope | State |
|---|---|---|
| 1 | Data layer: schema, CSV importer, synthetic data | ✅ done |
| 2 | Elo ratings and leakage-safe features | ✅ done |
| 3 | LightGBM + calibration, walk-forward backtest, betting simulation | ✅ done ([report](backend/reports/latest/backtest.md)) |
| 4 | FastAPI endpoints and Next.js dashboard | next, once real-data results are in |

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

# Docker
docker compose up --build
```

Using your own data:

```bash
cd backend
uv run spinedge import --matches /path/matches.csv --odds /path/odds.csv
```

## Data policy

SpinEdge only imports data files that you supply. It contains no scrapers.

## Responsible gambling

SpinEdge outputs probabilities, not certainties. Betting involves financial
risk. Never stake more than you can afford to lose.
