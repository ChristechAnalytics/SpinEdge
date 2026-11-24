import { TrendingDown, TrendingUp } from "lucide-react";

import { Badge } from "@/components/ui";
import { EDGE_HIGHLIGHT, pct, pts } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Two-sided bar: A's share in the model colour, B's share in a muted tone. */
export function ProbBar({ p, className }: { p: number | null; className?: string }) {
  if (p === null) return <div className={cn("h-1.5 rounded-full bg-surface-2", className)} />;
  return (
    <div
      className={cn("flex h-1.5 gap-0.5 overflow-hidden rounded-full", className)}
      role="img"
      aria-label={`Player A ${pct(p)}, player B ${pct(1 - p)}`}
    >
      <div className="rounded-l-full bg-series-1" style={{ width: `${p * 100}%` }} />
      <div className="flex-1 rounded-r-full bg-text-3/40" />
    </div>
  );
}

/** Model minus market. Highlighted (icon + words, never colour alone) beyond the threshold. */
export function EdgeLabel({ edge, compact = false }: { edge: number | null; compact?: boolean }) {
  if (edge === null) return <span className="text-text-3">–</span>;
  const big = Math.abs(edge) >= EDGE_HIGHLIGHT;
  if (!big) return <span className="tabular text-text-2">{pts(edge)}</span>;
  const side = edge > 0 ? "A" : "B";
  const Icon = edge > 0 ? TrendingUp : TrendingDown;
  return (
    <Badge tone="good" className="tabular" title={`Model rates player ${side} ${pts(Math.abs(edge))} points above the market`}>
      <Icon className="h-3 w-3" aria-hidden />
      {pts(edge)}
      {!compact && <span className="font-normal">value {side}</span>}
    </Badge>
  );
}

export function ResultBadge({ winner, setsA, setsB }: { winner: "A" | "B" | null; setsA: number | null; setsB: number | null }) {
  if (!winner) return null;
  return (
    <span className="tabular text-xs text-text-2">
      {setsA !== null && setsB !== null ? `${setsA}–${setsB}` : `${winner} won`}
    </span>
  );
}
