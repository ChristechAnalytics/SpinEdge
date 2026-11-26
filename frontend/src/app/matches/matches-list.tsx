"use client";

import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Search, Star, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useDeferredValue, useState } from "react";

import { MatchCard, MatchCardSkeleton } from "@/components/match-card";
import { Button, Card, EmptyState, ErrorState, LinkButton, PageHeader, Segmented, inputClass } from "@/components/ui";
import { api, type MatchFilters, type MatchSummary } from "@/lib/api";
import { dayLabel } from "@/lib/format";
import { useFanState } from "@/lib/hooks";
import { cn } from "@/lib/utils";

type View = "value" | "upcoming" | "pending" | "completed";
const PAGE = 24;

function groupByDay(items: MatchSummary[], now: string) {
  const groups: { label: string; items: MatchSummary[] }[] = [];
  for (const m of items) {
    const label = dayLabel(m.start_time, now);
    const last = groups.at(-1);
    if (last && last.label === label) last.items.push(m);
    else groups.push({ label, items: [m] });
  }
  return groups;
}

export function MatchesList() {
  const params = useSearchParams();
  const v = params.get("view");
  const initial: View = v === "results" ? "completed" : v === "pending" ? "pending" : v === "value" ? "value" : "upcoming";
  const [view, setView] = useState<View>(initial);
  const [search, setSearch] = useState("");
  const [competition, setCompetition] = useState("");
  const [followingOnly, setFollowingOnly] = useState(false);
  const deferredSearch = useDeferredValue(search.trim());
  const { fan, now } = useFanState();

  const followIds = fan.following.map((p) => p.id);
  const filters: MatchFilters = {
    status: view === "value" ? "upcoming" : view,
    value_only: view === "value" || undefined,
    search: deferredSearch || undefined,
    competition: competition || undefined,
    player_ids: followingOnly ? followIds : undefined,
  };
  const noFollows = followingOnly && followIds.length === 0;

  const list = useInfiniteQuery({
    queryKey: ["matches", "list", filters],
    enabled: !noFollows,
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.matches({ ...filters, limit: PAGE, offset: pageParam }),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
    placeholderData: keepPreviousData,
  });
  const pendingCount = useQuery({
    queryKey: ["matches", "pending-count"],
    queryFn: () => api.matches({ status: "pending", limit: 1 }),
  });

  const first = list.data?.pages[0];
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const tabs: { value: View; label: string; count?: number }[] = [
    { value: "value", label: "Value" },
    { value: "upcoming", label: "Upcoming" },
    ...((pendingCount.data?.total ?? 0) > 0 || view === "pending"
      ? [{ value: "pending" as View, label: "Result pending", count: pendingCount.data?.total }]
      : []),
    { value: "completed", label: "Results" },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Matches"
        description={
          view === "value"
            ? "Upcoming matches where SpinEdge rates a player 3+ points above the market and the best price has a positive expected return. Best first."
            : view === "upcoming"
            ? "Every upcoming match with the best prices, SpinEdge's chance and the market's. Track a side to log it."
            : view === "pending"
              ? "These matches have started. Results arrive as soon as they're in."
              : "Final scores, and whether SpinEdge and you called them."
        }
      />

      <div className="space-y-3">
        <Segmented label="Which matches" value={view} options={tabs} onChange={setView} />
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-0 flex-1 sm:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-text-3" aria-hidden />
            <input
              type="search"
              placeholder="Search a player"
              aria-label="Search a player"
              className={inputClass("w-full pl-9")}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          {first && first.competitions.length > 1 && (
            <select
              aria-label="League"
              className={inputClass()}
              value={competition}
              onChange={(e) => setCompetition(e.target.value)}
            >
              <option value="">All leagues</option>
              {first.competitions.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            aria-pressed={followingOnly}
            onClick={() => setFollowingOnly((v) => !v)}
            className={cn(
              "inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-lg border px-3 text-sm transition-colors",
              followingOnly ? "border-accent bg-accent/10 text-accent" : "border-border bg-surface text-text-2 hover:text-text",
            )}
          >
            <Star className={cn("h-4 w-4", followingOnly && "fill-current")} aria-hidden />
            Following only
          </button>
          {(search || competition || followingOnly) && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setSearch("");
                setCompetition("");
                setFollowingOnly(false);
              }}
            >
              <X className="h-4 w-4" aria-hidden /> Clear
            </Button>
          )}
        </div>
      </div>

      {noFollows ? (
        <Card>
          <EmptyState
            title="You're not following anyone yet"
            icon={<Star className="h-7 w-7 text-text-3" aria-hidden />}
            action={
              <LinkButton href="/players" size="sm">
                Find players to follow
              </LinkButton>
            }
          >
            Follow players to filter matches down to the ones you care about.
          </EmptyState>
        </Card>
      ) : list.error ? (
        <Card>
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        </Card>
      ) : list.isPending || !now ? (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <MatchCardSkeleton key={i} />
          ))}
        </div>
      ) : items.length === 0 ? (
        <Card>
          <EmptyState title={search || competition || followingOnly ? "No matches match your filters" : "Nothing here yet"}>
            {search || competition || followingOnly
              ? "Try another name, or clear the filters."
              : view === "value"
                ? "No value spots right now: current prices are close to SpinEdge's chances. Most prices are fair; that's normal."
                : view === "upcoming"
                ? "No upcoming matches right now. New fixtures appear as they're scheduled."
                : "No matches in this list yet."}
          </EmptyState>
        </Card>
      ) : (
        <div className={cn("space-y-8", list.isPlaceholderData && "opacity-60 transition-opacity")}>
          {(view === "value" ? [{ label: "Best expected return first", items }] : groupByDay(items, now)).map((g) => (
            <section key={g.label + g.items[0].id} aria-label={g.label}>
              <h2 className="mb-3 text-sm font-semibold text-text-2">
                {g.label} <span className="font-normal text-text-3">· {g.items.length}</span>
              </h2>
              <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                {g.items.map((m) => (
                  <MatchCard key={m.id} m={m} now={now} />
                ))}
              </div>
            </section>
          ))}
          <div className="flex flex-col items-center gap-2">
            <p className="tabular text-sm text-text-3">
              Showing {items.length} of {first?.total.toLocaleString()}
            </p>
            {list.hasNextPage && (
              <Button variant="outline" onClick={() => list.fetchNextPage()} disabled={list.isFetchingNextPage}>
                {list.isFetchingNextPage ? "Loading…" : "Load more"}
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
