# SpinEdge backend

Python package that holds the data layer, ratings, features, models, backtests
and (from Phase 4) the FastAPI app.

## Setup

Requires [uv](https://docs.astral.sh/uv/). uv downloads Python 3.12 automatically.

```bash
cd backend
uv sync                # creates .venv with Python 3.12 and all dependencies
cp .env.example .env   # optional: defaults work out of the box
```

> Python 3.14 is not used on purpose: LightGBM (Phase 3) may not ship wheels for it yet.

## Commands

```bash
uv run spinedge --help
uv run spinedge demo                       # reset DB, generate synthetic data, import, print stats
uv run spinedge init-db [--reset]          # create tables
uv run spinedge synth --days 365 --seed 42 # write data/sample/*.csv
uv run spinedge import --matches path/to/matches.csv --odds path/to/odds.csv
uv run spinedge stats
```

Imports can be re-run safely: existing rows are updated, not duplicated.
Rejected rows are written to `data/rejects/` with the line number and reason.

## Input CSV format

### `matches.csv`

| column | required | notes |
|---|---|---|
| `match_id` | yes | unique id from your source |
| `start_time` | yes | ISO 8601, e.g. `2025-03-01T10:00:00Z`; naive values are treated as UTC |
| `competition` | yes | league or tournament name |
| `competition_type` | no | `league` (default) or `tournament` |
| `player_a`, `player_b` | yes | names |
| `player_a_id`, `player_b_id` | no | source ids; used as identity when present (else the normalised name) |
| `best_of` | no | 1, 3, 5 (default) or 7 |
| `status` | no | `completed` (default), `scheduled`, `walkover`, `retired`, `cancelled` |
| `winner` | depends | `A` or `B`; required for completed / walkover / retired |
| `set_scores` | no | points per set from A's view: `11-9,8-11,11-7,11-5` |
| `sets_a`, `sets_b` | no | set counts, for sources without point scores |

Validation rules: A and B must differ; every set must be a legal score (11+
with a 2-point lead, deuce handled); no sets after the match is decided; the
winner must match the set score; scheduled matches cannot have results.
Retired matches may end with a partial set.

### `odds.csv`

| column | required | notes |
|---|---|---|
| `match_id` | yes | must already be imported |
| `bookmaker` | yes | |
| `odds_a`, `odds_b` | yes | decimal odds (> 1.0) |
| `captured_at` | yes | when the price was observed |
| `kind` | no | `opening`, `closing` or `intermediate` (default) |

Odds captured **at or after the match start are rejected**. They would leak
in-play information into a pre-match model. Rows whose implied probabilities
sum outside 0.97–1.50 are also rejected, since that usually means swapped
columns or the wrong odds format. If you only have raw timestamped snapshots,
leave `kind` blank: opening and closing odds are taken as the earliest and
latest snapshots per bookmaker.

## Architecture

```
src/spinedge/
├── config.py          settings (SPINEDGE_* env vars)
├── timeutils.py       everything is stored as naive UTC
├── scoring_model.py   exact set/match win probability from point probability
├── cli.py             Typer CLI
├── db/                SQLAlchemy models, engine/session, DataFrame loaders
├── ingest/            score rules, row validation, CSV importer, synthetic generator
└── odds/              odds <-> probability, margin removal (proportional, power, Shin)
```

Database tables: `players`, `competitions`, `matches`, `match_sets`
(per-set points), `odds_snapshots` (timestamped prices per bookmaker).

### Synthetic data

`spinedge synth` simulates 80 players over a year (~13k matches) with a known
ground truth:

- latent skills that drift day to day;
- round-robin groups with several matches per player per day and a small fatigue penalty;
- point-by-point simulation for realistic set scores;
- bookmaker odds = true probability + noise + margin, with closing odds sharper than opening.

`truth_matches.csv` / `truth_players.csv` hold the real probabilities for
checking calibration later. Synthetic results prove that the pipeline works.
They are **not** evidence of an edge in real markets.

## Development

```bash
uv run pytest          # tests
uv run ruff check .    # lint
uv run ruff format .   # format
uv run mypy src        # strict type checking
```
