# SpinEdge frontend

The fan app: follow table tennis players, pick match winners, and see how your
calls compare with SpinEdge's predictions. Next.js 16 (App Router),
TypeScript, Tailwind CSS 4, TanStack Query and Recharts. All data comes from
the SpinEdge API. There are no betting features and no odds in the UI.

## Run it

```bash
# 1. API (from backend/): demo data on http://127.0.0.1:8077
uv run spinedge serve            # or: uv run spinedge live serve   (live data)

# 2. Frontend (from frontend/)
cp .env.example .env.local      # optional: NEXT_PUBLIC_API_URL, default http://127.0.0.1:8077
npm install
npm run dev                     # http://localhost:3000
```

Restart the API after a `live sync` / `live predict`: it loads its data at startup.

## The fan's journey

1. **Home (`/`).** First visit: a three-step welcome (follow players, pick
   winners, beat SpinEdge). After that: your scorecard, your players' next
   matches (or top players to follow), upcoming matches to pick straight from
   the list, latest results, and how accurate SpinEdge has been.
2. **Pick (`/matches`, `/matches/[id]`).** Pick who wins before the match
   starts. SpinEdge's prediction stays hidden until you pick, so it doesn't sway
   you (a setting turns this off). Picks can be changed until the start, then lock.
3. **Understand (`/matches/[id]`).** How the two players compare (rating, form,
   sets won, fatigue, rest, head-to-head), SpinEdge's prediction in plain
   words, and an optional **AI match preview** (labelled AI-generated, odds-free
   prompt `analyst/v2`).
4. **Follow (`/players`, `/players/[id]`).** Rankings with search and sorting;
   player pages with rating history, form, next matches and recent results.
5. **Score (`/me`).** Points (10 per correct pick, 20 when you beat
   SpinEdge's favourite), accuracy vs SpinEdge on the same matches, streaks,
   open / waiting / settled picks, followed players and settings.
6. **Trust (`/accuracy`, `/about`).** How often SpinEdge's favourite won,
   whether its percentages come true (confidence bands, calibration chart), and
   how everything works.

## Where the fan's data lives

Picks, follows and preferences are stored in `localStorage` (`spinedge.fan.v1`),
namespaced by the API's `dataset_id`, so demo picks never mix with live picks.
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
- Toasts confirm picks and follows, with Undo on a new pick.
- Motion respects `prefers-reduced-motion`.

## Checks

```bash
npx next typegen && npx tsc --noEmit
npx eslint src
npm run build      # stop `npm run dev` first: both write to .next/
```
