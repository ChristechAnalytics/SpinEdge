"use client";

import { ArrowRight, Check, Flame, Settings, Star, Target, Trophy, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { FollowButton } from "@/components/follow-button";
import { useToast } from "@/components/toast";
import {
  Avatar,
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  LinkButton,
  PageHeader,
  Segmented,
  Skeleton,
  Switch,
} from "@/components/ui";
import { dateTime, displayName, odds, pct, signedPct, units } from "@/lib/format";
import { useFanState, useScoredPicks } from "@/lib/hooks";
import { expectedReturn, type ScoredPick } from "@/lib/scoring";
import { cn } from "@/lib/utils";

type Tab = "open" | "waiting" | "settled";

export function MyPicksView() {
  const { scored, card, ready, error, refetch } = useScoredPicks();
  const { fan, now } = useFanState();
  const [tab, setTab] = useState<Tab>("open");

  if (!ready || !now) {
    return (
      <div className="space-y-6" aria-busy>
        <Skeleton className="h-12 w-56" />
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-64 w-full rounded-2xl" />
      </div>
    );
  }

  const started = (p: ScoredPick) => (p.match ? p.match.state !== "upcoming" : p.startTime <= now.slice(0, 19));
  const open = scored.filter((p) => p.outcome === "pending" && !started(p));
  const waiting = scored.filter((p) => p.outcome === "pending" && started(p));
  const settled = scored.filter((p) => p.outcome !== "pending");
  const lists: Record<Tab, ScoredPick[]> = { open, waiting, settled };
  const shown = [...lists[tab]].sort((a, b) =>
    tab === "open" ? a.startTime.localeCompare(b.startTime) : b.startTime.localeCompare(a.startTime),
  );

  return (
    <div className="space-y-8">
      <PageHeader
        title="My bets"
        description="Bets you tracked, scored at the price you tracked them (1 unit each, no real money). Saved on this device."
        action={
          <LinkButton href="/matches?view=value" size="sm">
            <Target className="h-4 w-4" aria-hidden /> Find value
          </LinkButton>
        }
      />

      {error && (
        <Card>
          <ErrorState error={error} onRetry={() => refetch()} />
        </Card>
      )}

      {scored.length === 0 ? (
        <Card>
          <EmptyState
            title="No tracked bets yet"
            icon={<Trophy className="h-7 w-7 text-text-3" aria-hidden />}
            action={
              <LinkButton href="/matches?view=value">
                See value spots <ArrowRight className="h-4 w-4" aria-hidden />
              </LinkButton>
            }
          >
            Tap a price on any upcoming match to track that bet. SpinEdge records the best price at that moment and settles
            it when the result is in, so you can see whether your judgement makes money before risking any.
          </EmptyState>
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <ScoreTile label="Profit" value={units(card.profit)} hint={`${card.staked} priced bets settled`} />
            <ScoreTile label="ROI" value={card.roi === null ? "–" : signedPct(card.roi)} hint="profit ÷ units staked" />
            <ScoreTile label="Winners picked" value={`${card.correct}/${card.settled}`} hint={card.accuracy === null ? "None settled yet" : pct(card.accuracy)} />
            <ScoreTile
              label="Current streak"
              value={
                <span className="inline-flex items-center gap-1">
                  {card.currentStreak}
                  {card.currentStreak >= 3 && <Flame className="h-5 w-5 text-serious" aria-label="on fire" />}
                </span>
              }
              hint={`Best ${card.bestStreak} · ${card.pending} pending`}
            />
          </div>

          <YouVsSpinEdge you={card.accuracy} spinEdge={card.spinEdgeAccuracy} settled={card.settled} />

          <section>
            <Segmented
              label="Bet status"
              value={tab}
              onChange={setTab}
              options={[
                { value: "open", label: "Open", count: open.length },
                { value: "waiting", label: "Waiting", count: waiting.length },
                { value: "settled", label: "Settled", count: settled.length },
              ]}
            />
            <Card className="mt-3">
              {shown.length === 0 ? (
                <EmptyState title={tab === "open" ? "No open bets" : tab === "waiting" ? "Nothing waiting" : "Nothing settled yet"}>
                  {tab === "open"
                    ? "Open bets are on matches that haven't started. You can still switch sides."
                    : tab === "waiting"
                      ? "Bets move here when their match starts, until the result is in."
                      : "Bets are settled as soon as results come in."}
                </EmptyState>
              ) : (
                <ul className="divide-y divide-border">
                  {shown.map((p) => (
                    <PickRow key={p.matchId} p={p} />
                  ))}
                </ul>
              )}
            </Card>
          </section>
        </>
      )}

      <FollowingSection />
      <SettingsSection
        showBeforePick={fan.prefs.showBeforePick}
        onShowBeforePick={(v) => fan.setPref("showBeforePick", v)}
        onShowWelcome={() => fan.setPref("welcomeDismissed", false)}
        onReset={fan.resetAll}
        hasData={scored.length > 0 || fan.following.length > 0}
      />
    </div>
  );
}

function ScoreTile({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-2xl border border-border bg-surface px-4 py-4">
      <p className="text-xs text-text-3">{label}</p>
      <p className="tabular mt-1 text-3xl font-semibold text-text">{value}</p>
      {hint && <p className="mt-0.5 text-xs text-text-3">{hint}</p>}
    </div>
  );
}

function YouVsSpinEdge({ you, spinEdge, settled }: { you: number | null; spinEdge: number | null; settled: number }) {
  if (you === null || spinEdge === null) return null;
  const diff = you - spinEdge;
  return (
    <Card>
      <CardHeader
        title="Picking winners: you vs SpinEdge"
        description={`On the ${settled} matches you tracked that have finished. Remember: winners don't pay unless the price is right.`}
        action={
          <Badge tone={diff > 0 ? "good" : diff === 0 ? "neutral" : "warning"}>
            {diff > 0 ? "You're ahead" : diff === 0 ? "Level" : "SpinEdge leads"}
          </Badge>
        }
      />
      <CardBody className="space-y-3">
        {[
          { label: "You", value: you, color: "bg-accent" },
          { label: "SpinEdge", value: spinEdge, color: "bg-text-3" },
        ].map((r) => (
          <div key={r.label} className="grid grid-cols-[5rem_1fr_3.5rem] items-center gap-3 text-sm">
            <span className="text-text-2">{r.label}</span>
            <div className="h-3 overflow-hidden rounded-full bg-surface-2">
              <div className={cn("h-full rounded-full transition-[width] duration-500", r.color)} style={{ width: `${r.value * 100}%` }} />
            </div>
            <span className="tabular text-right font-semibold text-text">{pct(r.value)}</span>
          </div>
        ))}
      </CardBody>
    </Card>
  );
}

function PickRow({ p }: { p: ScoredPick }) {
  const pickedName = displayName(p.side === "A" ? p.playerA : p.playerB);
  const otherName = displayName(p.side === "A" ? p.playerB : p.playerA);
  const pPicked = p.probA === null ? null : p.side === "A" ? p.probA : 1 - p.probA;
  const ev = p.source === "model" ? expectedReturn(p.probA, p.side, p.odds) : null;
  return (
    <li>
      <Link href={`/matches/${p.matchId}`} className="flex items-center gap-3 px-4 py-3 hover:bg-surface-2/50">
        <span
          className={cn(
            "flex h-9 w-9 shrink-0 items-center justify-center rounded-full",
            p.outcome === "won"
              ? "bg-good/20 text-good-text"
              : p.outcome === "lost"
                ? "bg-critical/15 text-critical"
                : "bg-accent/15 text-accent",
          )}
          aria-hidden
        >
          {p.outcome === "won" ? <Trophy className="h-4 w-4" /> : p.outcome === "lost" ? <X className="h-4 w-4" /> : <Check className="h-4 w-4" />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm text-text">
            <span className="font-semibold">{pickedName}</span>
            {p.odds ? <span className="tabular text-text-2"> @ {odds(p.odds)}</span> : null}
            <span className="text-text-3"> vs </span>
            {otherName}
          </p>
          <p className="truncate text-xs text-text-3">
            {dateTime(p.startTime)} · {p.competition}
            {pPicked !== null && ` · SpinEdge ${pct(pPicked)}`}
            {ev !== null && ` · expected ${signedPct(ev)}`}
          </p>
        </div>
        <div className="shrink-0 text-right">
          {p.outcome === "won" || p.outcome === "lost" ? (
            <Badge tone={p.outcome === "won" ? "good" : "critical"}>
              {p.profit !== null ? units(p.profit) : p.outcome === "won" ? "Won" : "Lost"}
            </Badge>
          ) : p.outcome === "void" ? (
            <Badge>Void</Badge>
          ) : (
            <Badge tone={ev !== null && ev > 0 ? "good" : "accent"}>{ev !== null && ev > 0 ? "Value bet" : "Open"}</Badge>
          )}
          {p.match?.state === "finished" && p.match.sets_a !== null && (
            <p className="tabular mt-1 text-xs text-text-3">
              {p.side === "A" ? `${p.match.sets_a}–${p.match.sets_b}` : `${p.match.sets_b}–${p.match.sets_a}`}
            </p>
          )}
        </div>
      </Link>
    </li>
  );
}

function FollowingSection() {
  const { fan } = useFanState();
  return (
    <Card>
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Star className="h-4 w-4 fill-warning text-warning" aria-hidden /> Following
          </span>
        }
        description="Their matches show up first on your home page."
        action={
          <Link href="/players" className="text-sm text-accent hover:underline">
            Find players
          </Link>
        }
      />
      <CardBody>
        {fan.following.length === 0 ? (
          <p className="text-sm text-text-2">
            You&apos;re not following anyone yet. Tap the star next to a player to follow them.
          </p>
        ) : (
          <ul className="grid gap-2 sm:grid-cols-2">
            {fan.following.map((p) => (
              <li key={p.id} className="flex items-center gap-3 rounded-xl bg-surface-2 py-2 pl-2 pr-1">
                <Avatar id={p.id} name={p.name} size="sm" />
                <Link href={`/players/${p.id}`} className="min-w-0 flex-1 truncate text-sm font-medium text-text hover:underline">
                  {displayName(p.name)}
                </Link>
                <FollowButton player={p} size="sm" />
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}

function SettingsSection({
  showBeforePick,
  onShowBeforePick,
  onShowWelcome,
  onReset,
  hasData,
}: {
  showBeforePick: boolean;
  onShowBeforePick: (v: boolean) => void;
  onShowWelcome: () => void;
  onReset: () => void;
  hasData: boolean;
}) {
  const [confirming, setConfirming] = useState(false);
  const toast = useToast();
  return (
    <Card id="settings" className="scroll-mt-20">
      <CardHeader
        title={
          <span className="inline-flex items-center gap-2">
            <Settings className="h-4 w-4 text-text-3" aria-hidden /> Settings
          </span>
        }
      />
      <CardBody className="space-y-5">
        <Switch
          checked={showBeforePick}
          onChange={onShowBeforePick}
          label="Show SpinEdge's numbers before I track a bet"
          description="Turn this off to test your own judgement first: SpinEdge's chances stay hidden until you pick a side."
        />
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
          <div>
            <p className="text-sm font-medium text-text">Welcome guide</p>
            <p className="text-sm text-text-2">Show the three-step guide on the home page again.</p>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              onShowWelcome();
              toast.show({ title: "The welcome guide is back on your home page" });
            }}
          >
            Show again
          </Button>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
          <div>
            <p className="text-sm font-medium text-text">Start over</p>
            <p className="text-sm text-text-2">Delete all your tracked bets and followed players on this device.</p>
          </div>
          {confirming ? (
            <div className="flex gap-2">
              <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
                Keep everything
              </Button>
              <Button
                size="sm"
                className="bg-critical text-white"
                onClick={() => {
                  onReset();
                  setConfirming(false);
                  toast.show({ title: "Your tracked bets and follows were deleted" });
                }}
              >
                Yes, delete
              </Button>
            </div>
          ) : (
            <Button variant="outline" size="sm" disabled={!hasData} onClick={() => setConfirming(true)}>
              Delete my data
            </Button>
          )}
        </div>
      </CardBody>
    </Card>
  );
}
