"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import Link from "next/link";

import { CalibrationChart, RoiChart } from "@/components/charts";
import { Badge, Card, CardBody, CardHeader, EmptyState, ErrorState, Skeleton, Stat, Table, Td, Th } from "@/components/ui";
import { api } from "@/lib/api";
import { dateTime, num, pct } from "@/lib/format";

export function TrackRecordView() {
  const { data, error, isPending, refetch } = useQuery({ queryKey: ["track-record"], queryFn: () => api.trackRecord(200) });

  if (error) {
    return (
      <Card>
        <ErrorState error={error} onRetry={() => refetch()} />
      </Card>
    );
  }
  if (isPending) {
    return (
      <div className="space-y-5" aria-busy>
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  const labels = Object.fromEntries(data.metrics.map((m) => [m.name, m.label]));
  const b = data.betting;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-text">Track record</h1>
          <p className="mt-1 text-sm text-text-2">
            Out-of-sample predictions only: every match was predicted by a model trained on earlier matches.
          </p>
        </div>
        <Badge tone={data.dataset.toLowerCase().includes("synthetic") ? "warning" : "neutral"}>{data.dataset}</Badge>
      </div>

      {data.matches === 0 ? (
        <Card>
          <EmptyState title="No scored predictions yet">Run `spinedge backtest` to produce predictions for this dataset.</EmptyState>
        </Card>
      ) : (
        <>
          <Card>
            <CardHeader
              title="Accuracy of the probabilities"
              description={`${data.matches.toLocaleString()} completed matches. Lower log loss and Brier are better; calibration error is the average gap between predicted and actual win rates.`}
            />
            <CardBody className="px-0 pb-2">
              <Table>
                <thead>
                  <tr>
                    <Th>Source</Th>
                    <Th className="text-right">Log loss</Th>
                    <Th className="text-right">Brier</Th>
                    <Th className="text-right">Favourite won</Th>
                    <Th className="text-right">Calibration error</Th>
                  </tr>
                </thead>
                <tbody>
                  {data.metrics.map((m) => (
                    <tr key={m.name}>
                      <Td className={m.name === "lgbm" ? "font-medium text-text" : "text-text-2"}>{m.label}</Td>
                      <Td className="tabular text-right">{m.log_loss.toFixed(4)}</Td>
                      <Td className="tabular text-right">{m.brier.toFixed(4)}</Td>
                      <Td className="tabular text-right">{pct(m.accuracy)}</Td>
                      <Td className="tabular text-right">{m.ece.toFixed(3)}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </CardBody>
          </Card>

          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <CardHeader title="Calibration" description="When a source says 70%, does that side win about 70% of the time? Points on the dashed line are perfectly calibrated." />
              <CardBody>
                <CalibrationChart bins={data.calibration} labels={labels} />
              </CardBody>
            </Card>
            <Card>
              <CardHeader
                title="Simulated betting"
                description={b ? `Flat 1-unit value bets at opening odds when the model's edge is at least ${pct(b.edge_threshold, 0)}.` : undefined}
              />
              <CardBody className="space-y-4">
                {!b ? (
                  <EmptyState title="No odds in this dataset">Betting can only be simulated when bookmaker odds are available.</EmptyState>
                ) : (
                  <>
                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      <Stat label="Bets" value={num(b.bets)} />
                      <Stat label="ROI" value={pct(b.roi)} hint={`95% CI ${pct(b.roi_ci_low)} to ${pct(b.roi_ci_high)}`} />
                      <Stat label="Closing line value" value={pct(b.clv)} />
                      <Stat label="Max drawdown" value={`${num(b.max_drawdown, 1)}u`} />
                    </div>
                    {data.roi.length > 1 && <RoiChart points={data.roi} />}
                    <p className="text-xs text-text-3">Simulated results on historical data. They don&apos;t predict future returns.</p>
                  </>
                )}
              </CardBody>
            </Card>
          </div>

          <Card>
            <CardHeader title="Prediction history" description="Most recent 200 scored predictions." />
            <CardBody className="px-0 pb-2">
              <Table>
                <thead>
                  <tr>
                    <Th>When</Th>
                    <Th>Match</Th>
                    <Th className="text-right">Model (A)</Th>
                    <Th className="text-right">Market (A)</Th>
                    <Th className="text-right">Favourite won?</Th>
                  </tr>
                </thead>
                <tbody>
                  {data.history.map((h) => {
                    const favouriteWon = h.model_prob_a >= 0.5 ? h.a_won : !h.a_won;
                    return (
                      <tr key={h.id} className="hover:bg-surface-2/60">
                        <Td className="whitespace-nowrap text-text-2">{dateTime(h.start_time)}</Td>
                        <Td>
                          <Link href={`/matches/${h.id}`} className="hover:underline">
                            <span className={h.a_won ? "font-semibold text-text" : "text-text-2"}>{h.player_a}</span>
                            <span className="text-text-3"> vs </span>
                            <span className={!h.a_won ? "font-semibold text-text" : "text-text-2"}>{h.player_b}</span>
                          </Link>
                        </Td>
                        <Td className="tabular text-right">{pct(h.model_prob_a)}</Td>
                        <Td className="tabular text-right text-text-2">{pct(h.market_prob_a)}</Td>
                        <Td className="text-right">
                          {favouriteWon ? (
                            <span className="inline-flex items-center gap-1 text-good-text">
                              <Check className="h-3.5 w-3.5" aria-hidden /> Yes
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-text-2">
                              <X className="h-3.5 w-3.5" aria-hidden /> No
                            </span>
                          )}
                        </Td>
                      </tr>
                    );
                  })}
                </tbody>
              </Table>
            </CardBody>
          </Card>
        </>
      )}
    </div>
  );
}
