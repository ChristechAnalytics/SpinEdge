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
uv run spinedge features                   # build data/features.csv + quick sanity check
uv run spinedge backtest                   # walk-forward backtest -> reports/latest/backtest.md
uv run spinedge convert-setka datasets/setka_2022/raw/Setka.csv   # real Kaggle data -> matches.csv
uv run spinedge --db data/other.db stats   # --db picks a separate SQLite file for any command
uv run spinedge backtest --threshold 0.05 --price-source average --calibration isotonic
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
├── odds/              odds <-> probability, margin removal, opening/closing lines
├── ratings/           rating-system interface + Elo (Glicko-2 later)
├── features/          leakage-free feature builder, market probabilities, A/B mirroring
├── models/            LightGBM match model, Platt / isotonic calibration
└── backtest/          walk-forward validation, metrics, betting simulation, report
```

## Ratings and features

**Elo** (`ratings/elo.py`) starts every player at 1500 and uses K = 32,
or K = 48 for a player's first 15 matches so newcomers settle quickly. An
optional margin-of-victory weight makes a 3-0 count for more than a 3-2. It
is off by default. Only completed matches update ratings. Walkovers never do,
and retirements only do when `rate_retirements=True`.

**Features** (`features/builder.py`), one row per match:

| group | columns |
|---|---|
| rating | `elo_a`, `elo_b`, `elo_diff`, `elo_prob_a`, `matches_a/b` |
| form | `form5_*`, `form10_*`, `form20_*`: win rate over the last N rated matches (`_a`, `_b`, `_diff`) |
| head-to-head | `h2h_matches`, `h2h_wins_a`, `h2h_win_rate_a` |
| fatigue | `today_matches_a/b` (same UTC day), `last24h_matches_a/b` |
| rest | `rest_days_a/b/diff` (days since the previous match started) |
| sets | `set_win_pct_a/b/diff`: share of sets won over the last 20 matches |
| market | `market_open_prob_a`, `market_close_prob_a`: margin-free, averaged over bookmakers |
| target | `a_won`: 1/0 for completed matches, empty otherwise |

Values that can't be known yet, such as form before a player's first match,
are left empty (NaN) rather than guessed.

### How leakage is prevented

The builder makes a single pass in start-time order. For every group of
matches with the same start time, it **first** computes all their features from
the current state, and **only then** applies their results. A match therefore
can't see its own result, any later match, or a simultaneous one. Market
features drop any odds captured at or after the start, even though the importer
already rejects them.

`tests/test_leakage.py` checks this directly:

1. Deleting every match after a cutoff leaves earlier features identical.
2. Flipping every future result and odds line leaves earlier features identical.
3. Flipping one match's result leaves its own features (and all earlier ones) identical.
4. Adding in-play odds changes nothing.

**Decision time:** `market_close_prob_a` is only known just before the start.
A model that bets at opening odds must not use it as an input.
`feature_columns(df)` leaves it out by default.

### Sanity check on synthetic data

`spinedge features`, scored on completed matches after a 60-day warm-up:

| probability | log loss | Brier | accuracy |
|---|---|---|---|
| true probability (simulator) | 0.4926 | | |
| closing market | 0.4956 | 0.1646 | 0.755 |
| opening market | 0.5047 | 0.1682 | 0.746 |
| Elo alone | 0.5159 | 0.1724 | 0.740 |

The ordering is as expected. Elo alone is the weakest signal because it
ignores fatigue and reacts slowly to changes in skill. Combining the signals
is Phase 3's job. In the simulator the closing line is very close to the truth
(`closing_noise=0.15`), which makes the closing line hard to beat by design.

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

## Model and backtest

**Walkthrough:** [notebooks/how_the_model_is_trained.ipynb](notebooks/how_the_model_is_trained.ipynb)
runs every training step on the real Setka data with the package's own code (Elo,
features, the leakage check, training, calibration, walk-forward) and reproduces the
real-data report. Open it in VS Code with the `.venv` interpreter, or run it with
`uv run python -m nbconvert --to notebook --execute --inplace notebooks/how_the_model_is_trained.ipynb`.

### Models compared

| name | what it is |
|---|---|
| `elo` | Elo probability alone (baseline) |
| `market_open`, `market_close` | bookmaker probability with the margin removed (baselines) |
| `lgbm` | LightGBM + Platt calibration, **the main model** |
| `lgbm_isotonic` | same model with isotonic calibration |
| `lgbm_no_market` | same model without any odds input: is there signal independent of the market? |

How the LightGBM model works:

- **Starts from a prior and learns corrections.** Each prediction begins at the
  log-odds of the opening market (or Elo when there are no odds), and the trees
  only learn adjustments. Building probabilities from scratch scored worse than
  the opening market it was given as an input.
- **Symmetric.** It trains on both orientations of every match (A/B swapped)
  and averages them, so P(A wins) + P(B wins) = 1 exactly.
- **Calibrated on recent data.** The most recent 20% of each training window is
  held out to fit the calibrator. Platt is the default because isotonic
  overfit the small calibration sets in early folds (log loss 0.5079 vs 0.5008).
- **Never sees the closing line.** Closing odds are only known at kick-off.

### Walk-forward validation

After 90 days of history, every calendar month is predicted by models trained
only on earlier completed matches (the first 30 days are skipped while ratings
settle). A test asserts that the training data always ends before the test
month starts. Random splits are never used.

### Metrics

Log loss, Brier score, accuracy and expected calibration error (ECE), plus a
**paired** log-loss comparison against the closing line with a 95% interval.
Scoring both on the same matches gives a much tighter comparison than two
separate averages.

### Betting simulation

- **Value bet:** model probability minus the price's raw implied probability
  (1/odds, margin included) ≥ threshold (default 3%). Only the better side is bet.
- **Price:** opening odds by default. The report also shows the same signals
  bet at closing odds, the hardest benchmark. Best price across bookmakers by
  default (`--price-source average` is more conservative).
- **Staking:** flat 1 unit, or fractional Kelly (0.25×) with a **hard cap of 2%
  of the bankroll** per bet.
- **Reported:** bets, ROI with a 95% interval, max drawdown, CLV (expected
  return at the margin-free closing line), share of bets that beat the
  closing price, and threshold sensitivity.

### Results on real data (Setka Cup, June–July 2022)

Full report: [reports/setka_2022/backtest.md](reports/setka_2022/backtest.md).
Dataset: [datasets/setka_2022](datasets/setka_2022/README.md) (CC0, 7,846 matches,
565 players, **no odds**). Weekly folds, 6,131 test matches.

| model | log loss | Brier | accuracy | ECE | vs Elo (95% CI) |
|---|---|---|---|---|---|
| LightGBM (Platt) | **0.6713** | 0.2395 | 58.8% | **0.009** | −0.0123 (−0.0166 to −0.0080) |
| LightGBM (isotonic) | 0.6836 | 0.2412 | 58.5% | 0.018 | +0.0000 |
| Elo only | 0.6836 | 0.2451 | 56.5% | 0.051 | – |
| coin flip | 0.6931 | 0.2500 | 50% | – | – |

- Real Setka matches are close to coin flips. The model's gain over Elo is
  modest, but it shows up in **every one of the 4 test weeks**.
- **Elo alone is overconfident** on real data (ECE 0.051), and calibration fixes it.
- The biggest drivers are Elo difference, **head-to-head record** and set-win
  percentage. That fits a league where the same players meet repeatedly.
- With no odds there is **no market comparison and no betting result**. Whether
  this beats bookmakers is still unanswered and needs a dataset with odds.

### Results on synthetic data

Full report: [reports/synthetic/backtest.md](reports/synthetic/backtest.md). 9 monthly
folds, 9,640 completed test matches.

| model | log loss | vs closing line (95% CI) |
|---|---|---|
| LightGBM (Platt) | 0.5008 | +0.0076 (+0.0051 to +0.0102) |
| Opening market | 0.5019 | +0.0088 |
| Elo only | 0.5134 | +0.0203 |
| Closing market | 0.4931 | – |

| betting (LightGBM, 3% threshold, flat) | bets | ROI (95% CI) | CLV |
|---|---|---|---|
| at opening odds | 1,700 | +16.1% (+7.0% to +25.2%) | +10.5% |
| at closing odds | 3,181 | −1.1% (−6.6% to +4.4%) | −3.7% |

**How to read this:** the simulator's opening line is deliberately noisy, and
its closing line is close to the truth. The backtest therefore has a positive
and a negative control:

- It finds real value at opening odds. CLV is positive and rises with the edge
  threshold.
- It finds no edge against the efficient closing line, where losing about the
  bookmaker margin is the correct answer.

The model is well calibrated (ECE 0.007, the same as the closing line) but
does not beat the closing line on log loss. **None of this says anything about
real markets.** The real test is running the same command on your own data.

## LLM analyst (Phase 3.5)

An "analyst view" for each match, written by an LLM: **Google Gemini** (free tier,
the default) or **Anthropic Claude**, chosen with `SPINEDGE_LLM_PROVIDER`.
It **explains** the model's probability and the market. It does not replace
the model.

```bash
cp .env.example .env            # then set GEMINI_API_KEY=... (or ANTHROPIC_API_KEY) in backend/.env
uv run spinedge analyst context 3241 --predictions reports/synthetic/predictions.csv  # see the exact prompt, free
uv run spinedge analyst run 3241 --predictions reports/synthetic/predictions.csv      # one analysis (cached)
uv run spinedge analyst evaluate --predictions reports/synthetic/predictions.csv --sample 100   # shows the cost, sends nothing
uv run spinedge analyst evaluate --predictions reports/synthetic/predictions.csv --sample 100 --yes
```

**Input** (`analyst/context.py`, built from our own tables, never scraped):
the model probability, Elo, form, head-to-head, fatigue and rest for both
players, and per-bookmaker opening vs latest odds with the margin-free
probability, the move in points, its timing and the margin. Also listed:
known data gaps and optional notes (`--notes-file`, treated as untrusted).
A **decision time** (`--as-of-minutes`, default 60 before the start) cuts
off later odds, so the analyst sees only what a bettor could have seen.

**Output** (`analyst/schemas.py`, strict JSON via structured outputs, then
validated with Pydantic): `summary`, `market_view`, `model_vs_market`,
`key_factors[{factor, direction, importance}]`,
`risk_flags[{type, detail}]` (suspicious line movement, small sample,
fatigue, missing data, model-market disagreement, other), `confidence`, and
an optional `suggested_adjustment` of **at most ±5 percentage points**. An
out-of-range adjustment fails validation and is retried once.

**Rules** are in the versioned prompt (`prompts/analyst/v1/system.md`): use
only the data provided, invent nothing (no stats, injuries or news), say when
data is missing, and talk in probabilities, never "sure wins".

**The displayed probability comes from the model.** The adjustment is applied
only when `SPINEDGE_LLM_ADJUSTMENT=on`, and it's `off` by default. Turn it on
only if `spinedge analyst evaluate` reports that the adjusted probabilities
improve log loss (paired 95% interval below zero) **and** calibration (ECE not
worse) on held-out matches. The command writes `llm_adjustment.json` and
`llm_adjustment_sample.csv` next to the predictions.

**Cost control and review:**

- **Cache.** Results are cached per match in the `match_analyses` table, keyed
  by prompt version, model and a hash of the input. Unchanged inputs are never
  sent twice; new odds give a new hash and a fresh analysis.
- **Prompt caching.** The system prompt holds no per-match data, so it's
  marked for prompt caching.
- **Log.** Every call is appended to `data/llm_logs/analyst-YYYY-MM-DD.jsonl`
  with the exact user prompt, prompt version and hash, raw output, status,
  token usage and request id.
- **Cost estimate first.** `evaluate` prints an estimate and sends nothing
  without `--yes`. The Gemini free tier costs $0 (within Google's rate limits).
  Claude Opus 5.5 is roughly $0.05 per match.

**Providers** (`analyst/providers.py`; validation, caching, logging and the
toggle are shared, so both go through exactly the same checks):

| | Gemini (default) | Claude |
|---|---|---|
| model | `gemini-3.6-flash` (or `gemini-3.8-flash`, which was overloaded at first try) | `claude-opus-5-5` |
| JSON output | `response_mime_type` + `response_json_schema` | structured outputs (`output_config.format`) |
| thinking | model default | adaptive, effort `medium` |
| refusals | safety finish reasons / blocked prompt -> `refused` | `stop_reason: "refusal"` -> `refused`, server-side fallback on |
| rate limits | 429/5xx retried after 10, 30 and 60 s | SDK retries |
| cost | free tier | ~$0.05 per match |

**Gemini free tier:** Google's pricing page says free-tier content is used to
improve its products; the paid tier's isn't. SpinEdge only sends match
statistics and odds, but keep it in mind before adding private notes.
Cached analyses are keyed by model, so switching provider never reuses the
other provider's results.

The "Analyst view" panel on the match page arrives with the frontend in
Phase 4. It will be labelled as AI-generated.

### Bettor analysis with web research (prompts `analyst/v3` and `analyst/v4`)

v3 adds two inputs to the analysis:

- **Match history:** each player's last 10 completed matches before the start
  (opponent, opponent's rating at the time, result, sets) and every earlier
  meeting. Built by `analyst.context.match_history`, with the same "before the
  match" cut-off as the features.
- **Web research:** for **upcoming live matches only**, a first call to Gemini
  with **Google Search grounding** looks for injuries, withdrawals, schedule
  changes and results not in our data, and returns the cited sources
  (`analyst/research.py`, instructions in `prompts/analyst/v3/research.md`).
  It's stored in `match_research` (findings, sources, queries), logged, and
  passed to the analysis as untrusted context. It never runs for matches that
  have started (so it can't contain the result) or for historical/demo data.
  Turn it off with `SPINEDGE_ANALYST_WEB_RESEARCH=false`. Claude doesn't
  support it yet.

**v4 (the default)** is v3 for WTT men's singles: the system prompt knows the
tour and its tiers and is warier of thin markets (Feeder events, qualifying),
and the research looks for world ranking, recent WTT results and doubles at the
same event.

The API also returns **value flags** on every match: the best price per player
across bookmakers, and `value_side` / `value_ev` when the model (not a rating
estimate) rates a player 3+ points above the margin-free market *and* the best
price has a positive expected return (`GET /matches?value_only=true` sorts them
by expected return).

## WTT men's singles (the product)

SpinEdge covers **WTT tour men's singles only**: every tier (Feeder, Contender,
Star Contender, Champions, Smash, Finals), qualifying included. Everything WTT
lives in one database, `data/wtt/wtt.db`: the history you import plus live
data from the [OddsPapi](https://oddspapi.io) free plan (250 requests a month,
a licensed API). The synthetic and Setka data stay as **demo** data, labelled
"not WTT" in the app.

```bash
# 1. History: a WTT men's singles results file in the matches.csv format above
uv run spinedge wtt import --matches path/to/wtt_mens_singles.csv [--odds odds.csv]
#    or WTT official results files saved by scripts/spinedge_collect.py scan:
uv run spinedge wtt convert-results   # data/raw/*.json -> data/wtt/results_matches.csv
uv run spinedge wtt import --matches data/wtt/results_matches.csv
uv run spinedge live backfill-odds --since 2025-01-01   # past bookmaker prices (see below)
uv run spinedge --db data/wtt/wtt.db backtest --out reports/wtt   # model vs Elo and the market

# 2. Live (backend/.env: ODDSPAPI_API_KEY=...)
uv run spinedge live check     # lists the WTT men's singles draws on now; tests one
uv run spinedge live sync      # fixtures + odds + results of the draws being played
uv run spinedge live predict   # trains on history + live results, predicts upcoming
uv run spinedge live serve     # the API on the WTT data, then `npm run dev` in frontend/
uv run spinedge live status    # budget, fixtures, players not linked to history
```

`wtt convert-results` keeps individual men's singles only (no women's, doubles,
youth or team rubbers), drops matches without a real start time (some 2021
events only have `01/01/0001`) and anything the importer would reject, and
reports what it dropped. Event names are not in the results files: name events
in `data/events_meta.csv` (`event_id,name`), otherwise they show as
"WTT event <id>, <venue>". `scripts/spinedge_collect.py` is a standalone script
(`pip install requests brotli`); its own `build` writes `data/wtt_results.db`.

**Past odds (`live backfill-odds`).** The results files have no prices, so
without them the backtest can only compare the model with Elo. OddsPapi keeps
past fixtures: the backfill asks `/fixtures` once per men's singles draw over
the whole window (draw ids are reused every year, so about 84 requests cover
everything; `--max-requests`, default 100, caps it), then the free
`/historical-odds` for every finished fixture (one every 6 seconds, so a long
window takes hours). Each fixture is linked to its results match (same two
players, start within 36 hours; prices flipped if the players are listed the
other way round), and prices from after the results match's start are left
out. Progress is kept in `data/wtt/backfill_state.json`: Ctrl+C is safe, and
re-running continues. Unlinked fixtures are listed (usually a spelling for
`player_aliases.csv`). Price history comes from `SPINEDGE_LIVE_HISTORY_BOOKMAKERS`
(default `sbobet,1xbet,bet365`; Pinnacle has no WTT prices).

**Keeping history fresh.** Results files are the record of results; live
sync only fetches a few (`SPINEDGE_LIVE_RESULTS_PER_SYNC`, 3) so its requests
go to odds. Every week or so:

```bash
python scripts/spinedge_collect.py scan --start <last id + 1> --end <last id + 100>
uv run spinedge wtt convert-results
uv run spinedge wtt import --matches data/wtt/results_matches.csv   # also settles live matches
uv run spinedge live predict
```

When a match exists both as a live OddsPapi fixture and in the results files,
training uses the results copy only, and `wtt import` copies the result onto
the live fixture so its prediction settles on the track record.

**Finding the draws.** OddsPapi lists every WTT event as one tournament per
draw, with inconsistent names (`WTT Contender Doha, MS`, `WTT Star Contender
Doha, Singles`, or just `WTT Contender Tunis` next to `…, Women`). Each sync
spends 1 request on `/tournaments` and keeps the men's singles draws with
fixtures now or soon (`live/wtt.py`), plus draws seen in the last 3 days so
their results still arrive. `SPINEDGE_LIVE_TOURNAMENTS` pins ids by hand
instead. Between events (e.g. the winter break) a sync just says no event is on.

**One player, two sources.** OddsPapi writes "Lin, Yun-Ju", a results file
may say "Lin Yun-Ju". Both become the key `wtt:ju lin yun` (accents, commas,
hyphens and word order ignored), so history and live matches share one rating
and one record; the file's spelling is kept for display. For the odd player
whose spellings differ more than that (transliterations), add a row to
`data/wtt/player_aliases.csv` (`name,alias_of`) and sync again; `live status`
lists live players with no history.

**One sync** with one event on costs about 1 (`/tournaments`) + 1 per draw
(`/fixtures`) + 1 per 5 draws (`/odds-by-tournaments`) + up to
`SPINEDGE_LIVE_RESULTS_PER_SYNC` (3) results. Opening and closing prices of
finished matches (`/historical-odds`) are free. Several syncs a day during an
event fit the free plan.

**Safeguards**

- **Budget.** Every billable call is counted in `data/wtt/usage.json`. Once
  `SPINEDGE_LIVE_MONTHLY_BUDGET` (240) is reached, nothing more is sent
  until the 1st of the next month (UTC). Failed calls count too.
- **Pacing.** Calls wait for each endpoint's minimum gap, because a
  rate-limited call still costs a request.
- **Raw copies.** Every response is saved under `data/wtt/raw/`, so it can
  be re-parsed without spending requests.
- **Same validation as every source.** History and live data go through the
  normal importer. Odds captured after the start are rejected.

**Forward-test track record.** `live predict` writes each prediction to
`data/wtt/predictions_log.csv` and freezes it when the match starts, so the
track record only grades probabilities published *before* the match.

**Limits to expect**

- **History comes from you.** There is no free licensed WTT results dataset,
  and SpinEdge doesn't scrape. Live results cost 1 request each, so the model
  relies on the imported history; `live predict` needs 300 results in all.
- **Bookmaker.** Prices are polled from `SPINEDGE_LIVE_BOOKMAKER` (default
  SBOBET). During the first event, run `live check --tournament <id>` and
  switch if another book prices WTT with a lower margin.
- **Personal use.** OddsPapi's terms say the key is personal and the data
  can't be resold or redistributed.

## Development

```bash
uv run pytest          # tests
uv run ruff check .    # lint
uv run ruff format .   # format
uv run mypy src        # strict type checking
```
