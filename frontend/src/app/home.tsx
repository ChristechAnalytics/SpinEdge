"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, BarChart3, Flame, Scale, Search, Star, TrendingUp, Users, X } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { FollowButton } from "@/components/follow-button";
import { MatchCard, MatchCardSkeleton } from "@/components/match-card";
import { Avatar, Card, EmptyState, ErrorState, LinkButton, SectionTitle, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { displayName, num, pct, signedPct, units } from "@/lib/format";
import { useFanState, useHealth, useScoredPicks } from "@/lib/hooks";

export function HomeView() {
  const { fan, now } = useFanState();
  const showWelcome = fan.ready && !fan.prefs.welcomeDismissed && fan.picks.length === 0;

  return (
    <div className="space-y-10">
      {!fan.ready ? (
        <Skeleton className="h-44 w-full rounded-2xl" />
      ) : showWelcome ? (
        <Welcome onDismiss={() => fan.setPref("welcomeDismissed", true)} />
      ) : (
        <Scoreboard />
      )}
      <ValueSpots now={now} />
      <YourPlayers now={now} />
      <UpNext now={now} />
      <LatestResults now={now} />
      <RecordTeaser />
    </div>
  );
}

function Welcome({ onDismiss }: { onDismiss: () => void }) {
  const steps = [
    {
      icon: Scale,
      title: "Compare chance with price",
      body: "SpinEdge estimates each player's real chance. When it's higher than the odds imply, the bet has value.",
    },
    {
      icon: Search,
      title: "Check before you act",
      body: "Read the AI analysis: recent form, line movement, web news and the risk flags.",
    },
    {
      icon: BarChart3,
      title: "Track and verify",
      body: "Track bets for free (no real money) and check SpinEdge's public record of every flagged bet.",
    },
  ];
  return (
    <section className="relative overflow-hidden rounded-3xl border border-border bg-surface p-6 sm:p-8">
      <div aria-hidden className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-good/10 blur-3xl" />
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Hide the welcome guide"
        className="absolute right-4 top-4 cursor-pointer rounded-lg p-1.5 text-text-3 hover:bg-surface-2 hover:text-text"
      >
        <X className="h-4 w-4" aria-hidden />
      </button>
      <p className="text-sm font-medium text-good-text">WTT men&apos;s singles betting analytics</p>
      <h1 className="mt-2 max-w-2xl text-3xl font-semibold tracking-tight text-text sm:text-4xl">
        Bettors don&apos;t win by picking winners. They win when the price is wrong.
      </h1>
      <p className="mt-3 max-w-xl text-text-2">
        SpinEdge puts a calibrated probability next to the bookmakers&apos; odds for every WTT men&apos;s singles match, flags the gaps, and shows
        its own track record so you can judge whether to trust it.
      </p>
      <ol className="mt-6 grid gap-3 sm:grid-cols-3">
        {steps.map((s, i) => (
          <li key={s.title} className="rounded-2xl bg-surface-2 p-4">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-good/15 text-good-text">
                <s.icon className="h-4 w-4" aria-hidden />
              </span>
              <span className="text-xs font-medium text-text-3">Step {i + 1}</span>
            </div>
            <p className="mt-2 font-medium text-text">{s.title}</p>
            <p className="mt-0.5 text-sm text-text-2">{s.body}</p>
          </li>
        ))}
      </ol>
      <div className="mt-6 flex flex-wrap gap-3">
        <LinkButton href="#value" size="lg">
          See today&apos;s value spots <ArrowRight className="h-4 w-4" aria-hidden />
        </LinkButton>
        <LinkButton href="/about" variant="outline" size="lg">
          How value works
        </LinkButton>
      </div>
    </section>
  );
}

function Scoreboard() {
  const { card, ready } = useScoredPicks();
  if (!ready) return <Skeleton className="h-36 w-full rounded-2xl" />;
  return (
    <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-text-3">Your tracked bets</p>
          <p className="mt-0.5 text-lg font-semibold text-text">
            {card.settled === 0
              ? card.pending > 0
                ? `${card.pending} bet${card.pending === 1 ? "" : "s"} waiting for results`
                : "Track a bet to start your record"
              : card.profit >= 0
                ? `Up ${units(card.profit)} on ${card.staked} priced bets`
                : `Down ${units(card.profit).replace("-", "")} on ${card.staked} priced bets`}
          </p>
        </div>
        <LinkButton href="/me" variant="soft" size="sm">
          My bets <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </LinkButton>
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <ScoreStat label="Profit" value={units(card.profit)} hint="1 unit per bet" />
        <ScoreStat label="ROI" value={card.roi === null ? "–" : signedPct(card.roi)} />
        <ScoreStat
          label="Winners picked"
          value={pct(card.accuracy)}
          hint={card.spinEdgeAccuracy !== null ? `SpinEdge ${pct(card.spinEdgeAccuracy)}` : undefined}
        />
        <ScoreStat
          label="Streak"
          value={
            <span className="inline-flex items-center gap-1">
              {card.currentStreak}
              {card.currentStreak >= 3 && <Flame className="h-5 w-5 text-serious" aria-label="on a run" />}
            </span>
          }
          hint={`${card.pending} pending`}
        />
      </dl>
    </section>
  );
}

function ScoreStat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-xl bg-surface-2 px-4 py-3">
      <dt className="text-xs text-text-3">{label}</dt>
      <dd className="tabular mt-1 text-2xl font-semibold text-text">{value}</dd>
      {hint && <dd className="text-xs text-text-3">{hint}</dd>}
    </div>
  );
}

function ValueSpots({ now }: { now: string | undefined }) {
  const health = useHealth();
  const spots = useQuery({
    queryKey: ["matches", "home-value"],
    queryFn: () => api.matches({ status: "upcoming", value_only: true, limit: 6 }),
  });
  return (
    <section id="value" className="scroll-mt-20">
      <SectionTitle
        title={
          <span className="inline-flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-good" aria-hidden /> Value spots
          </span>
        }
        action={
          <Link href="/matches?view=value" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
            All value spots <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        }
      />
      {spots.error ? (
        <Card>
          <ErrorState error={spots.error} onRetry={() => spots.refetch()} />
        </Card>
      ) : spots.isPending || !now ? (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <MatchCardSkeleton key={i} />
          ))}
        </div>
      ) : spots.data.items.length === 0 ? (
        <Card>
          <EmptyState
            title="No value spots right now"
            icon={<TrendingUp className="h-7 w-7 text-text-3" aria-hidden />}
          >
            {health.data && !health.data.has_model
              ? "SpinEdge's model is still collecting results for this data, so it isn't flagging value yet. Rating estimates are shown in the meantime."
              : "None of the upcoming prices beat SpinEdge's chances by enough to cover the bookmaker's margin. That's normal: most prices are fair."}
          </EmptyState>
        </Card>
      ) : (
        <>
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
            {spots.data.items.map((m) => (
              <MatchCard key={m.id} m={m} now={now} />
            ))}
          </div>
          <p className="mt-3 text-xs text-text-3">
            Sorted by expected return. A value flag means SpinEdge rates a player at least 3 points above the market and the
            best price pays more than that chance deserves. It&apos;s an estimate, not a guarantee.
          </p>
        </>
      )}
    </section>
  );
}

function YourPlayers({ now }: { now: string | undefined }) {
  const { fan } = useFanState();
  const ids = fan.following.map((p) => p.id);
  const matches = useQuery({
    queryKey: ["matches", "following", ids],
    enabled: fan.ready && ids.length > 0,
    queryFn: () => api.matches({ status: "upcoming", player_ids: ids, limit: 6 }),
  });

  if (!fan.ready) return null;
  if (ids.length === 0) return <SuggestedPlayers />;

  return (
    <section>
      <SectionTitle
        title={
          <span className="inline-flex items-center gap-2">
            <Star className="h-4 w-4 fill-warning text-warning" aria-hidden /> Players you follow
          </span>
        }
        action={
          <Link href="/players" className="text-sm text-accent hover:underline">
            Manage
          </Link>
        }
      />
      <div className="no-scrollbar -mx-4 mb-4 flex gap-2 overflow-x-auto px-4">
        {fan.following.map((p) => (
          <Link
            key={p.id}
            href={`/players/${p.id}`}
            className="flex shrink-0 items-center gap-2 rounded-full border border-border bg-surface py-1 pl-1 pr-3 text-sm text-text hover:border-text-3/50"
          >
            <Avatar id={p.id} name={p.name} size="sm" />
            {displayName(p.name)}
          </Link>
        ))}
      </div>
      {matches.error ? (
        <Card>
          <ErrorState error={matches.error} onRetry={() => matches.refetch()} />
        </Card>
      ) : matches.isPending || !now ? (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <MatchCardSkeleton key={i} />
          ))}
        </div>
      ) : matches.data.items.length === 0 ? (
        <Card>
          <EmptyState title="None of your players have a match coming up">New fixtures appear as soon as they&apos;re scheduled.</EmptyState>
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {matches.data.items.map((m) => (
            <MatchCard key={m.id} m={m} now={now} />
          ))}
        </div>
      )}
    </section>
  );
}

function SuggestedPlayers() {
  const players = useQuery({ queryKey: ["players", "suggested"], queryFn: () => api.players({ sort: "rating", limit: 5 }) });
  if (players.error || (players.data && players.data.items.length === 0)) return null;
  return (
    <section>
      <SectionTitle
        title="Follow players to see their matches first"
        action={
          <Link href="/players" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
            <Users className="h-3.5 w-3.5" aria-hidden /> All players
          </Link>
        }
      />
      <Card className="divide-y divide-border">
        {players.isPending
          ? Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="p-3">
                <Skeleton className="h-9 w-full" />
              </div>
            ))
          : players.data.items.map((p) => (
              <div key={p.id} className="flex items-center gap-3 px-4 py-3">
                <span className="tabular w-6 text-center text-sm text-text-3">{p.rank ?? "–"}</span>
                <Avatar id={p.id} name={p.name} />
                <div className="min-w-0 flex-1">
                  <Link href={`/players/${p.id}`} className="block truncate font-medium text-text hover:underline">
                    {displayName(p.name)}
                  </Link>
                  <p className="tabular text-xs text-text-3">
                    Rating {num(p.elo)} · {p.wins}–{p.losses}
                  </p>
                </div>
                <FollowButton player={p} size="sm" />
              </div>
            ))}
      </Card>
    </section>
  );
}

function UpNext({ now }: { now: string | undefined }) {
  const upcoming = useQuery({ queryKey: ["matches", "home-upcoming"], queryFn: () => api.matches({ status: "upcoming", limit: 6 }) });
  return (
    <section>
      <SectionTitle
        title="Starting soon"
        action={
          <Link href="/matches" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
            All matches <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        }
      />
      {upcoming.error ? (
        <Card>
          <ErrorState error={upcoming.error} onRetry={() => upcoming.refetch()} />
        </Card>
      ) : upcoming.isPending || !now ? (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <MatchCardSkeleton key={i} />
          ))}
        </div>
      ) : upcoming.data.items.length === 0 ? (
        <Card>
          <EmptyState
            title="No upcoming matches right now"
            action={
              <LinkButton href="/matches?view=results" variant="outline" size="sm">
                See recent results
              </LinkButton>
            }
          >
            New fixtures are added as they&apos;re scheduled.
          </EmptyState>
        </Card>
      ) : (
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {upcoming.data.items.map((m) => (
            <MatchCard key={m.id} m={m} now={now} />
          ))}
        </div>
      )}
    </section>
  );
}

function LatestResults({ now }: { now: string | undefined }) {
  const results = useQuery({ queryKey: ["matches", "home-results"], queryFn: () => api.matches({ status: "completed", limit: 3 }) });
  if (results.error || (results.data && results.data.items.length === 0)) return null;
  return (
    <section>
      <SectionTitle
        title="Latest results"
        action={
          <Link href="/matches?view=results" className="inline-flex items-center gap-1 text-sm text-accent hover:underline">
            All results <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        }
      />
      <div className="grid gap-3 md:grid-cols-3">
        {results.isPending || !now
          ? Array.from({ length: 3 }).map((_, i) => <MatchCardSkeleton key={i} />)
          : results.data.items.map((m) => <MatchCard key={m.id} m={m} now={now} />)}
      </div>
    </section>
  );
}

function RecordTeaser() {
  const record = useQuery({ queryKey: ["track-record"], queryFn: () => api.trackRecord(100) });
  const model = record.data?.metrics.find((m) => m.name === "lgbm");
  if (!model || !record.data) return null;
  const b = record.data.betting;
  return (
    <Link
      href="/accuracy"
      className="group flex flex-wrap items-center gap-4 rounded-2xl border border-border bg-surface p-5 hover:border-text-3/40"
    >
      <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-accent/15 text-accent">
        <BarChart3 className="h-5 w-5" aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-medium text-text">
          {b && b.roi !== null ? (
            <>
              SpinEdge&apos;s flagged bets: <span className="tabular">{signedPct(b.roi)}</span> ROI over{" "}
              <span className="tabular">{num(b.bets)}</span> bets
            </>
          ) : (
            <>
              SpinEdge&apos;s favourite won <span className="tabular">{pct(model.accuracy)}</span> of{" "}
              <span className="tabular">{num(record.data.matches)}</span> matches
            </>
          )}
        </p>
        <p className="text-sm text-text-2">Every number was predicted before the match. See the full record.</p>
      </div>
      <ArrowRight className="h-5 w-5 text-text-3 transition-transform group-hover:translate-x-0.5" aria-hidden />
    </Link>
  );
}
