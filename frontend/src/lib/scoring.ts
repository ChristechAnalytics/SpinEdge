/**
 * Pick scoring. Simple and visible to the fan:
 *   - a correct pick earns 10 points;
 *   - a correct pick on the player SpinEdge rated as the underdog earns 20
 *     (you beat SpinEdge);
 *   - wrong picks earn nothing, cancelled matches don't count.
 */
import type { MatchSummary } from "@/lib/api";
import type { Pick } from "@/lib/fan-store";

export const POINTS_CORRECT = 10;
export const POINTS_UPSET = 20;

export type PickOutcome = "pending" | "won" | "lost" | "void";

export type ScoredPick = Pick & {
  outcome: PickOutcome;
  points: number;
  /** Your pick went against SpinEdge's favourite. */
  againstSpinEdge: boolean;
  /** SpinEdge's favourite won (null until settled or when it had no number). */
  spinEdgeRight: boolean | null;
  match?: MatchSummary;
};

export function spinEdgeFavourite(probA: number | null): "A" | "B" | null {
  if (probA === null || Math.abs(probA - 0.5) < 0.005) return null;
  return probA > 0.5 ? "A" : "B";
}

export function scorePick(pick: Pick, match: MatchSummary | undefined): ScoredPick {
  const fav = spinEdgeFavourite(pick.probA);
  const againstSpinEdge = fav !== null && fav !== pick.side;
  const base = { ...pick, againstSpinEdge, match };
  if (!match) return { ...base, outcome: "pending", points: 0, spinEdgeRight: null };
  if (match.state === "cancelled") return { ...base, outcome: "void", points: 0, spinEdgeRight: null };
  if (match.winner === null) return { ...base, outcome: "pending", points: 0, spinEdgeRight: null };
  const won = match.winner === pick.side;
  return {
    ...base,
    outcome: won ? "won" : "lost",
    points: won ? (againstSpinEdge ? POINTS_UPSET : POINTS_CORRECT) : 0,
    spinEdgeRight: fav === null ? null : fav === match.winner,
  };
}

export type Scorecard = {
  points: number;
  settled: number;
  correct: number;
  pending: number;
  accuracy: number | null;
  /** SpinEdge's accuracy on the same settled matches. */
  spinEdgeAccuracy: number | null;
  /** Correct picks against SpinEdge's favourite. */
  upsets: number;
  currentStreak: number;
  bestStreak: number;
};

export function scorecard(scored: ScoredPick[]): Scorecard {
  const settled = scored.filter((p) => p.outcome === "won" || p.outcome === "lost");
  const correct = settled.filter((p) => p.outcome === "won").length;
  const judged = settled.filter((p) => p.spinEdgeRight !== null);
  const seRight = judged.filter((p) => p.spinEdgeRight).length;

  // Streaks in the order matches were played.
  const chrono = [...settled].sort((a, b) => a.startTime.localeCompare(b.startTime));
  let run = 0;
  let best = 0;
  for (const p of chrono) {
    run = p.outcome === "won" ? run + 1 : 0;
    best = Math.max(best, run);
  }
  return {
    points: settled.reduce((sum, p) => sum + p.points, 0),
    settled: settled.length,
    correct,
    pending: scored.filter((p) => p.outcome === "pending").length,
    accuracy: settled.length ? correct / settled.length : null,
    spinEdgeAccuracy: judged.length ? seRight / judged.length : null,
    upsets: settled.filter((p) => p.outcome === "won" && p.againstSpinEdge).length,
    currentStreak: run,
    bestStreak: best,
  };
}
