"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Check, Info, Lock, TrendingUp, Trophy } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { AnalystPanel } from "@/components/analyst-panel";
import { OddsChart } from "@/components/charts";
import { FollowButton } from "@/components/follow-button";
import { LONG_SHOT, PickOutcome, ProbSplit, StatusChip } from "@/components/match-card";
import { Avatar, Badge, Button, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { api, type FactorRow, type MatchDetail, type MatchSummary, type OddsPoint } from "@/lib/api";
import type { Side } from "@/lib/fan-store";
import { dateOnly, dateTime, displayName, num, odds, pct, pts, signedPct } from "@/lib/format";
import { useFanState, usePickAction } from "@/lib/hooks";
import { expectedReturn } from "@/lib/scoring";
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

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_400px]">
        <div className="min-w-0 space-y-5">
          <ValueCheck m={m} revealed={revealed} onPeek={() => setPeek(true)} />
          <TrackPanel m={m} />
          <OddsCard data={data} />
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
          <AnalystPanel
            matchId={m.id}
            nameA={displayName(m.player_a.name)}
            nameB={displayName(m.player_b.name)}
            revealed={revealed}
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
        className={cn("text-lg font-semibold leading-tight hover:underline sm:text-2xl", winner === false ? "text-text-3" : "text-text")}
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

/** The heart of the page: SpinEdge's chance vs the price, for each player. */
function ValueCheck({ m, revealed, onPeek }: { m: MatchSummary; revealed: boolean; onPeek: () => void }) {
  const p = m.prob_a;
  const rating = m.prob_source === "rating";
  return (
    <Card className={cn(m.value_side && m.state === "upcoming" && "border-good/50")}>
      <CardHeader
        title="Value check"
        description="Is either price better than the real chance deserves? A bet has value when SpinEdge's chance × the odds is above 1."
        action={rating ? <Badge>Rating estimate</Badge> : p !== null ? <Badge tone="accent">Model</Badge> : undefined}
      />
      <CardBody>
        {p === null ? (
          <EmptyState title="No prediction for this match">SpinEdge doesn&apos;t have enough data on these players yet.</EmptyState>
        ) : !revealed ? (
          <div className="rounded-xl bg-surface-2 px-4 py-8 text-center">
            <p className="font-medium text-text">SpinEdge&apos;s numbers are hidden until you track a side</p>
            <p className="mt-1 text-sm text-text-2">You turned this on in settings, to test your own judgement first.</p>
            <Button variant="ghost" size="sm" className="mt-3" onClick={onPeek}>
              Show them anyway
            </Button>
          </div>
        ) : (
          <div className="animate-in space-y-4">
            <div className="grid grid-cols-2 gap-3">
              {(["A", "B"] as Side[]).map((side) => (
                <SideValue key={side} m={m} side={side} />
              ))}
            </div>
            <ProbSplit p={p} />
            <Verdict m={m} />
          </div>
        )}
      </CardBody>
    </Card>
  );
}

function SideValue({ m, side }: { m: MatchSummary; side: Side }) {
  const player = side === "A" ? m.player_a : m.player_b;
  const p = m.prob_a === null ? null : side === "A" ? m.prob_a : 1 - m.prob_a;
  const market = m.market_prob_a === null ? null : side === "A" ? m.market_prob_a : 1 - m.market_prob_a;
  const price = side === "A" ? m.odds_a : m.odds_b;
  const ev = m.prob_source === "model" ? expectedReturn(m.prob_a, side, price) : null;
  const isValue = m.value_side === side;
  return (
    <div className={cn("rounded-xl p-3 sm:p-4", isValue ? "bg-good/10 ring-1 ring-good/40" : "bg-surface-2")}>
      <p className="truncate text-sm font-medium text-text">{displayName(player.name)}</p>
      <p className={cn("tabular mt-1 text-3xl font-semibold", side === "A" ? "text-player-a" : "text-player-b")}>{pct(p)}</p>
      <p className="text-xs text-text-3">{m.prob_source === "rating" ? "rating estimate" : "SpinEdge"}</p>
      <dl className="mt-3 space-y-1 text-sm">
        <div className="flex justify-between gap-2">
          <dt className="text-text-3">Market</dt>
          <dd className="tabular text-text-2">{pct(market)}</dd>
        </div>
        <div className="flex justify-between gap-2">
          <dt className="text-text-3">Best price</dt>
          <dd className="tabular text-text-2">
            {odds(price)}
            {price && <span className="text-text-3"> ({pct(1 / price)})</span>}
          </dd>
        </div>
        <div className="flex justify-between gap-2">
          <dt className="text-text-3">Expected</dt>
          <dd className={cn("tabular font-medium", ev === null ? "text-text-3" : ev > 0 ? "text-good-text" : "text-text-2")}>
            {ev === null ? "–" : `${signedPct(ev)}`}
          </dd>
        </div>
      </dl>
      {isValue && (
        <p className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-good-text">
          <TrendingUp className="h-3.5 w-3.5" aria-hidden /> Value side
        </p>
      )}
    </div>
  );
}

function Verdict({ m }: { m: MatchSummary }) {
  if (m.prob_source === "rating") {
    return (
      <p className="flex gap-2 text-sm text-text-2">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-text-3" aria-hidden />
        This is a rating estimate while the model collects enough results, so SpinEdge doesn&apos;t flag value on it.
      </p>
    );
  }
  if (m.odds_a === null) {
    return <p className="text-sm text-text-2">No bookmaker prices for this match yet, so value can&apos;t be checked.</p>;
  }
  if (!m.value_side || m.value_ev === null) {
    const gap = m.edge_a === null ? null : Math.abs(m.edge_a);
    return (
      <p className="flex gap-2 text-sm text-text-2">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-text-3" aria-hidden />
        No value at these prices. SpinEdge and the market are {gap === null ? "close" : `${pts(gap).replace("+", "")} apart`}, which isn&apos;t
        enough to beat the bookmaker&apos;s margin.
      </p>
    );
  }
  const name = displayName(m.value_side === "A" ? m.player_a.name : m.player_b.name);
  const p = m.value_side === "A" ? (m.prob_a as number) : 1 - (m.prob_a as number);
  return (
    <div className="rounded-xl bg-good/10 p-3 text-sm text-text">
      <p className="flex items-start gap-2">
        <TrendingUp className="mt-0.5 h-4 w-4 shrink-0 text-good" aria-hidden />
        <span>
          <strong>Value on {name} at {odds(m.value_price)}.</strong> SpinEdge gives {pct(p)}; the price implies {pct(1 / (m.value_price as number))}.
          Over many bets like this, the expected return is <strong>{signedPct(m.value_ev)}</strong> per unit.
        </span>
      </p>
      {(m.value_price ?? 0) >= LONG_SHOT && (
        <p className="mt-2 flex items-start gap-1.5 text-xs text-text">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          Long shot: at prices this big, small errors in SpinEdge&apos;s chance make a large difference to the expected return.
          These flags are the least reliable.
        </p>
      )}
      <p className="mt-2 text-xs text-text-2">
        Expected, not guaranteed: this single bet can still lose. Check the analysis and risk flags before acting.
      </p>
    </div>
  );
}

function TrackPanel({ m }: { m: MatchSummary }) {
  const { fan } = useFanState();
  const track = usePickAction();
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
                  ? `You tracked ${displayName(pick.side === "A" ? m.player_a.name : m.player_b.name)}${pick.odds ? ` at ${odds(pick.odds)}` : ""}`
                  : m.state === "cancelled"
                    ? "This match was cancelled"
                    : "Tracking is closed for this match"}
              </p>
              <p className="text-sm text-text-2">
                {pick
                  ? m.state === "awaiting_result"
                    ? "Settled when the result comes in."
                    : "Here's how it went (1 unit staked)."
                  : "Bets can only be tracked before the start."}
              </p>
            </div>
          </div>
          {pick && <PickOutcome pick={pick} m={m} />}
        </CardBody>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader
        title="Track this bet"
        description="Log a side at the current best price. SpinEdge scores it in units (1 unit staked), no real money involved."
      />
      <CardBody>
        <div className="grid grid-cols-2 gap-3">
          {(["A", "B"] as Side[]).map((side) => {
            const player = side === "A" ? m.player_a : m.player_b;
            const price = side === "A" ? m.odds_a : m.odds_b;
            const selected = pick?.side === side;
            const isValue = m.value_side === side;
            return (
              <button
                key={side}
                type="button"
                disabled={!fan.ready}
                onClick={() => track(m, side)}
                aria-pressed={selected}
                className={cn(
                  "relative flex cursor-pointer flex-col items-center gap-1.5 rounded-2xl border-2 p-4 text-center transition-all disabled:opacity-50",
                  selected
                    ? "border-accent bg-accent/10"
                    : isValue
                      ? "border-good/50 bg-good/5 hover:-translate-y-0.5 hover:border-good"
                      : "border-border bg-surface hover:-translate-y-0.5 hover:border-text-3/60",
                )}
              >
                {selected && (
                  <span className="absolute right-2 top-2 flex h-6 w-6 items-center justify-center rounded-full bg-accent text-accent-fg">
                    <Check className="h-4 w-4" aria-hidden />
                  </span>
                )}
                <Avatar id={player.id} name={player.name} />
                <span className="text-sm font-semibold text-text">{displayName(player.name)}</span>
                <span className="tabular text-lg font-semibold text-text">{odds(price)}</span>
                <span className={cn("text-xs", selected ? "font-medium text-accent" : isValue ? "font-medium text-good-text" : "text-text-3")}>
                  {selected ? "Tracked" : isValue ? "Value side" : "Track"}
                </span>
              </button>
            );
          })}
        </div>
        {pick && <p className="mt-3 text-xs text-text-3">Change your side any time before the start; the price updates to the current best.</p>}
      </CardBody>
    </Card>
  );
}

function latestPerBook(points: OddsPoint[]) {
  const latest = new Map<string, OddsPoint>();
  for (const o of points) {
    const prev = latest.get(o.bookmaker);
    if (!prev || o.captured_at > prev.captured_at) latest.set(o.bookmaker, o);
  }
  return [...latest.values()].sort((a, b) => a.bookmaker.localeCompare(b.bookmaker));
}

function OddsCard({ data }: { data: MatchDetail }) {
  const m = data.match;
  const books = latestPerBook(data.odds);
  const opening = data.prediction.market_open_prob_a;
  const latest = data.prediction.market_latest_prob_a;
  const move = opening !== null && latest !== null ? latest - opening : null;
  const bigMove = move !== null && Math.abs(move) >= 0.08;
  return (
    <Card>
      <CardHeader
        title="Odds and line movement"
        description={`Prices before the start. Market chances have the bookmaker's margin removed.`}
        action={
          move !== null ? (
            <Badge tone={bigMove ? "warning" : "neutral"}>
              {bigMove && <AlertTriangle className="h-3 w-3" aria-hidden />}
              {displayName(m.player_a.name).split(" ").at(-1)} {pts(move)} since opening
            </Badge>
          ) : undefined
        }
      />
      <CardBody className="space-y-5">
        {books.length === 0 ? (
          <EmptyState title="No odds for this match">No bookmaker prices have been collected for it yet.</EmptyState>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-wide text-text-3">
                    <th className="py-1.5 pr-3 font-medium">Bookmaker</th>
                    <th className="px-3 py-1.5 text-right font-medium">{displayName(m.player_a.name).split(" ").at(-1)}</th>
                    <th className="px-3 py-1.5 text-right font-medium">{displayName(m.player_b.name).split(" ").at(-1)}</th>
                    <th className="px-3 py-1.5 text-right font-medium">Margin</th>
                    <th className="py-1.5 pl-3 text-right font-medium">Updated</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {books.map((b) => {
                    const margin = 1 / b.odds_a + 1 / b.odds_b - 1;
                    return (
                      <tr key={b.bookmaker}>
                        <td className="py-2 pr-3 text-text">{b.bookmaker}</td>
                        <td className={cn("tabular px-3 py-2 text-right", b.odds_a === m.odds_a ? "font-semibold text-text" : "text-text-2")}>
                          {odds(b.odds_a)}
                        </td>
                        <td className={cn("tabular px-3 py-2 text-right", b.odds_b === m.odds_b ? "font-semibold text-text" : "text-text-2")}>
                          {odds(b.odds_b)}
                        </td>
                        <td className="tabular px-3 py-2 text-right text-text-3">{pct(margin, 1)}</td>
                        <td className="tabular py-2 pl-3 text-right text-xs text-text-3">{dateTime(b.captured_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-text-3">Bold: best price for each player.</p>
            </div>
            {data.odds.length > 1 && <OddsChart odds={data.odds} modelProb={m.prob_source === "model" ? m.prob_a : null} start={m.start_time} />}
            {bigMove && (
              <p className="flex gap-2 rounded-xl bg-warning/15 p-3 text-sm text-text">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
                The market moved {pts(move).replace("+", "")} before the start. Big moves can reflect information SpinEdge doesn&apos;t
                have, or worse. Treat this match with extra caution.
              </p>
            )}
          </>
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
                  {h.winner_name ? displayName(h.winner_name) : "–"} won <span className="tabular text-text-2">{h.score}</span>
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
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_400px]">
        <div className="space-y-5">
          <Skeleton className="h-56 w-full rounded-2xl" />
          <Skeleton className="h-72 w-full rounded-2xl" />
        </div>
        <Skeleton className="h-96 w-full rounded-2xl" />
      </div>
    </div>
  );
}
