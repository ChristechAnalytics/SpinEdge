# SpinEdge frontend

Next.js 16 (App Router), TypeScript, Tailwind CSS 4, TanStack Query and
Recharts. It reads everything from the SpinEdge API.

## Run it

```bash
# 1. API (from backend/): serves the synthetic dataset on http://127.0.0.1:8077
uv run spinedge serve

# 2. Frontend (from frontend/)
cp .env.example .env.local      # optional: NEXT_PUBLIC_API_URL, default http://127.0.0.1:8077
npm install
npm run dev                     # http://localhost:3000
```

To browse the real Setka dataset instead:

```bash
uv run spinedge --db data/setka_2022.db serve --predictions reports/setka_2022/predictions.csv --label "Setka Cup 2022 (real, no odds)"
```

## Pages

| route | what it shows |
|---|---|
| `/` | Upcoming matches or results with model vs market probability, the edge highlighted, and filters by league, dates and player |
| `/matches/[id]` | Probability breakdown, odds movement chart, pre-match factors, head-to-head, and the **Analyst view** panel |
| `/players/[id]` | Elo rating over time, recent form, record and recent matches |
| `/track-record` | Out-of-sample accuracy vs Elo and the market, calibration chart, simulated ROI, prediction history |
| `/about` | Methodology in plain language |

## Analyst view

The match page's analyst panel is **AI-generated** and labelled that way.
Opening a match only reads cached analyses; nothing is sent to an LLM until
you click **Generate analysis**. The model's probability is always the
displayed number. A suggested adjustment is shown next to it, but it isn't
applied unless `SPINEDGE_LLM_ADJUSTMENT=on`.

## Design notes

- Dark mode first, with a light toggle. An inline script sets the theme
  before the first paint, so there's no flash.
- Chart colours come from a validated palette, with separate light and dark
  shades. Each source keeps its colour everywhere: model blue, closing market
  orange, Elo aqua, opening market yellow.
- Loading skeletons, empty states and error states with retry throughout.
- The footer carries a responsible-gambling notice and a disclaimer.

## Checks

```bash
npx next typegen && npx tsc --noEmit
npx eslint src
npm run build
```
