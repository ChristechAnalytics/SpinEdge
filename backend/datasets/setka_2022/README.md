# Setka Cup, June–July 2022 (real data)

Real table tennis results from the Setka Cup men's league in Ukraine:
**7,846 matches, 565 players, 10 June – 8 July 2022**, every match of that
period, with set and point scores.

## Source and licence

- Dataset: ["One month table tennis dataset"](https://www.kaggle.com/datasets/medaxone/one-month-table-tennis-dataset)
  on Kaggle, published by **Medaxone** on 2022-07-15.
- Licence: **CC0: Public Domain**. Free to use, modify and redistribute,
  including commercially. Attribution isn't required but is given here.
- `raw/Setka.csv` is the original file, unchanged.

## Files

| file | what it is |
|---|---|
| `raw/Setka.csv` | original download (7,851 rows) |
| `matches.csv` | converted to SpinEdge's import format (7,846 rows) |

Rebuild `matches.csv` from the raw file with:

```bash
uv run spinedge convert-setka datasets/setka_2022/raw/Setka.csv
```

## What the conversion changes

| change | rows |
|---|---|
| Dropped exact duplicates (same start time and players) | 4 |
| Dropped a row with the same player on both sides | 1 |
| Removed a placeholder `0-0` "fourth set" from 3-0 matches | 3 |
| Start times converted from Kyiv time to an explicit UTC offset | all |

Every remaining row passes the importer's score validation (legal set
scores, no sets after the match was decided, winner consistent with score).

## Limitations

- **No odds.** The backtest can compare the model with Elo, but not with the
  market, and it can't simulate betting. For that you need an odds source
  (see the root README).
- **One month only.** Ratings start from scratch, and the first week is
  mostly warm-up.
- **Timezone is an assumption.** The source gives local times without a zone;
  they are read as Europe/Kyiv. This only affects the "matches today" feature.
- **Players are identified by abbreviated name** (e.g. `Marchuk M.`), since
  the source has no player ids. Two players sharing a surname and initial
  would be merged.

## Load it

```bash
uv run spinedge --db data/setka_2022.db import --matches datasets/setka_2022/matches.csv
uv run spinedge --db data/setka_2022.db backtest --out reports/setka_2022 \
    --min-train-days 7 --warmup-days 3 --period W-MON
```
