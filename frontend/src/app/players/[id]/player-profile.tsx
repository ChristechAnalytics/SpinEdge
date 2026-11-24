"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { RatingChart } from "@/components/charts";
import { Badge, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton, Stat, Table, Td, Th } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, num, pct } from "@/lib/format";
import { cn } from "@/lib/utils";

export function PlayerProfileView({ id }: { id: number }) {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ["player", id], queryFn: () => api.player(id) });

  if (error) {
    return (
      <Card>
        <ErrorState error={error} onRetry={() => refetch()} />
      </Card>
    );
  }
  if (isPending) return <PlayerSkeleton />;

  return (
    <div className="space-y-5">
      <div>
        <p className="text-xs text-text-3">Player</p>
        <h1 className="text-2xl font-semibold text-text">{data.player.name}</h1>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Elo rating" value={num(data.elo, 0)} hint="Start: 1,500" />
        <Stat label="Record" value={`${data.wins}–${data.losses}`} hint={`${data.matches_played} completed matches`} />
        <Stat label="Win rate" value={pct(data.win_rate, 0)} />
        <Stat label="Sets won" value={pct(data.set_win_pct, 0)} />
      </div>

      <Card>
        <CardHeader title="Recent form" description="Last 10 completed matches, oldest to newest." />
        <CardBody>
          {data.form_last10.length === 0 ? (
            <p className="text-sm text-text-3">No completed matches yet.</p>
          ) : (
            <div className="flex gap-1.5">
              {data.form_last10.map((won, i) => (
                <span
                  key={i}
                  className={cn(
                    "flex h-7 w-7 items-center justify-center rounded text-xs font-semibold",
                    won ? "bg-good/20 text-good-text" : "bg-critical/15 text-critical",
                  )}
                  title={won ? "Won" : "Lost"}
                >
                  {won ? "W" : "L"}
                </span>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Elo rating over time" description="Rating before each match. The dashed line is the 1,500 starting rating." />
        <CardBody>
          {data.rating_history.length < 2 ? (
            <EmptyState title="Not enough matches for a chart yet" />
          ) : (
            <RatingChart history={data.rating_history} />
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Recent matches" />
        <CardBody className="px-0 pb-2">
          <Table>
            <thead>
              <tr>
                <Th>When</Th>
                <Th>Opponent</Th>
                <Th className="text-right">Result</Th>
              </tr>
            </thead>
            <tbody>
              {data.recent_matches.map((m) => (
                <tr key={m.id} className="hover:bg-surface-2/60">
                  <Td className="whitespace-nowrap text-text-2">
                    <Link href={`/matches/${m.id}`} className="hover:underline">
                      {dateTime(m.start_time)}
                    </Link>
                  </Td>
                  <Td>
                    <Link href={`/players/${m.opponent.id}`} className="text-text hover:underline">
                      {m.opponent.name}
                    </Link>
                  </Td>
                  <Td className="text-right">
                    {m.won === null ? (
                      <Badge className="capitalize">{m.status}</Badge>
                    ) : (
                      <span className="tabular">
                        <span className={m.won ? "font-semibold text-good-text" : "text-critical"}>{m.won ? "Won" : "Lost"}</span>{" "}
                        <span className="text-text-2">{m.score}</span>
                      </span>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </CardBody>
      </Card>
    </div>
  );
}

export function PlayerSkeleton() {
  return (
    <div className="space-y-5" aria-busy>
      <Skeleton className="h-10 w-64" />
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-20" />
        ))}
      </div>
      <Skeleton className="h-72 w-full" />
    </div>
  );
}
