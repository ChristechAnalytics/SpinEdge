"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { EdgeLabel, ProbBar, ResultBadge } from "@/components/match-bits";
import { Badge, Button, Card, EmptyState, ErrorState, Skeleton, Table, Td, Th, selectClass } from "@/components/ui";
import { api, type MatchFilters } from "@/lib/api";
import { EDGE_HIGHLIGHT, dateOnly, pct, timeOnly } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAGE = 25;

type View = "upcoming" | "completed";

export function MatchesDashboard() {
  const [view, setView] = useState<View>("upcoming");
  const [competition, setCompetition] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [search, setSearch] = useState("");
  const [valueOnly, setValueOnly] = useState(false);
  const [page, setPage] = useState(0);

  const filters: MatchFilters = {
    status: view,
    competition: competition || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    search: search.trim() || undefined,
    with_prediction: view === "completed" ? true : undefined,
    limit: PAGE,
    offset: page * PAGE,
  };
  const { data, error, isPending, isFetching, refetch } = useQuery({
    queryKey: ["matches", filters],
    queryFn: () => api.matches(filters),
    placeholderData: keepPreviousData,
  });

  const reset = (fn: () => void) => {
    fn();
    setPage(0);
  };
  const items = (data?.items ?? []).filter(
    (m) => !valueOnly || (m.edge_a !== null && Math.abs(m.edge_a) >= EDGE_HIGHLIGHT),
  );
  const pages = data ? Math.ceil(data.total / PAGE) : 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-text">Matches</h1>
          <p className="mt-1 text-sm text-text-2">
            Model probability vs the margin-free market. Edges of {Math.round(EDGE_HIGHLIGHT * 100)}+ points are highlighted.
          </p>
        </div>
        {data && <Badge tone={data.dataset.toLowerCase().includes("synthetic") ? "warning" : "neutral"}>{data.dataset}</Badge>}
      </div>

      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-border p-3">
          <div className="flex rounded-md border border-border p-0.5" role="tablist" aria-label="Which matches">
            {(["upcoming", "completed"] as View[]).map((v) => (
              <button
                key={v}
                role="tab"
                aria-selected={view === v}
                onClick={() => reset(() => setView(v))}
                className={cn(
                  "cursor-pointer rounded px-3 py-1 text-sm capitalize",
                  view === v ? "bg-surface-2 text-text" : "text-text-2 hover:text-text",
                )}
              >
                {v === "completed" ? "Results" : "Upcoming"}
              </button>
            ))}
          </div>
          <select
            aria-label="League"
            className={selectClass()}
            value={competition}
            onChange={(e) => reset(() => setCompetition(e.target.value))}
          >
            <option value="">All leagues</option>
            {data?.competitions.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-1 text-xs text-text-3">
            From
            <input type="date" className={selectClass("w-36")} value={dateFrom} onChange={(e) => reset(() => setDateFrom(e.target.value))} />
          </label>
          <label className="flex items-center gap-1 text-xs text-text-3">
            To
            <input type="date" className={selectClass("w-36")} value={dateTo} onChange={(e) => reset(() => setDateTo(e.target.value))} />
          </label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-text-3" aria-hidden />
            <input
              type="search"
              placeholder="Player"
              aria-label="Search player"
              className={selectClass("w-40 pl-8")}
              value={search}
              onChange={(e) => reset(() => setSearch(e.target.value))}
            />
          </div>
          <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm text-text-2">
            <input type="checkbox" checked={valueOnly} onChange={(e) => setValueOnly(e.target.checked)} className="accent-[var(--accent)]" />
            Value only (this page)
          </label>
        </div>

        {error ? (
          <ErrorState error={error} onRetry={() => refetch()} />
        ) : isPending ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <Skeleton key={i} className="h-11 w-full" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState title="No matches found">
            {view === "upcoming" ? "No scheduled matches match these filters." : "No results match these filters."} Try widening the dates or clearing the search.
          </EmptyState>
        ) : (
          <Table className={cn(isFetching && "opacity-70")}>
            <thead>
              <tr>
                <Th>When</Th>
                <Th>Match</Th>
                <Th className="text-right">Model</Th>
                <Th className="text-right">Market</Th>
                <Th className="text-right">Edge (pts)</Th>
                {view === "completed" && <Th className="text-right">Result</Th>}
              </tr>
            </thead>
            <tbody>
              {items.map((m) => (
                <tr key={m.id} className="hover:bg-surface-2/60">
                  <Td className="whitespace-nowrap">
                    <div className="tabular text-text">{timeOnly(m.start_time)}</div>
                    <div className="text-xs text-text-3">{dateOnly(m.start_time)}</div>
                  </Td>
                  <Td className="min-w-56">
                    <Link href={`/matches/${m.id}`} className="block hover:underline">
                      <span className={cn("text-text", m.winner === "A" && "font-semibold")}>{m.player_a.name}</span>
                      <span className="text-text-3"> vs </span>
                      <span className={cn("text-text", m.winner === "B" && "font-semibold")}>{m.player_b.name}</span>
                    </Link>
                    <div className="mt-1 flex items-center gap-2">
                      <ProbBar p={m.model_prob_a} className="w-32" />
                      <span className="text-xs text-text-3">{m.competition}</span>
                    </div>
                  </Td>
                  <Td className="tabular text-right text-text">{pct(m.model_prob_a)}</Td>
                  <Td className="tabular text-right text-text-2">{pct(m.market_prob_a)}</Td>
                  <Td className="text-right">
                    <EdgeLabel edge={m.edge_a} compact />
                  </Td>
                  {view === "completed" && (
                    <Td className="text-right">
                      <ResultBadge winner={m.winner} setsA={m.sets_a} setsB={m.sets_b} />
                    </Td>
                  )}
                </tr>
              ))}
            </tbody>
          </Table>
        )}

        {data && pages > 1 && (
          <div className="flex items-center justify-between border-t border-border p-3 text-sm text-text-2">
            <span className="tabular">
              Page {page + 1} of {pages} · {data.total.toLocaleString()} matches
            </span>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                Previous
              </Button>
              <Button variant="outline" size="sm" disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)}>
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>
      <p className="text-xs text-text-3">
        Probabilities are for the first-named player. Model = out-of-sample walk-forward prediction; market = average of
        bookmakers&apos; latest pre-match odds with the margin removed.
      </p>
    </div>
  );
}
