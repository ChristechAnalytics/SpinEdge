"use client";

/**
 * Charts (Recharts). Colours come from CSS variables so light/dark modes each
 * use their own validated steps. Every chart has a hover tooltip, a legend when
 * there are 2+ series, and recessive grid/axes.
 */
import type { ReactNode } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";

import type { OddsPoint } from "@/lib/api";
import { asDate, dateOnly, dateTime, pct } from "@/lib/format";

const AXIS = { stroke: "var(--text-3)", fontSize: 11, tickLine: false, axisLine: false } as const;
const GRID = <CartesianGrid stroke="var(--grid)" strokeDasharray="0" vertical={false} />;
const BOOKMAKER_COLORS = ["var(--series-5)", "var(--series-6)", "var(--series-4)", "var(--series-3)"];

function TooltipBox({ title, rows }: { title: string; rows: { color: string; label: string; value: string }[] }) {
  return (
    <div className="rounded-md border border-border bg-surface px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-medium text-text">{title}</p>
      {rows.map((r) => (
        <p key={r.label} className="flex items-center gap-2 text-text-2">
          <span className="inline-block h-2 w-2 rounded-full" style={{ background: r.color }} />
          {r.label}: <span className="tabular text-text">{r.value}</span>
        </p>
      ))}
    </div>
  );
}

function legendText(value: string): ReactNode {
  return <span className="text-xs text-text-2">{value}</span>;
}

/** Margin-free P(A) per bookmaker over time, with the model's probability as a reference line. */
export function OddsChart({ odds, modelProb, start }: { odds: OddsPoint[]; modelProb: number | null; start: string }) {
  const books = [...new Set(odds.map((o) => o.bookmaker))];
  const times = [...new Set(odds.map((o) => asDate(o.captured_at).getTime()))].sort((a, b) => a - b);
  const rows = times.map((t) => {
    const row: Record<string, number> = { t };
    for (const o of odds) if (asDate(o.captured_at).getTime() === t) row[o.bookmaker] = o.fair_prob_a;
    return row;
  });
  const values = odds.map((o) => o.fair_prob_a).concat(modelProb ?? []);
  const lo = Math.max(0, Math.floor((Math.min(...values) - 0.05) * 20) / 20);
  const hi = Math.min(1, Math.ceil((Math.max(...values) + 0.05) * 20) / 20);
  const startMs = asDate(start).getTime();

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer>
        <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          {GRID}
          <XAxis
            dataKey="t"
            type="number"
            domain={["dataMin", startMs]}
            scale="time"
            tickFormatter={(t: number) => `${Math.round((startMs - t) / 3_600_000)}h before`}
            {...AXIS}
          />
          <YAxis domain={[lo, hi]} tickFormatter={(v: number) => pct(v, 0)} width={44} {...AXIS} />
          <Tooltip
            content={({ active, payload, label }) =>
              active && payload?.length ? (
                <TooltipBox
                  title={dateTime(new Date(Number(label)).toISOString())}
                  rows={payload.map((p) => ({ color: String(p.color), label: String(p.name), value: pct(Number(p.value)) }))}
                />
              ) : null
            }
          />
          {modelProb !== null && (
            <ReferenceLine
              y={modelProb}
              stroke="var(--series-1)"
              strokeWidth={2}
              strokeDasharray="6 4"
              label={{ value: `Model ${pct(modelProb)}`, position: "insideTopLeft", fill: "var(--text-2)", fontSize: 11 }}
            />
          )}
          {books.map((b, i) => (
            <Line
              key={b}
              dataKey={b}
              name={b}
              type="stepAfter"
              stroke={BOOKMAKER_COLORS[i % BOOKMAKER_COLORS.length]}
              strokeWidth={2}
              dot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }}
              activeDot={{ r: 6 }}
              connectNulls
              isAnimationActive={false}
            />
          ))}
          <Legend formatter={legendText} iconType="plainline" />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

/** A player's Elo before each match. */
export function RatingChart({ history }: { history: { time: string; elo: number }[] }) {
  const rows = history.map((h) => ({ t: asDate(h.time).getTime(), elo: Math.round(h.elo) }));
  return (
    <div className="h-64 w-full">
      <ResponsiveContainer>
        <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          {GRID}
          <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tickFormatter={(t: number) => dateOnly(new Date(t).toISOString())} {...AXIS} />
          <YAxis domain={["auto", "auto"]} width={44} {...AXIS} />
          <ReferenceLine y={1500} stroke="var(--text-3)" strokeDasharray="3 3" />
          <Tooltip
            content={({ active, payload }) =>
              active && payload?.length ? (
                <TooltipBox
                  title={dateTime(new Date(Number(payload[0].payload.t)).toISOString())}
                  rows={[{ color: "var(--series-3)", label: "Elo", value: String(payload[0].value) }]}
                />
              ) : null
            }
          />
          <Line dataKey="elo" name="Elo" type="monotone" stroke="var(--series-3)" strokeWidth={2} dot={false} activeDot={{ r: 5 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

const MODEL_COLORS: Record<string, string> = {
  lgbm: "var(--series-1)",
  market_close: "var(--series-2)",
  elo: "var(--series-3)",
  market_open: "var(--series-4)",
};

/** Reliability diagram: predicted vs observed win rate, one series per model. */
export function CalibrationChart({
  bins,
  labels,
}: {
  bins: { model: string; mean_pred: number; observed: number; count: number }[];
  labels: Record<string, string>;
}) {
  const models = [...new Set(bins.map((b) => b.model))];
  return (
    <div className="h-72 w-full">
      <ResponsiveContainer>
        <ScatterChart margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          {GRID}
          <XAxis type="number" dataKey="mean_pred" domain={[0, 1]} tickFormatter={(v: number) => pct(v, 0)} name="Predicted" {...AXIS} />
          <YAxis type="number" dataKey="observed" domain={[0, 1]} tickFormatter={(v: number) => pct(v, 0)} width={44} name="Observed" {...AXIS} />
          <ZAxis type="number" dataKey="count" range={[40, 40]} />
          <ReferenceLine segment={[{ x: 0, y: 0 }, { x: 1, y: 1 }]} stroke="var(--text-3)" strokeDasharray="4 4" />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as { model: string; mean_pred: number; observed: number; count: number };
              return (
                <TooltipBox
                  title={labels[d.model] ?? d.model}
                  rows={[
                    { color: MODEL_COLORS[d.model], label: "Predicted", value: pct(d.mean_pred) },
                    { color: MODEL_COLORS[d.model], label: "Observed", value: pct(d.observed) },
                    { color: MODEL_COLORS[d.model], label: "Matches", value: d.count.toLocaleString() },
                  ]}
                />
              );
            }}
          />
          {models.map((m) => (
            <Scatter
              key={m}
              name={labels[m] ?? m}
              data={bins.filter((b) => b.model === m)}
              fill={MODEL_COLORS[m]}
              line={{ stroke: MODEL_COLORS[m], strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
          <Legend formatter={legendText} />
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Cumulative profit of flat 1-unit bets over time. */
export function RoiChart({ points }: { points: { time: string; cumulative_profit: number; bets: number }[] }) {
  const rows = points.map((p) => ({ t: asDate(p.time).getTime(), profit: Number(p.cumulative_profit.toFixed(2)), bets: p.bets }));
  return (
    <div className="h-64 w-full">
      <ResponsiveContainer>
        <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          {GRID}
          <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tickFormatter={(t: number) => dateOnly(new Date(t).toISOString())} {...AXIS} />
          <YAxis width={44} {...AXIS} />
          <ReferenceLine y={0} stroke="var(--text-3)" />
          <Tooltip
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as { t: number; profit: number; bets: number };
              return (
                <TooltipBox
                  title={dateOnly(new Date(d.t).toISOString())}
                  rows={[
                    { color: "var(--series-1)", label: "Profit (units)", value: d.profit.toFixed(1) },
                    { color: "var(--series-1)", label: "Bets so far", value: d.bets.toLocaleString() },
                  ]}
                />
              );
            }}
          />
          <Line dataKey="profit" name="Cumulative profit" type="monotone" stroke="var(--series-1)" strokeWidth={2} dot={false} activeDot={{ r: 5 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
