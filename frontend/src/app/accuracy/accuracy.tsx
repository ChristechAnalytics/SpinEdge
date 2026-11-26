"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import Link from "next/link";

import { CalibrationChart, RoiChart } from "@/components/charts";
import { Badge, Card, CardBody, CardHeader, EmptyState, ErrorState, PageHeader, Skeleton, Stat } from "@/components/ui";
import { api, type TrackRecord } from "@/lib/api";
import { dateTime, displayName, num, pct, signedPct } from "@/lib/format";
import { useHealth } from "@/lib/hooks";

const LABELS: Record<string, string> = {
  lgbm: "SpinEdge",
  elo: "Ratings only",
  market_open: "Market at opening",
  market_close: "Market at closing",
};

export function AccuracyView() {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ["track-record"], queryFn: () => api.trackRecord(100) });
  const health = useHealth();

  if (error) {
    return (
      <Card>
        <ErrorState error={error} onRetry={() => refetch()} />
      </Card>
    );
  }
  if (isPending) {
    return (
      <div className="space-y-6" aria-busy>
        <Skeleton className="h-12 w-72" />
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
        <Skeleton className="h-72 w-full rounded-2xl" />
      </div>
    );
  }

  const model = data.metrics.find((m) => m.name === "lgbm");
  const elo = data.metrics.find((m) => m.name === "elo");

  return (
    <div className="space-y-6">
      <PageHeader
        title="Track record"
        description="Every prediction and every flagged bet here was made before the match, by a model that had only seen earlier results. Then we checked what happened."
        action={
          data.dataset.toLowerCase().includes("synthetic") ? (
            <Badge tone="warning">Demo data: not evidence about real markets</Badge>
          ) : health.data?.live ? (
            <Badge tone="good">Live forward test</Badge>
          ) : undefined
        }
      />

      {data.matches === 0 || !model ? (
        <Card>
          <EmptyState title="No graded predictions yet">
            {health.data?.live
              ? "SpinEdge starts predicting once it has enough results, and each prediction is graded after its match. Check back soon."
              : "There are no finished matches with predictions in this dataset yet."}
          </EmptyState>
        </Card>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat
              label="SpinEdge's favourite won"
              value={pct(model.accuracy)}
              hint={`of ${num(data.matches)} matches`}
              className="bg-accent/10"
            />
            {elo && <Stat label="Using ratings alone" value={pct(elo.accuracy)} hint="the simple baseline" />}
            <Stat
              label="Calibration gap"
              value={`${(model.ece * 100).toFixed(1)} pts`}
              hint="average gap between predicted and actual"
            />
          </div>

          <BettingRecord data={data} />

          <Card>
            <CardHeader
              title="SpinEdge vs the market"
              description="Log loss scores every probability (lower is better); it's the fairest single measure. Beating the closing market is the hardest test there is."
            />
            <CardBody className="pt-2">
              <ul className="divide-y divide-border">
                {data.metrics.map((m) => (
                  <li key={m.name} className="grid grid-cols-[1fr_auto_auto] items-center gap-4 py-2.5 text-sm">
                    <span className={m.name === "lgbm" ? "font-medium text-text" : "text-text-2"}>{LABELS[m.name] ?? m.label}</span>
                    <span className="tabular text-text-2" title="Log loss (lower is better)">
                      {m.log_loss.toFixed(4)}
                    </span>
                    <span className="tabular w-16 text-right text-text-3" title="Favourite won">
                      {pct(m.accuracy)}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-text-3">Columns: log loss, how often the favourite won.</p>
            </CardBody>
          </Card>

          {data.confidence_bands.length > 0 && (
            <Card>
              <CardHeader
                title="Does a 70% really mean 70%?"
                description="Matches grouped by how strongly SpinEdge favoured one player. Well-calibrated predictions win about as often as they say."
              />
              <CardBody className="space-y-4">
                {data.confidence_bands.map((b) => (
                  <div key={b.low}>
                    <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2 text-sm">
                      <span className="text-text">
                        Favourite given {pct(b.low)}–{pct(b.high)}
                        <span className="ml-2 text-xs text-text-3">{num(b.matches)} matches</span>
                      </span>
                      <span className="tabular text-text-2">
                        won <span className="font-semibold text-text">{pct(b.favourite_won)}</span>
                        <span className="text-text-3"> · predicted {pct(b.predicted)}</span>
                      </span>
                    </div>
                    <div
                      className="relative h-2.5 overflow-hidden rounded-full bg-surface-2"
                      role="img"
                      aria-label={`Won ${pct(b.favourite_won)}, predicted ${pct(b.predicted)}`}
                    >
                      <div className="h-full rounded-full bg-series-1" style={{ width: `${b.favourite_won * 100}%` }} />
                      <div className="absolute inset-y-0 w-0.5 bg-text" style={{ left: `${b.predicted * 100}%` }} title="Predicted" />
                    </div>
                  </div>
                ))}
                <p className="text-xs text-text-3">Bar: how often the favourite actually won. Line: what SpinEdge predicted.</p>
              </CardBody>
            </Card>
          )}

          <Card>
            <CardHeader
              title="Calibration chart"
              description="Predicted chance (across) against how often that player actually won (up). Points on the dashed line are spot on."
            />
            <CardBody>
              <CalibrationChart bins={data.calibration} labels={LABELS} />
            </CardBody>
          </Card>

          <Card>
            <CardHeader title="Latest graded predictions" description="The most recent 100 matches." />
            <CardBody className="pt-2">
              <ul className="divide-y divide-border">
                {data.history.map((h) => {
                  const favA = h.model_prob_a >= 0.5;
                  const favName = displayName(favA ? h.player_a : h.player_b);
                  const right = favA === h.a_won;
                  return (
                    <li key={h.id} className="flex items-center gap-3 py-2.5">
                      <span
                        className={right ? "text-good-text" : "text-text-3"}
                        aria-label={right ? "SpinEdge called it" : "SpinEdge missed"}
                      >
                        {right ? <Check className="h-4 w-4" aria-hidden /> : <X className="h-4 w-4" aria-hidden />}
                      </span>
                      <div className="min-w-0 flex-1">
                        <Link href={`/matches/${h.id}`} className="block truncate text-sm text-text hover:underline">
                          <span className={h.a_won ? "font-semibold" : ""}>{displayName(h.player_a)}</span>
                          <span className="text-text-3"> vs </span>
                          <span className={!h.a_won ? "font-semibold" : ""}>{displayName(h.player_b)}</span>
                        </Link>
                        <p className="text-xs text-text-3">{dateTime(h.start_time)}</p>
                      </div>
                      <span className="tabular text-right text-xs text-text-2">
                        {favName} {pct(Math.max(h.model_prob_a, 1 - h.model_prob_a))}
                      </span>
                    </li>
                  );
                })}
              </ul>
            </CardBody>
          </Card>

          <p className="text-sm text-text-3">
            Want the details? <Link href="/about" className="text-accent hover:underline">How SpinEdge works</Link>
          </p>
        </>
      )}
    </div>
  );
}

function BettingRecord({ data }: { data: TrackRecord }) {
  const b = data.betting;
  if (!b) {
    return (
      <Card>
        <CardHeader title="Flagged bets" />
        <CardBody>
          <EmptyState title="No betting record yet">
            The betting record needs bookmaker prices on graded matches. It fills in as live results arrive.
          </EmptyState>
        </CardBody>
      </Card>
    );
  }
  const up = b.roi !== null && b.roi > 0;
  return (
    <Card>
      <CardHeader
        title="Flagged bets"
        description={`What happened when SpinEdge flagged value (an edge of ${pct(b.edge_threshold)}+ points) and staked 1 unit at the opening price.`}
        action={<Badge tone={up ? "good" : "warning"}>{up ? "Profitable so far" : "Not profitable so far"}</Badge>}
      />
      <CardBody className="space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label="Bets" value={num(b.bets)} />
          <Stat label="ROI" value={signedPct(b.roi)} hint={`95% range ${signedPct(b.roi_ci_low)} to ${signedPct(b.roi_ci_high)}`} />
          <Stat label="Beat the closing price" value={signedPct(b.clv)} hint="average price advantage" />
          <Stat label="Worst run" value={`-${num(b.max_drawdown, 1)}u`} hint="largest drop from a peak" />
        </div>
        {data.roi.length > 1 && <RoiChart points={data.roi} />}
        <p className="text-xs text-text-3">
          If the 95% range includes zero, the result could still be luck. Beating the closing price consistently is the best
          early sign of a real edge. Past results don&apos;t guarantee future returns.
        </p>
      </CardBody>
    </Card>
  );
}
