/**
 * Tracked-bet scoring, the way a bettor measures it: 1 unit staked per bet at
 * the best price available when the bet was tracked.
 *   - a win returns (odds - 1) units, a loss costs 1 unit;
 *   - bets tracked without a price count for accuracy but not for profit;
 *   - cancelled matches are void.
 * Nothing here is real money.
 */
import type { MatchSummary } from "@/lib/api";
import type { Pick } from "@/lib/fan-store";

export type PickOutcome = "pending" | "won" | "lost" | "void";

export type ScoredPick = Pick & {
  outcome: PickOutcome;
  /** Profit in units (null when there was no price or it isn't settled). */
  profit: number | null;
  /** Your pick went against SpinEdge's favourite. */
  againstSpinEdge: boolean;
  /** SpinEdge's favourite won (null until settled or when it had no clear favourite). */
  spinEdgeRight: boolean | null;
  match?: MatchSummary;
};

export function spinEdgeFavourite(probA: number | null): "A" | "B" | null {
  if (probA === null || Math.abs(probA - 0.5) < 0.005) return null;
  return probA > 0.5 ? "A" : "B";
}

/** Expected return per unit for backing a side at a price, given SpinEdge's probability. */
export function expectedReturn(probA: number | null, side: "A" | "B", price: number | null | undefined): number | null {
  if (probA === null || price === null || price === undefined) return null;
  const p = side === "A" ? probA : 1 - probA;
  return p * price - 1;
}

export function scorePick(pick: Pick, match: MatchSummary | undefined): ScoredPick {
  const fav = spinEdgeFavourite(pick.probA);
  const againstSpinEdge = fav !== null && fav !== pick.side;
  const base = { ...pick, againstSpinEdge, match };
  if (!match) return { ...base, outcome: "pending", profit: null, spinEdgeRight: null };
  if (match.state === "cancelled") return { ...base, outcome: "void", profit: null, spinEdgeRight: null };
  if (match.winner === null) return { ...base, outcome: "pending", profit: null, spinEdgeRight: null };
  const won = match.winner === pick.side;
  const price = pick.odds ?? null;
  return {
    ...base,
    outcome: won ? "won" : "lost",
    profit: price === null ? null : won ? price - 1 : -1,
    spinEdgeRight: fav === null ? null : fav === match.winner,
  };
}

export type Scorecard = {
  settled: number;
  correct: number;
  pending: number;
  accuracy: number | null;
  /** SpinEdge's accuracy on the same settled matches. */
  spinEdgeAccuracy: number | null;
  /** Units won or lost on settled bets that had a price. */
  profit: number;
  /** Settled bets with a price (1 unit each). */
  staked: number;
  roi: number | null;
  currentStreak: number;
  bestStreak: number;
};

export function scorecard(scored: ScoredPick[]): Scorecard {
  const settled = scored.filter((p) => p.outcome === "won" || p.outcome === "lost");
  const correct = settled.filter((p) => p.outcome === "won").length;
  const judged = settled.filter((p) => p.spinEdgeRight !== null);
  const seRight = judged.filter((p) => p.spinEdgeRight).length;
  const priced = settled.filter((p) => p.profit !== null);
  const profit = priced.reduce((sum, p) => sum + (p.profit ?? 0), 0);

  const chrono = [...settled].sort((a, b) => a.startTime.localeCompare(b.startTime));
  let run = 0;
  let best = 0;
  for (const p of chrono) {
    run = p.outcome === "won" ? run + 1 : 0;
    best = Math.max(best, run);
  }
  return {
    settled: settled.length,
    correct,
    pending: scored.filter((p) => p.outcome === "pending").length,
    accuracy: settled.length ? correct / settled.length : null,
    spinEdgeAccuracy: judged.length ? seRight / judged.length : null,
    profit,
    staked: priced.length,
    roi: priced.length ? profit / priced.length : null,
    currentStreak: run,
    bestStreak: best,
  };
}
