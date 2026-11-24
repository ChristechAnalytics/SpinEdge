"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Check } from "lucide-react";
import Link from "next/link";

import { AnalystPanel } from "@/components/analyst-panel";
import { OddsChart } from "@/components/charts";
import { EdgeLabel } from "@/components/match-bits";
import { Badge, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton, Table, Td, Th } from "@/components/ui";
import { api, type FactorRow, type MatchDetail } from "@/lib/api";
import { dateOnly, dateTime, num, pct } from "@/lib/format";
import { cn } from "@/lib/utils";

export function MatchDetailView({ id }: { id: number }) {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ["match", id], queryFn: () => api.match(id) });

  if (error) {
    return (
      <Card>
        <ErrorState error={error} onRetry={() => refetch()} />
      </Card>
    );
  }
  if (isPending) return <MatchSkeleton />;

  const { match: m, prediction: p } = data;
  return (
    <div className="space-y-5">
      <Link href="/" className="inline-flex items-center gap-1 text-sm text-text-2 hover:text-text">
        <ArrowLeft className="h-4 w-4" aria-hidden /> All matches
      </Link>

      <MatchHeader data={data} />

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="min-w-0 space-y-5">
          <Card>
            <CardHeader
              title="Probability breakdown"
              description={`Chance that ${m.player_a.name} wins. The model's number is the one SpinEdge shows.`}
              action={<EdgeLabel edge={p.edge_a} />}
            />
            <CardBody className="space-y-3">
              <ProbRow label="SpinEdge model" color="var(--series-1)" p={p.model_prob_a} strong />
              <ProbRow label="Market, latest (margin-free)" color="var(--series-2)" p={p.market_latest_prob_a} />
              <ProbRow label="Market, opening (margin-free)" color="var(--series-4)" p={p.market_open_prob_a} />
              <ProbRow label="Elo rating only" color="var(--series-3)" p={p.elo_prob_a} />
              {p.model_prob_a === null && (
                <p className="text-xs text-text-3">
                  No model prediction: this match is outside the backtest&apos;s test periods.
                </p>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Odds movement"
              description={`Each bookmaker's margin-free chance for ${m.player_a.name}, before the start.`}
            />
            <CardBody>
              {data.odds.length === 0 ? (
                <EmptyState title="No odds for this match">This dataset has no bookmaker prices for it.</EmptyState>
              ) : (
                <OddsChart odds={data.odds} modelProb={p.model_prob_a} start={m.start_time} />
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Pre-match factors" description="Everything known before the match started. ✓ marks the side each factor favours." />
            <CardBody className="px-0 pb-2">
              <FactorsTable factors={data.factors} nameA={m.player_a.name} nameB={m.player_b.name} />
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Head-to-head" description="Earlier meetings in the data." />
            <CardBody>
              {data.head_to_head.length === 0 ? (
                <EmptyState title="No previous meetings" />
              ) : (
                <ul className="divide-y divide-border text-sm">
                  {data.head_to_head.map((h) => (
                    <li key={h.id} className="flex items-center justify-between gap-3 py-2">
                      <Link href={`/matches/${h.id}`} className="text-text-2 hover:text-text hover:underline">
                        {dateOnly(h.start_time)}
                      </Link>
                      <span className="text-text">
                        {h.winner_name} won <span className="tabular text-text-2">{h.score}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>
        </div>

        <div className="min-w-0 space-y-5">
          <AnalystPanel matchId={m.id} nameA={m.player_a.name} nameB={m.player_b.name} />
        </div>
      </div>
    </div>
  );
}

function MatchHeader({ data }: { data: MatchDetail }) {
  const m = data.match;
  const done = m.status === "completed";
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 p-5">
        <div className="min-w-0 flex-1">
          <p className="text-xs text-text-3">
            {m.competition} · {dateTime(m.start_time)} · best of {data.best_of}
          </p>
          <h1 className="mt-1 text-xl font-semibold text-text sm:text-2xl">
            <Link href={`/players/${m.player_a.id}`} className={cn("hover:underline", m.winner === "B" && "text-text-2")}>
              {m.player_a.name}
            </Link>
            <span className="text-text-3"> vs </span>
            <Link href={`/players/${m.player_b.id}`} className={cn("hover:underline", m.winner === "A" && "text-text-2")}>
              {m.player_b.name}
            </Link>
          </h1>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={m.status === "scheduled" ? "accent" : "neutral"} className="capitalize">
            {m.status}
          </Badge>
          {data.dataset.toLowerCase().includes("synthetic") && <Badge tone="warning">Synthetic data</Badge>}
        </div>
      </div>
      {done && (
        <div className="flex flex-wrap items-center gap-4 border-t border-border px-5 py-3 text-sm">
          <span className="text-text">
            <span className="font-semibold">{m.winner === "A" ? m.player_a.name : m.player_b.name}</span> won{" "}
            <span className="tabular">
              {m.sets_a}–{m.sets_b}
            </span>
          </span>
          {data.sets.length > 0 && (
            <span className="tabular text-text-2">
              {data.sets.map((s) => `${s.points_a}–${s.points_b}`).join(", ")}
            </span>
          )}
        </div>
      )}
    </Card>
  );
}

function ProbRow({ label, color, p, strong = false }: { label: string; color: string; p: number | null; strong?: boolean }) {
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
        <span className={cn(strong ? "font-medium text-text" : "text-text-2")}>{label}</span>
        <span className={cn("tabular", strong ? "text-lg font-semibold text-text" : "text-text-2")}>{pct(p)}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-surface-2">
        {p !== null && <div className="h-full rounded-full" style={{ width: `${p * 100}%`, background: color }} />}
      </div>
    </div>
  );
}

function formatFactor(v: number | null, format: FactorRow["format"]): string {
  if (v === null) return "–";
  if (format === "pct") return pct(v, 0);
  if (format === "rating") return num(v, 0);
  if (format === "days") return v < 1 ? `${Math.round(v * 24 * 60)} min` : `${v.toFixed(1)} d`;
  return num(v, 0);
}

function FactorsTable({ factors, nameA, nameB }: { factors: FactorRow[]; nameA: string; nameB: string }) {
  return (
    <Table>
      <thead>
        <tr>
          <Th className="w-1/3 text-right">{nameA}</Th>
          <Th className="text-center">Factor</Th>
          <Th className="w-1/3">{nameB}</Th>
        </tr>
      </thead>
      <tbody>
        {factors.map((f) => (
          <tr key={f.key}>
            <Td className="tabular text-right">
              <span className="inline-flex items-center gap-1 text-text">
                {f.favours === "A" && <Check className="h-3.5 w-3.5 text-good" aria-label="favours" />}
                {formatFactor(f.value_a, f.format)}
              </span>
            </Td>
            <Td className="text-center text-xs text-text-2">{f.label}</Td>
            <Td className="tabular">
              <span className="inline-flex items-center gap-1 text-text">
                {formatFactor(f.value_b, f.format)}
                {f.favours === "B" && <Check className="h-3.5 w-3.5 text-good" aria-label="favours" />}
              </span>
            </Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

export function MatchSkeleton() {
  return (
    <div className="space-y-5" aria-busy>
      <Skeleton className="h-5 w-28" />
      <Skeleton className="h-24 w-full" />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="space-y-5">
          <Skeleton className="h-48 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
        <Skeleton className="h-96 w-full" />
      </div>
    </div>
  );
}
