"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";

import { RatingChart } from "@/components/charts";
import { FollowButton } from "@/components/follow-button";
import { MatchCard } from "@/components/match-card";
import { Avatar, Badge, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton, Stat } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, displayName, num, pct } from "@/lib/format";
import { useFanState } from "@/lib/hooks";
import { cn } from "@/lib/utils";

export function PlayerProfileView({ id }: { id: number }) {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ["player", id], queryFn: () => api.player(id) });
  const { now } = useFanState();

  if (error) {
    return (
      <Card>
        <ErrorState error={error} onRetry={() => refetch()} />
      </Card>
    );
  }
  if (isPending) return <PlayerSkeleton />;

  const first = data.rating_history[0]?.elo;
  const change = first === undefined ? null : data.elo - first;

  return (
    <div className="space-y-6">
      <Link href="/players" className="inline-flex items-center gap-1 text-sm text-text-2 hover:text-text">
        <ArrowLeft className="h-4 w-4" aria-hidden /> Players
      </Link>

      <Card className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center gap-4">
          <Avatar id={data.player.id} name={data.player.name} size="xl" />
          <div className="min-w-0 flex-1">
            <h1 className="text-2xl font-semibold tracking-tight text-text sm:text-3xl">{displayName(data.player.name)}</h1>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-text-2">
              {data.rank !== null ? (
                <Badge tone="accent">
                  Ranked #{data.rank} of {data.ranked_players}
                </Badge>
              ) : (
                <Badge>Unranked: fewer than 5 results</Badge>
              )}
              {data.competition && <span className="text-text-3">{data.competition}</span>}
            </div>
          </div>
          <FollowButton player={data.player} />
        </div>
      </Card>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat
          label="Rating"
          value={num(data.elo)}
          hint={change === null ? "Starts at 1,500" : `${change >= 0 ? "+" : ""}${num(change)} since first match`}
        />
        <Stat label="Won–lost" value={`${data.wins}–${data.losses}`} hint={`${data.matches_played} matches`} />
        <Stat label="Win rate" value={pct(data.win_rate)} />
        <Stat label="Sets won" value={pct(data.set_win_pct)} />
      </div>

      {data.upcoming.length > 0 && now && (
        <section>
          <h2 className="mb-3 text-lg font-semibold text-text">Next matches</h2>
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {data.upcoming.map((m) => (
              <MatchCard key={m.id} m={m} now={now} />
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader title="Rating over time" description="Goes up with wins, down with losses; more for beating stronger players." />
          <CardBody>
            {data.rating_history.length < 2 ? (
              <EmptyState title="Not enough matches for a chart yet" />
            ) : (
              <RatingChart history={data.rating_history} />
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Recent form" description="Last 10 results, oldest first." />
          <CardBody className="space-y-4">
            {data.form_last10.length === 0 ? (
              <p className="text-sm text-text-3">No results yet.</p>
            ) : (
              <>
                <div className="flex flex-wrap gap-1.5">
                  {data.form_last10.map((won, i) => (
                    <span
                      key={i}
                      className={cn(
                        "flex h-8 w-8 items-center justify-center rounded-lg text-xs font-semibold",
                        won ? "bg-good/20 text-good-text" : "bg-critical/15 text-critical",
                      )}
                      title={won ? "Won" : "Lost"}
                    >
                      {won ? "W" : "L"}
                    </span>
                  ))}
                </div>
                <p className="tabular text-sm text-text-2">
                  {data.form_last10.filter(Boolean).length} wins in the last {data.form_last10.length}.
                </p>
              </>
            )}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Recent matches" />
        <CardBody className="pt-2">
          {data.recent_matches.length === 0 ? (
            <p className="text-sm text-text-3">No matches played yet.</p>
          ) : (
            <ul className="divide-y divide-border">
              {data.recent_matches.map((m) => (
                <li key={m.id} className="flex items-center gap-3 py-3">
                  <span
                    className={cn(
                      "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-xs font-semibold",
                      m.won === null ? "bg-surface-2 text-text-3" : m.won ? "bg-good/20 text-good-text" : "bg-critical/15 text-critical",
                    )}
                    aria-label={m.won === null ? "No result" : m.won ? "Won" : "Lost"}
                  >
                    {m.won === null ? "–" : m.won ? "W" : "L"}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm text-text">
                      vs{" "}
                      <Link href={`/players/${m.opponent.id}`} className="font-medium hover:underline">
                        {displayName(m.opponent.name)}
                      </Link>
                    </p>
                    <Link href={`/matches/${m.id}`} className="text-xs text-text-3 hover:underline">
                      {dateTime(m.start_time)}
                    </Link>
                  </div>
                  <span className="tabular text-sm text-text-2">
                    {m.score ?? (m.status === "cancelled" ? "Cancelled" : m.won === null ? "Result pending" : "")}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

export function PlayerSkeleton() {
  return (
    <div className="space-y-6" aria-busy>
      <Skeleton className="h-5 w-20" />
      <Skeleton className="h-28 w-full rounded-2xl" />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-20 rounded-xl" />
        ))}
      </div>
      <Skeleton className="h-72 w-full rounded-2xl" />
    </div>
  );
}
