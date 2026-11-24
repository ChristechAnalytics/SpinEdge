"use client";

import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { Search, Star } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { FollowButton } from "@/components/follow-button";
import { Avatar, Button, Card, EmptyState, ErrorState, PageHeader, Segmented, Skeleton, inputClass } from "@/components/ui";
import { api, type PlayerFilters, type PlayerRow } from "@/lib/api";
import { dayLabel, displayName, num, pct, timeOnly } from "@/lib/format";
import { useFanState } from "@/lib/hooks";
import { cn } from "@/lib/utils";

type Sort = NonNullable<PlayerFilters["sort"]>;
type Scope = "ranked" | "all" | "following";
const PAGE = 50;

export function FormDots({ form, className }: { form: boolean[]; className?: string }) {
  if (form.length === 0) return <span className="text-xs text-text-3">No results yet</span>;
  return (
    <span
      className={cn("inline-flex gap-1", className)}
      aria-label={`Last ${form.length}: ${form.map((w) => (w ? "won" : "lost")).join(", ")}`}
    >
      {form.map((won, i) => (
        <span
          key={i}
          className={cn(
            "flex h-5 w-5 items-center justify-center rounded text-[10px] font-semibold",
            won ? "bg-good/20 text-good-text" : "bg-critical/15 text-critical",
          )}
        >
          {won ? "W" : "L"}
        </span>
      ))}
    </span>
  );
}

export function PlayersList() {
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<Sort>("rating");
  const [scope, setScope] = useState<Scope>("ranked");
  const deferred = useDeferredValue(search.trim());
  const { fan, now } = useFanState();
  const followIds = fan.following.map((p) => p.id);

  const filters: PlayerFilters = {
    search: deferred || undefined,
    sort,
    ranked_only: scope === "ranked",
    ids: scope === "following" ? followIds : undefined,
  };
  const noFollows = scope === "following" && followIds.length === 0;
  const list = useInfiniteQuery({
    queryKey: ["players", "list", filters],
    enabled: !noFollows && (scope !== "following" || fan.ready),
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.players({ ...filters, limit: PAGE, offset: pageParam }),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
    placeholderData: keepPreviousData,
  });
  const first = list.data?.pages[0];
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Players"
        description="Ranked by rating, which every player earns from their results. Follow the ones you care about."
      />

      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="Which players"
          value={scope}
          onChange={setScope}
          options={[
            { value: "ranked", label: "Ranked" },
            { value: "all", label: "All" },
            { value: "following", label: "Following", count: fan.following.length },
          ]}
        />
        <div className="relative min-w-0 flex-1 sm:max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-text-3" aria-hidden />
          <input
            type="search"
            placeholder="Search players"
            aria-label="Search players"
            className={inputClass("w-full pl-9")}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select aria-label="Sort by" className={inputClass()} value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
          <option value="rating">Highest rated</option>
          <option value="win_rate">Best win rate</option>
          <option value="matches">Most matches</option>
          <option value="name">Name</option>
        </select>
      </div>

      {noFollows ? (
        <Card>
          <EmptyState title="You're not following anyone yet" icon={<Star className="h-7 w-7 text-text-3" aria-hidden />}>
            Tap the star next to any player to follow them. Their matches will show up first on your home page.
          </EmptyState>
        </Card>
      ) : list.error ? (
        <Card>
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        </Card>
      ) : list.isPending ? (
        <Card className="divide-y divide-border">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="p-4">
              <Skeleton className="h-10 w-full" />
            </div>
          ))}
        </Card>
      ) : items.length === 0 ? (
        <Card>
          <EmptyState
            title={deferred ? "No players found" : scope === "ranked" ? "No ranked players yet" : "No players yet"}
            action={
              scope === "ranked" ? (
                <Button size="sm" onClick={() => setScope("all")}>
                  Show all players
                </Button>
              ) : undefined
            }
          >
            {deferred
              ? `Nobody matches “${deferred}”.`
              : scope === "ranked"
                ? "Players get a ranking after 5 results. Until then you can still browse and follow everyone."
                : "Players appear once their matches are added."}
          </EmptyState>
        </Card>
      ) : (
        <>
          <Card className={cn("overflow-hidden", list.isPlaceholderData && "opacity-60")}>
            <div className="hidden grid-cols-[3rem_minmax(0,1fr)_6rem_7rem_8rem_minmax(0,11rem)_2.5rem] gap-3 border-b border-border px-4 py-2 text-xs font-medium uppercase tracking-wide text-text-3 lg:grid">
              <span className="text-center">Rank</span>
              <span>Player</span>
              <span className="text-right">Rating</span>
              <span className="text-right">Won–lost</span>
              <span>Form</span>
              <span>Next match</span>
              <span />
            </div>
            <ul className="divide-y divide-border">
              {items.map((p) => (
                <PlayerItem key={p.id} p={p} now={now} />
              ))}
            </ul>
          </Card>
          <div className="flex flex-col items-center gap-2">
            <p className="tabular text-sm text-text-3">
              Showing {items.length} of {first?.total.toLocaleString()}
              {scope === "ranked" && first && ` ranked players (5+ results)`}
            </p>
            {list.hasNextPage && (
              <Button variant="outline" onClick={() => list.fetchNextPage()} disabled={list.isFetchingNextPage}>
                {list.isFetchingNextPage ? "Loading…" : "Load more"}
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function PlayerItem({ p, now }: { p: PlayerRow; now: string | undefined }) {
  return (
    <li className="grid grid-cols-[2rem_minmax(0,1fr)_auto] items-center gap-3 px-4 py-3 hover:bg-surface-2/50 lg:grid-cols-[3rem_minmax(0,1fr)_6rem_7rem_8rem_minmax(0,11rem)_2.5rem]">
      <span className="tabular text-center text-sm font-medium text-text-3">{p.rank ?? "–"}</span>
      <div className="flex min-w-0 items-center gap-3">
        <Avatar id={p.id} name={p.name} />
        <div className="min-w-0">
          <Link href={`/players/${p.id}`} className="block truncate font-medium text-text hover:underline">
            {displayName(p.name)}
          </Link>
          <p className="tabular truncate text-xs text-text-3 lg:hidden">
            {num(p.elo)} · {p.wins}–{p.losses}
            {p.win_rate !== null && ` (${pct(p.win_rate)})`}
          </p>
          <p className="hidden truncate text-xs text-text-3 lg:block">{p.competition}</p>
        </div>
      </div>
      <span className="tabular hidden text-right font-medium text-text lg:block">{num(p.elo)}</span>
      <span className="tabular hidden text-right text-text-2 lg:block">
        {p.wins}–{p.losses}
        {p.win_rate !== null && <span className="ml-1 text-xs text-text-3">{pct(p.win_rate)}</span>}
      </span>
      <span className="hidden lg:block">
        <FormDots form={p.form} />
      </span>
      <span className="hidden min-w-0 truncate text-sm lg:block">
        {p.next_match_id !== null && p.next_match_time && now ? (
          <Link href={`/matches/${p.next_match_id}`} className="text-accent hover:underline">
            {dayLabel(p.next_match_time, now)}, {timeOnly(p.next_match_time)}
          </Link>
        ) : (
          <span className="text-text-3">–</span>
        )}
      </span>
      <FollowButton player={p} size="sm" />
    </li>
  );
}
