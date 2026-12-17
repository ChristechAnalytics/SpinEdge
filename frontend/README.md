# SpinEdge frontend

The bettor app: SpinEdge's probability next to the bookmakers' odds, value
flags, AI analysis with web research, tracked bets and a public track record.
Next.js 16 (App Router), TypeScript, Tailwind CSS 4, TanStack Query and
Recharts. All data comes from the SpinEdge API.

## Run it

```bash
# 1. API (from backend/) on http://127.0.0.1:8077
uv run spinedge live serve       # WTT men's singles (history + live)
# or: uv run spinedge serve       # demo data, labelled "not WTT"

# 2. Frontend (from frontend/)
cp .env.example .env.local      # optional: NEXT_PUBLIC_API_URL, default http://127.0.0.1:8077
npm install
npm run dev                     # http://localhost:3000
```

Restart the API after a `live sync` / `live predict`: it loads its data at startup.

## The bettor's journey

1. **Home (`/`).** First visit: why bettors win on price, not winners. Then
   today's **value spots** (best expected return first), your tracked-bets
   scorecard (units, ROI), players you follow, matches starting soon, results
   and a track-record teaser.
2. **Find (`/matches`).** A **Value** tab plus upcoming, result-pending and
   results tabs. Every card shows the best price per player, SpinEdge's chance
   and the market's (margin removed), and a value badge in words. Prices of
   5.00+ are labelled long shots.
3. **Check (`/matches/[id]`).** The **value check** (chance vs implied chance,
   expected return per side, a plain verdict), per-bookmaker odds with margins,
   line movement chart and a warning on moves of 8+ points, the player
   comparison, head-to-head, and the **AI analysis** (prompt `analyst/v3`):
   web research with sources (upcoming live matches only), what the market
   says, SpinEdge vs the market, key factors, risk flags (incl. suspicious line
   movement) and a suggested adjustment that is never applied.
4. **Track (`/me`).** Tap a price to track a bet at the current best price,
   no real money. Bets settle in units (win = odds - 1, loss = -1): profit,
   ROI, winners picked vs SpinEdge, open / waiting / settled bets.
5. **Verify (`/accuracy`, `/about`).** Track record: flagged bets (ROI with
   95% range, closing-price advantage, worst run, profit chart), log loss vs
   the opening and closing market, confidence bands, calibration. "How it
   works" explains odds, margin, value and the risks.

## Where the user's data lives

Tracked bets, follows and preferences are stored in `localStorage` (`spinedge.fan.v1`),
namespaced by the API's `dataset_id`, so demo bets never mix with live ones.
No account, nothing personal leaves the browser. The only call is an anonymous
`POST /matches/{id}/interest` when a match is first picked, so the live sync
fetches those results first and picks get settled.

## Design notes

- Dark mode first, with a light toggle; an inline script sets the theme before
  the first paint.
- Desktop top navigation; on phones a bottom tab bar, with a badge for picks
  waiting on a result.
- Player A and player B keep their colours everywhere (`--color-player-a/b`).
- Every list has loading skeletons, empty states with a next step, and error
  states with retry; an offline banner appears when the API can't be reached.
- Toasts confirm tracked bets (with the expected return at that price) and follows, with Undo.
- The footer carries the responsible-gambling notice (18+, help lines).
- Motion respects `prefers-reduced-motion`.

## Checks

```bash
npx next typegen && npx tsc --noEmit
npx eslint src
npm run build      # stop `npm run dev` first: both write to .next/
```
