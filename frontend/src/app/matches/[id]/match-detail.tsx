"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Check, Eye, Info, Lock, Trophy } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { AnalystPanel } from "@/components/analyst-panel";
import { FollowButton } from "@/components/follow-button";
import { PickOutcome, ProbSplit, StatusChip } from "@/components/match-card";
import { Avatar, Badge, Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { api, type FactorRow, type MatchDetail, type MatchSummary } from "@/lib/api";
import type { Side } from "@/lib/fan-store";
import { dateOnly, dateTime, displayName, num, pct } from "@/lib/format";
import { useFanState, usePickAction } from "@/lib/hooks";
import { POINTS_CORRECT, POINTS_UPSET } from "@/lib/scoring";
import { cn } from "@/lib/utils";

export function MatchDetailView({ id }: { id: number }) {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ["match", id], queryFn: () => api.match(id) });
  const { fan, now } = useFanState();
  const [peek, setPeek] = useState(false);

  if (error) {
    return (
      <Card>
        <ErrorState error={error} onRetry={() => refetch()} />
      </Card>
    );
  }
  if (isPending || !now) return <MatchSkeleton />;

  const m = data.match;
  const pick = fan.pickFor(m.id);
  const revealed = m.state !== "upcoming" || pick !== undefined || fan.prefs.showBeforePick || peek;

  return (
    <div className="space-y-5">
      <Link href="/matches" className="inline-flex items-center gap-1 text-sm text-text-2 hover:text-text">
        <ArrowLeft className="h-4 w-4" aria-hidden /> Matches
      </Link>

      <MatchHeader data={data} now={now} />

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="min-w-0 space-y-5">
          <PickPanel m={m} />
          <PredictionCard m={m} revealed={revealed} onPeek={() => setPeek(true)} />
          <Card>
            <CardHeader
              title="How they compare"
              description="Everything known before the match. A tick shows who each factor favours."
            />
            <CardBody className="pt-2">
              <Factors factors={data.factors} m={m} />
            </CardBody>
          </Card>
          <HeadToHead data={data} />
        </div>
        <div className="min-w-0 space-y-5">
          <AnalystPanel matchId={m.id} nameA={displayName(m.player_a.name)} nameB={displayName(m.player_b.name)} revealed={revealed}
            onPeek={() => setPeek(true)}
          />
        </div>
      </div>
    </div>
  );
}

function PlayerBlock({ player, align, winner }: { player: { id: number; name: string }; align: "left" | "right"; winner: boolean | null }) {
  return (
    <div className={cn("flex min-w-0 flex-1 flex-col gap-2", align === "right" ? "items-end text-right" : "items-start")}>
      <Avatar id={player.id} name={player.name} size="xl" />
      <Link
        href={`/players/${player.id}`}
        className={cn(
          "text-lg font-semibold leading-tight hover:underline sm:text-2xl",
          winner === false ? "text-text-3" : "text-text",
        )}
      >
        {displayName(player.name)}
      </Link>
      <FollowButton player={player} size="sm" className="-mx-1.5" />
    </div>
  );
}

function MatchHeader({ data, now }: { data: MatchDetail; now: string }) {
  const m = data.match;
  const done = m.state === "finished" && m.winner !== null;
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-3 text-xs text-text-3">
        <span>
          {m.competition} · {dateTime(m.start_time)} · best of {data.best_of}
        </span>
        <StatusChip m={m} now={now} />
      </div>
      <div className="flex items-start gap-3 p-5 sm:gap-6">
        <PlayerBlock player={m.player_a} align="left" winner={done ? m.winner === "A" : null} />
        <div className="flex shrink-0 flex-col items-center gap-1 self-center">
          {done ? (
            <>
              <span className="tabular text-3xl font-semibold text-text sm:text-4xl">
                {m.sets_a}–{m.sets_b}
              </span>
              <span className="text-xs text-text-3">sets</span>
            </>
          ) : (
            <span className="text-sm font-medium text-text-3">vs</span>
          )}
        </div>
        <PlayerBlock player={m.player_b} align="right" winner={done ? m.winner === "B" : null} />
      </div>
      {done && data.sets.length > 0 && (
        <div className="flex flex-wrap justify-center gap-2 border-t border-border px-5 py-3">
          {data.sets.map((s) => (
            <span key={s.number} className="tabular rounded-lg bg-surface-2 px-2.5 py-1 text-sm text-text-2">
              <span className={s.points_a > s.points_b ? "font-semibold text-text" : ""}>{s.points_a}</span>–
              <span className={s.points_b > s.points_a ? "font-semibold text-text" : ""}>{s.points_b}</span>
            </span>
          ))}
        </div>
      )}
    </Card>
  );
}

function PickPanel({ m }: { m: MatchSummary }) {
  const { fan } = useFanState();
  const pickAction = usePickAction();
  const pick = fan.pickFor(m.id);

  if (m.state !== "upcoming") {
    return (
      <Card>
        <CardBody className="flex flex-wrap items-center justify-between gap-3 pt-5">
          <div className="flex items-center gap-3">
            {pick ? <Trophy className="h-5 w-5 text-accent" aria-hidden /> : <Lock className="h-5 w-5 text-text-3" aria-hidden />}
            <div>
              <p className="font-medium text-text">
                {pick
                  ? `You picked ${displayName(pick.side === "A" ? m.player_a.name : m.player_b.name)}`
                  : m.state === "cancelled"
                    ? "This match was cancelled"
                    : "Picks are closed for this match"}
              </p>
              <p className="text-sm text-text-2">
                {pick
                  ? m.state === "awaiting_result"
                    ? "The match has started. Your pick is scored when the result comes in."
                    : "Here's how your call went."
                  : "Picks lock when a match starts."}
              </p>
            </div>
          </div>
          {pick && <PickOutcome pick={pick} m={m} />}
        </CardBody>
      </Card>
    );
  }

  const choose = (side: Side) => pickAction(m, side);
  return (
    <Card className="border-accent/40">
      <CardHeader
        title="Who wins?"
        description={
          pick
            ? "You can change your pick until the match starts."
            : `Make your call: ${POINTS_CORRECT} points if you're right, ${POINTS_UPSET} if SpinEdge got it wrong.`
        }
      />
      <CardBody>
        <div className="grid grid-cols-2 gap-3">
          {(["A", "B"] as Side[]).map((side) => {
            const player = side === "A" ? m.player_a : m.player_b;
            const selected = pick?.side === side;
            return (
              <button
                key={side}
                type="button"
                disabled={!fan.ready}
                onClick={() => choose(side)}
                aria-pressed={selected}
                className={cn(
                  "relative flex cursor-pointer flex-col items-center gap-2 rounded-2xl border-2 p-4 text-center transition-all disabled:opacity-50",
                  selected
                    ? "border-accent bg-accent/10"
                    : "border-border bg-surface hover:-translate-y-0.5 hover:border-text-3/60",
                )}
              >
                {selected && (
                  <span className="absolute right-2 top-2 flex h-6 w-6 items-center justify-center rounded-full bg-accent text-accent-fg">
                    <Check className="h-4 w-4" aria-hidden />
                  </span>
                )}
                <Avatar id={player.id} name={player.name} size="lg" />
                <span className="text-sm font-semibold text-text sm:text-base">{displayName(player.name)}</span>
                <span className={cn("text-xs", selected ? "font-medium text-accent" : "text-text-3")}>
                  {selected ? "Your pick" : "Pick to win"}
                </span>
              </button>
            );
          })}
        </div>
      </CardBody>
    </Card>
  );
}

function PredictionCard({ m, revealed, onPeek }: { m: MatchSummary; revealed: boolean; onPeek: () => void }) {
  const p = m.prob_a;
  const rating = m.prob_source === "rating";
  const fav = p === null ? null : p >= 0.5 ? m.player_a : m.player_b;
  const favP = p === null ? null : Math.max(p, 1 - p);

  return (
    <Card>
      <CardHeader
        title="SpinEdge's prediction"
        description={rating ? "Rating estimate: based on the players' ratings while the model builds up results." : "From SpinEdge's model, made before the match."}
        action={rating ? <Badge>Rating estimate</Badge> : <Badge tone="accent">Model</Badge>}
      />
      <CardBody>
        {p === null ? (
          <EmptyState title="No prediction for this match">SpinEdge doesn&apos;t have enough data on these players yet.</EmptyState>
        ) : !revealed ? (
          <div className="relative overflow-hidden rounded-xl bg-surface-2 px-4 py-8 text-center">
            <div aria-hidden className="pointer-events-none absolute inset-x-6 top-1/2 h-3 -translate-y-1/2 rounded-full bg-text-3/20 blur-sm" />
            <div className="relative">
              <Eye className="mx-auto h-6 w-6 text-text-3" aria-hidden />
              <p className="mt-2 font-medium text-text">Make your pick to reveal SpinEdge&apos;s call</p>
              <p className="mt-1 text-sm text-text-2">Hidden so it doesn&apos;t sway you.</p>
              <Button variant="ghost" size="sm" className="mt-3" onClick={onPeek}>
                Show me anyway
              </Button>
            </div>
          </div>
        ) : (
          <div className="animate-in space-y-4">
            <div className="flex items-end justify-between gap-4">
              <div>
                <p className="tabular text-3xl font-semibold text-player-a">{pct(p)}</p>
                <p className="text-sm text-text-2">{displayName(m.player_a.name)}</p>
              </div>
              <div className="text-right">
                <p className="tabular text-3xl font-semibold text-player-b">{pct(1 - p)}</p>
                <p className="text-sm text-text-2">{displayName(m.player_b.name)}</p>
              </div>
            </div>
            <ProbSplit p={p} />
            {fav && favP !== null && (
              <p className="text-sm text-text-2">
                {favP < 0.505 ? (
                  <>SpinEdge sees this as even: neither player has a clear edge in the data yet.</>
                ) : favP < 0.55 ? (
                  <>This is close to a coin flip. A slight edge to <span className="font-medium text-text">{displayName(fav.name)}</span>.</>
                ) : favP < 0.7 ? (
                  <>
                    <span className="font-medium text-text">{displayName(fav.name)}</span> is the favourite, but upsets at this
                    level happen about {Math.round((1 - favP) * 10)} times in 10.
                  </>
                ) : (
                  <>
                    <span className="font-medium text-text">{displayName(fav.name)}</span> is a clear favourite. Still, about{" "}
                    {Math.max(1, Math.round((1 - favP) * 10))} in 10 matches like this end in an upset.
                  </>
                )}
              </p>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}

const FACTOR_LABELS: Record<string, { label: string; help: string }> = {
  elo: { label: "Rating", help: "Strength from all past results. Everyone starts at 1,500." },
  form5: { label: "Won, last 5", help: "Share of the last 5 matches won." },
  form20: { label: "Won, last 20", help: "Share of the last 20 matches won." },
  set_win_pct: { label: "Sets won, last 20", help: "Share of sets won over the last 20 matches." },
  today: { label: "Matches today", help: "Matches already played today. More can mean tired legs." },
  last24h: { label: "Matches, last 24 h", help: "Matches played in the previous 24 hours." },
  rest: { label: "Rest", help: "Time since their previous match." },
  experience: { label: "Rated matches", help: "How many results the rating is based on." },
  h2h: { label: "Head-to-head wins", help: "Wins in earlier meetings between these two." },
};

function formatFactor(v: number | null, format: FactorRow["format"]): string {
  if (v === null) return "–";
  if (format === "pct") return pct(v);
  if (format === "rating") return num(v, 0);
  if (format === "days") return v < 1 / 24 ? `${Math.round(v * 24 * 60)} min` : v < 1 ? `${Math.round(v * 24)} h` : `${v.toFixed(1)} days`;
  return num(v, 0);
}

function Factors({ factors, m }: { factors: FactorRow[]; m: MatchSummary }) {
  return (
    <div>
      <div className="mb-2 grid grid-cols-[1fr_auto_1fr] gap-3 text-xs font-medium text-text-3">
        <span className="truncate">{displayName(m.player_a.name)}</span>
        <span />
        <span className="truncate text-right">{displayName(m.player_b.name)}</span>
      </div>
      <ul className="divide-y divide-border">
        {factors.map((f) => {
          const meta = FACTOR_LABELS[f.key] ?? { label: f.label, help: "" };
          return (
            <li key={f.key} className="grid grid-cols-[1fr_auto_1fr] items-center gap-3 py-2.5">
              <span className={cn("tabular inline-flex items-center gap-1.5 text-sm", f.favours === "A" ? "font-semibold text-text" : "text-text-2")}>
                {f.favours === "A" && <Check className="h-3.5 w-3.5 text-good" aria-label="favours" />}
                {formatFactor(f.value_a, f.format)}
              </span>
              <span className="inline-flex items-center gap-1 text-center text-xs text-text-3" title={meta.help}>
                {meta.label}
                {meta.help && <Info className="h-3 w-3" aria-label={meta.help} />}
              </span>
              <span className={cn("tabular inline-flex items-center justify-end gap-1.5 text-sm", f.favours === "B" ? "font-semibold text-text" : "text-text-2")}>
                {formatFactor(f.value_b, f.format)}
                {f.favours === "B" && <Check className="h-3.5 w-3.5 text-good" aria-label="favours" />}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function HeadToHead({ data }: { data: MatchDetail }) {
  return (
    <Card>
      <CardHeader title="Head-to-head" description="Their earlier meetings." />
      <CardBody>
        {data.head_to_head.length === 0 ? (
          <p className="text-sm text-text-2">These two haven&apos;t met before in SpinEdge&apos;s records.</p>
        ) : (
          <ul className="divide-y divide-border text-sm">
            {data.head_to_head.map((h) => (
              <li key={h.id} className="flex items-center justify-between gap-3 py-2.5">
                <Link href={`/matches/${h.id}`} className="text-text-2 hover:text-text hover:underline">
                  {dateOnly(h.start_time)}
                </Link>
                <span className="text-text">
                  {h.winner_name ? displayName(h.winner_name) : "–"} won{" "}
                  <span className="tabular text-text-2">{h.score}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}

export function MatchSkeleton() {
  return (
    <div className="space-y-5" aria-busy>
      <Skeleton className="h-5 w-24" />
      <Skeleton className="h-52 w-full rounded-2xl" />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="space-y-5">
          <Skeleton className="h-48 w-full rounded-2xl" />
          <Skeleton className="h-72 w-full rounded-2xl" />
        </div>
        <Skeleton className="h-96 w-full rounded-2xl" />
      </div>
    </div>
  );
}
