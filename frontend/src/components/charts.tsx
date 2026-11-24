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

import { asDate, dateOnly, dateTime, pct } from "@/lib/format";

const AXIS = { stroke: "var(--text-3)", fontSize: 11, tickLine: false, axisLine: false } as const;
const GRID = <CartesianGrid stroke="var(--grid)" strokeDasharray="0" vertical={false} />;

function TooltipBox({ title, rows }: { title: string; rows: { color: string; label: string; value: string }[] }) {
  return (
    <div className="rounded-lg border border-border bg-surface px-3 py-2 text-xs shadow-lg">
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

/** A player's rating before each match. */
export function RatingChart({ history }: { history: { time: string; elo: number }[] }) {
  const rows = history.map((h) => ({ t: asDate(h.time).getTime(), elo: Math.round(h.elo) }));
  return (
    <div className="h-64 w-full">
      <ResponsiveContainer>
        <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          {GRID}
          <XAxis
            dataKey="t"
            type="number"
            scale="time"
            domain={["dataMin", "dataMax"]}
            tickFormatter={(t: number) => dateOnly(new Date(t).toISOString())}
            minTickGap={40}
            {...AXIS}
          />
          <YAxis domain={["auto", "auto"]} width={44} {...AXIS} />
          <ReferenceLine y={1500} stroke="var(--text-3)" strokeDasharray="3 3" />
          <Tooltip
            content={({ active, payload }) =>
              active && payload?.length ? (
                <TooltipBox
                  title={dateTime(new Date(Number(payload[0].payload.t)).toISOString())}
                  rows={[{ color: "var(--series-3)", label: "Rating", value: String(payload[0].value) }]}
                />
              ) : null
            }
          />
          <Line
            dataKey="elo"
            name="Rating"
            type="monotone"
            stroke="var(--series-3)"
            strokeWidth={2}
            dot={false}
            activeDot={{ r: 5 }}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

const MODEL_COLORS: Record<string, string> = { lgbm: "var(--series-1)", elo: "var(--series-3)" };

/** Reliability diagram: predicted vs actual win rate, one series per source. */
export function CalibrationChart({
  bins,
  labels,
}: {
  bins: { model: string; mean_pred: number; observed: number; count: number }[];
  labels: Record<string, string>;
}) {
  const models = [...new Set(bins.map((b) => b.model))].filter((m) => MODEL_COLORS[m]);
  return (
    <div className="h-72 w-full">
      <ResponsiveContainer>
        <ScatterChart margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          {GRID}
          <XAxis
            type="number"
            dataKey="mean_pred"
            domain={[0, 1]}
            tickFormatter={(v: number) => pct(v)}
            name="Predicted"
            {...AXIS}
          />
          <YAxis
            type="number"
            dataKey="observed"
            domain={[0, 1]}
            tickFormatter={(v: number) => pct(v)}
            width={44}
            name="Actual"
            {...AXIS}
          />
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
                    { color: MODEL_COLORS[d.model], label: "Actually won", value: pct(d.observed) },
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
