"use client";

import { Check, ChevronRight, Clock, Eye, Lock, Star, Trophy, X } from "lucide-react";
import Link from "next/link";

import { Avatar, Badge } from "@/components/ui";
import type { MatchSummary } from "@/lib/api";
import type { Pick, Side } from "@/lib/fan-store";
import { dayLabel, displayName, pct, startsIn, timeOnly } from "@/lib/format";
import { useFanState, usePickAction } from "@/lib/hooks";
import { POINTS_CORRECT, POINTS_UPSET, scorePick, spinEdgeFavourite } from "@/lib/scoring";
import { cn } from "@/lib/utils";

/** Two-sided bar: player A in the A colour, player B in the B colour. */
export function ProbSplit({ p, className, size = "md" }: { p: number; className?: string; size?: "sm" | "md" }) {
  return (
    <div
      className={cn("flex gap-0.5 overflow-hidden rounded-full", size === "sm" ? "h-1.5" : "h-2.5", className)}
      role="img"
      aria-label={`Player A ${pct(p)}, player B ${pct(1 - p)}`}
    >
      <div className="rounded-l-full bg-player-a transition-[width] duration-500" style={{ width: `${p * 100}%` }} />
      <div className="flex-1 rounded-r-full bg-player-b" />
    </div>
  );
}

export function StatusChip({ m, now }: { m: MatchSummary; now: string }) {
  if (m.state === "upcoming") {
    return (
      <span className="tabular inline-flex items-center gap-1 text-xs text-text-3">
        <Clock className="h-3 w-3" aria-hidden /> {startsIn(m.start_time, now)}
      </span>
    );
  }
  if (m.state === "awaiting_result") return <Badge tone="warning">Result pending</Badge>;
  if (m.state === "cancelled") return <Badge>Cancelled</Badge>;
  return <Badge>Final</Badge>;
}

/** How a settled pick went, in words and icon (never colour alone). */
export function PickOutcome({ pick, m, compact = false }: { pick: Pick; m: MatchSummary; compact?: boolean }) {
  const s = scorePick(pick, m);
  if (s.outcome === "pending") {
    return (
      <Badge tone="accent">
        <Check className="h-3 w-3" aria-hidden /> {compact ? "Picked" : "Your pick is in"}
      </Badge>
    );
  }
  if (s.outcome === "void") return <Badge>Pick void (cancelled)</Badge>;
  if (s.outcome === "won") {
    return (
      <Badge tone="good">
        <Trophy className="h-3 w-3" aria-hidden /> +{s.points}
        {!compact && (s.againstSpinEdge ? " Upset call!" : " You called it")}
      </Badge>
    );
  }
  return (
    <Badge tone="critical">
      <X className="h-3 w-3" aria-hidden /> {compact ? "Missed" : "Missed this one"}
    </Badge>
  );
}

type RowProps = {
  m: MatchSummary;
  side: Side;
  revealed: boolean;
  pick: Pick | undefined;
  canPick: boolean;
  onPick: (side: Side) => void;
  following: boolean;
};

function PlayerLine({ m, side, revealed, pick, canPick, onPick, following }: RowProps) {
  const player = side === "A" ? m.player_a : m.player_b;
  const p = m.prob_a === null ? null : side === "A" ? m.prob_a : 1 - m.prob_a;
  const isWinner = m.winner === side;
  const isLoser = m.winner !== null && !isWinner;
  const picked = pick?.side === side;
  const sets = side === "A" ? m.sets_a : m.sets_b;
  const name = displayName(player.name);

  return (
    <div className="flex items-center gap-3">
      <Avatar id={player.id} name={player.name} size="sm" />
      <div className="flex min-w-0 flex-1 items-center gap-1.5">
        <Link
          href={`/players/${player.id}`}
          className={cn(
            "truncate text-sm hover:underline",
            isWinner ? "font-semibold text-text" : isLoser ? "text-text-3" : "text-text",
          )}
        >
          {name}
        </Link>
        {following && <Star className="h-3 w-3 shrink-0 fill-warning text-warning" aria-label="Following" />}
        {picked && (
          <span className="shrink-0 rounded bg-accent/15 px-1.5 text-[10px] font-semibold uppercase tracking-wide text-accent">
            Your pick
          </span>
        )}
      </div>
      {m.state === "finished" && sets !== null ? (
        <span className={cn("tabular w-6 text-right text-sm", isWinner ? "font-semibold text-text" : "text-text-3")}>
          {sets}
        </span>
      ) : null}
      {revealed && p !== null && m.state !== "finished" && (
        <span className={cn("tabular w-10 text-right text-sm", p >= 0.5 ? "font-semibold text-text" : "text-text-2")}>
          {pct(p)}
        </span>
      )}
      {canPick && (
        <button
          type="button"
          onClick={() => onPick(side)}
          aria-pressed={picked}
          aria-label={`Pick ${name} to win`}
          className={cn(
            "h-8 min-w-16 cursor-pointer rounded-lg px-3 text-xs font-semibold transition-colors",
            picked
              ? "bg-accent text-accent-fg"
              : "border border-border bg-surface text-text hover:border-accent hover:text-accent",
          )}
        >
          {picked ? (
            <span className="inline-flex items-center gap-1">
              <Check className="h-3.5 w-3.5" aria-hidden /> Picked
            </span>
          ) : (
            "Pick"
          )}
        </button>
      )}
    </div>
  );
}

/**
 * A match with everything a fan does with it: pick a winner, see SpinEdge's
 * prediction (revealed after picking unless the fan turned that off), and
 * see how the pick went once the result is in.
 */
export function MatchCard({ m, now, className }: { m: MatchSummary; now: string; className?: string }) {
  const { fan } = useFanState();
  const pickAction = usePickAction();
  const pick = fan.pickFor(m.id);
  const canPick = fan.ready && m.state === "upcoming";
  const revealed = m.state !== "upcoming" || pick !== undefined || fan.prefs.showBeforePick;
  const onPick = (side: Side) => pickAction(m, side);

  const rowProps = { m, revealed, pick, canPick, onPick };
  const favourite = spinEdgeFavourite(m.prob_a);
  const spinEdgeRight = m.winner !== null && favourite !== null ? m.winner === favourite : null;

  return (
    <article className={cn("rounded-2xl border border-border bg-surface p-4 transition-colors hover:border-text-3/40", className)}>
      <header className="mb-3 flex items-center justify-between gap-2">
        <p className="min-w-0 truncate text-xs text-text-3">
          <span className="tabular">
            {dayLabel(m.start_time, now)} · {timeOnly(m.start_time)}
          </span>{" "}
          · {m.competition}
        </p>
        <StatusChip m={m} now={now} />
      </header>

      <div className="space-y-2.5">
        <PlayerLine {...rowProps} side="A" following={fan.isFollowing(m.player_a.id)} />
        <PlayerLine {...rowProps} side="B" following={fan.isFollowing(m.player_b.id)} />
      </div>

      {revealed && m.prob_a !== null && m.state !== "finished" && m.state !== "cancelled" && (
        <div className="animate-in mt-3">
          <ProbSplit p={m.prob_a} size="sm" />
        </div>
      )}

      <footer className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
        <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-xs text-text-3">
          {pick ? (
            <PickOutcome pick={pick} m={m} compact />
          ) : m.state === "upcoming" ? (
            fan.prefs.showBeforePick ? (
              <span>Pick a winner: {POINTS_CORRECT} pts, {POINTS_UPSET} if you beat SpinEdge</span>
            ) : (
              <span className="inline-flex items-center gap-1">
                <Eye className="h-3 w-3" aria-hidden /> Pick to reveal SpinEdge&apos;s call
              </span>
            )
          ) : m.state === "awaiting_result" ? (
            <span className="inline-flex items-center gap-1">
              <Lock className="h-3 w-3" aria-hidden /> Picks closed
            </span>
          ) : null}
          {spinEdgeRight !== null && (
            <span className="inline-flex items-center gap-1">
              · SpinEdge {spinEdgeRight ? "called it" : "missed"}
              {spinEdgeRight ? <Check className="h-3 w-3 text-good" aria-hidden /> : <X className="h-3 w-3" aria-hidden />}
            </span>
          )}
        </div>
        <Link
          href={`/matches/${m.id}`}
          className="inline-flex items-center gap-0.5 text-xs font-medium text-accent hover:underline"
          aria-label={`Match details: ${displayName(m.player_a.name)} vs ${displayName(m.player_b.name)}`}
        >
          {m.state === "upcoming" ? "Preview" : "Details"} <ChevronRight className="h-3.5 w-3.5" aria-hidden />
        </Link>
      </footer>
    </article>
  );
}

export function MatchCardSkeleton() {
  return (
    <div className="rounded-2xl border border-border bg-surface p-4" aria-hidden>
      <div className="mb-3 h-3 w-40 animate-pulse rounded bg-surface-2" />
      <div className="space-y-3">
        <div className="h-7 animate-pulse rounded-lg bg-surface-2" />
        <div className="h-7 animate-pulse rounded-lg bg-surface-2" />
      </div>
      <div className="mt-4 h-3 w-32 animate-pulse rounded bg-surface-2" />
    </div>
  );
}
