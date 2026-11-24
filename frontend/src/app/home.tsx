"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Flame, Sparkles, Star, Target, Trophy, Users, X } from "lucide-react";
import Link from "next/link";

import { FollowButton } from "@/components/follow-button";
import { MatchCard, MatchCardSkeleton } from "@/components/match-card";
import { Avatar, Card, EmptyState, ErrorState, LinkButton, SectionTitle, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { displayName, num, pct } from "@/lib/format";
import { useFanState, useScoredPicks } from "@/lib/hooks";
import { POINTS_CORRECT, POINTS_UPSET } from "@/lib/scoring";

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
      <YourPlayers now={now} />
      <UpNext now={now} />
      <LatestResults now={now} />
      <AccuracyTeaser />
    </div>
  );
}

function Welcome({ onDismiss }: { onDismiss: () => void }) {
  const steps = [
    { icon: Star, title: "Follow players", body: "Star the players you care about. Their matches come first." },
    { icon: Target, title: "Pick winners", body: "Call who wins each match before it starts." },
    {
      icon: Trophy,
      title: "Beat SpinEdge",
      body: `Earn ${POINTS_CORRECT} points per correct pick, ${POINTS_UPSET} when you're right and SpinEdge wasn't.`,
    },
  ];
  return (
    <section className="relative overflow-hidden rounded-3xl border border-border bg-surface p-6 sm:p-8">
      <div
        aria-hidden
        className="pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full bg-accent/15 blur-3xl"
      />
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Hide the welcome guide"
        className="absolute right-4 top-4 cursor-pointer rounded-lg p-1.5 text-text-3 hover:bg-surface-2 hover:text-text"
      >
        <X className="h-4 w-4" aria-hidden />
      </button>
      <p className="text-sm font-medium text-accent">Table tennis, called before the first serve</p>
      <h1 className="mt-2 max-w-xl text-3xl font-semibold tracking-tight text-text sm:text-4xl">
        Who wins? Make the call, then see what SpinEdge thinks.
      </h1>
      <p className="mt-3 max-w-xl text-text-2">
        SpinEdge rates every player from their results and predicts each match. Pick your winners, and find out whether
        your judgement beats the model.
      </p>
      <ol className="mt-6 grid gap-3 sm:grid-cols-3">
        {steps.map((s, i) => (
          <li key={s.title} className="rounded-2xl bg-surface-2 p-4">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-accent/15 text-accent">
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
        <LinkButton href="#up-next" size="lg">
          Make your first pick <ArrowRight className="h-4 w-4" aria-hidden />
        </LinkButton>
        <LinkButton href="/players" variant="outline" size="lg">
          <Users className="h-4 w-4" aria-hidden /> Find players
        </LinkButton>
      </div>
    </section>
  );
}

function Scoreboard() {
  const { card, ready } = useScoredPicks();
  if (!ready) return <Skeleton className="h-36 w-full rounded-2xl" />;
  const beating =
    card.accuracy !== null && card.spinEdgeAccuracy !== null ? card.accuracy - card.spinEdgeAccuracy : null;
  return (
    <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-text-3">Your scorecard</p>
          <p className="mt-0.5 text-lg font-semibold text-text">
            {card.settled === 0
              ? card.pending > 0
                ? `${card.pending} pick${card.pending === 1 ? "" : "s"} waiting for results`
                : "Make a pick to start scoring"
              : beating === null
                ? `${card.correct} of ${card.settled} picks right`
                : beating > 0
                  ? "You're ahead of SpinEdge"
                  : beating === 0
                    ? "Level with SpinEdge"
                    : "SpinEdge is ahead, for now"}
          </p>
        </div>
        <LinkButton href="/me" variant="soft" size="sm">
          All my picks <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </LinkButton>
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <ScoreStat label="Points" value={num(card.points)} />
        <ScoreStat
          label="Your accuracy"
          value={pct(card.accuracy)}
          hint={card.spinEdgeAccuracy !== null ? `SpinEdge ${pct(card.spinEdgeAccuracy)}` : undefined}
        />
        <ScoreStat label="Waiting for results" value={num(card.pending)} />
        <ScoreStat
          label="Streak"
          value={
            <span className="inline-flex items-center gap-1">
              {card.currentStreak}
              {card.currentStreak >= 3 && <Flame className="h-5 w-5 text-serious" aria-label="on fire" />}
            </span>
          }
          hint={`Best ${card.bestStreak}`}
        />
      </dl>
    </section>
  );
}

function ScoreStat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-xl bg-surface-2 px-4 py-3">
      <dt className="text-xs text-text-3">{label}</dt>
      <dd className="tabular mt-1 text-2xl font-semibold text-text">{value}</dd>
      {hint && <dd className="text-xs text-text-3">{hint}</dd>}
    </div>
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
            <Star className="h-4 w-4 fill-warning text-warning" aria-hidden /> Your players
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
          <EmptyState title="None of your players have a match coming up">
            New fixtures appear as soon as they&apos;re scheduled.
          </EmptyState>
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
  const players = useQuery({
    queryKey: ["players", "suggested"],
    queryFn: () => api.players({ sort: "rating", limit: 6 }),
  });
  if (players.error || (players.data && players.data.items.length === 0)) return null;
  return (
    <section>
      <SectionTitle
        title="Top players to follow"
        action={
          <Link href="/players" className="text-sm text-accent hover:underline">
            All players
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
  const upcoming = useQuery({ queryKey: ["matches", "home-upcoming"], queryFn: () => api.matches({ status: "upcoming", limit: 9 }) });
  return (
    <section id="up-next" className="scroll-mt-20">
      <SectionTitle
        title="Up next"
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
          {Array.from({ length: 6 }).map((_, i) => (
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
            Check back soon: new fixtures are added as they&apos;re scheduled.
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

function AccuracyTeaser() {
  const record = useQuery({ queryKey: ["track-record"], queryFn: () => api.trackRecord(100) });
  const model = record.data?.metrics.find((m) => m.name === "lgbm");
  if (!model || !record.data) return null;
  return (
    <Link
      href="/accuracy"
      className="group flex flex-wrap items-center gap-4 rounded-2xl border border-border bg-surface p-5 hover:border-text-3/40"
    >
      <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-accent/15 text-accent">
        <Sparkles className="h-5 w-5" aria-hidden />
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-medium text-text">
          SpinEdge&apos;s favourite won <span className="tabular">{pct(model.accuracy)}</span> of{" "}
          <span className="tabular">{num(record.data.matches)}</span> matches
        </p>
        <p className="text-sm text-text-2">Every prediction was made before the match. See how it&apos;s measured.</p>
      </div>
      <ArrowRight className="h-5 w-5 text-text-3 transition-transform group-hover:translate-x-0.5" aria-hidden />
    </Link>
  );
}
