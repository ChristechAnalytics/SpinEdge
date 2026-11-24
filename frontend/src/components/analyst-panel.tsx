"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Bot,
  Loader2,
  Minus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from "lucide-react";

import { Badge, Button, Card, CardBody, CardHeader, ErrorState, Skeleton } from "@/components/ui";
import { api, type AnalystResponse, type AnalystView } from "@/lib/api";
import { dateTime, pct } from "@/lib/format";

const RISK_LABELS: Record<AnalystView["risk_flags"][number]["type"], string> = {
  suspicious_line_movement: "Suspicious line movement",
  small_sample: "Small sample",
  fatigue: "Fatigue",
  missing_data: "Missing data",
  model_market_disagreement: "Model–market disagreement",
  other: "Other",
};

function AiLabel() {
  return (
    <Badge tone="ai">
      <Bot className="h-3 w-3" aria-hidden /> AI-generated
    </Badge>
  );
}

export function AnalystPanel({ matchId, nameA, nameB }: { matchId: number; nameA: string; nameB: string }) {
  const qc = useQueryClient();
  const key = ["analysis", matchId];
  const { data, error, isPending, refetch } = useQuery({ queryKey: key, queryFn: () => api.analysis(matchId) });
  const generate = useMutation({
    mutationFn: (refresh: boolean) => api.generateAnalysis(matchId, refresh),
    onSuccess: (result) => qc.setQueryData(key, result),
  });

  return (
    <Card className="border-ai/40">
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-ai" aria-hidden /> Analyst view
          </span>
        }
        description="An LLM's reading of the data. It explains the model's number; it is not the model."
        action={<AiLabel />}
      />
      <CardBody>
        {error ? (
          <ErrorState error={error} onRetry={() => refetch()} />
        ) : isPending ? (
          <PanelSkeleton />
        ) : generate.isPending ? (
          <Generating provider={data.provider} model={data.model} />
        ) : generate.error ? (
          <ErrorState error={generate.error} onRetry={() => generate.mutate(false)} />
        ) : data.status === "none" ? (
          <NotYet data={data} onGenerate={() => generate.mutate(false)} />
        ) : data.status !== "ok" || !data.view ? (
          <Failed data={data} onRetry={() => generate.mutate(true)} />
        ) : (
          <Analysis data={data} view={data.view} nameA={nameA} nameB={nameB} onRegenerate={() => generate.mutate(true)} />
        )}
      </CardBody>
    </Card>
  );
}

function PanelSkeleton() {
  return (
    <div className="space-y-2">
      <Skeleton className="h-4 w-full" />
      <Skeleton className="h-4 w-5/6" />
      <Skeleton className="h-4 w-2/3" />
    </div>
  );
}

function NotYet({ data, onGenerate }: { data: AnalystResponse; onGenerate: () => void }) {
  const free = data.provider === "gemini";
  return (
    <div className="space-y-3">
      <p className="text-sm text-text-2">No analysis for this match yet.</p>
      <Button onClick={onGenerate}>
        <Sparkles className="h-4 w-4" aria-hidden /> Generate analysis
      </Button>
      <p className="text-xs text-text-3">
        Sends this match&apos;s stats and odds (as of {data.as_of_minutes} min before the start) to{" "}
        {free ? "Google Gemini" : "Anthropic Claude"} ({data.model}). Takes about 20–40 seconds.
        {free && " On the free tier Google may use the content to improve its products."} The result is cached.
      </p>
    </div>
  );
}

function Generating({ provider, model }: { provider: string; model: string }) {
  return (
    <div className="space-y-3" aria-live="polite">
      <p className="flex items-center gap-2 text-sm text-text-2">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
        Analysing with {provider === "gemini" ? "Gemini" : "Claude"} ({model})… usually 20–40 seconds.
      </p>
      <PanelSkeleton />
    </div>
  );
}

function Failed({ data, onRetry }: { data: AnalystResponse; onRetry: () => void }) {
  const refused = data.status === "refused";
  return (
    <div role="alert" className="space-y-3">
      <p className="flex items-start gap-2 text-sm text-text">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-critical" aria-hidden />
        {refused ? "The model declined to analyse this match." : "The analysis couldn't be completed."}
      </p>
      {data.error && <p className="break-words text-xs text-text-3">{data.error}</p>}
      <Button variant="outline" size="sm" onClick={onRetry}>
        <RefreshCw className="h-4 w-4" aria-hidden /> Try again
      </Button>
    </div>
  );
}

function Direction({ d }: { d: "favours_a" | "favours_b" | "neutral" }) {
  if (d === "neutral") return <Minus className="h-3.5 w-3.5 text-text-3" aria-label="neutral" />;
  return d === "favours_a" ? (
    <ArrowUpRight className="h-3.5 w-3.5 text-series-1" aria-label="favours A" />
  ) : (
    <ArrowDownRight className="h-3.5 w-3.5 text-text-2" aria-label="favours B" />
  );
}

function Analysis({
  data,
  view,
  nameA,
  nameB,
  onRegenerate,
}: {
  data: AnalystResponse;
  view: AnalystView;
  nameA: string;
  nameB: string;
  onRegenerate: () => void;
}) {
  const adj = view.suggested_adjustment;
  return (
    <div className="space-y-5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={view.confidence === "high" ? "good" : view.confidence === "medium" ? "accent" : "warning"}>
          Confidence: {view.confidence}
        </Badge>
        <span className="text-xs text-text-3">
          {data.model} · prompt {data.prompt_version}
          {data.created_at && ` · ${dateTime(data.created_at)}`}
        </span>
      </div>

      <p className="leading-relaxed text-text">{view.summary}</p>

      <section>
        <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-text-3">Market</h3>
        <p className="leading-relaxed text-text-2">{view.market_view}</p>
      </section>

      <section>
        <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-text-3">Model vs market</h3>
        <p className="leading-relaxed text-text-2">{view.model_vs_market}</p>
      </section>

      {view.key_factors.length > 0 && (
        <section>
          <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-text-3">Key factors</h3>
          <ul className="space-y-1.5">
            {view.key_factors.map((f, i) => (
              <li key={i} className="flex items-start gap-2">
                <span className="mt-0.5">
                  <Direction d={f.direction} />
                </span>
                <span className="flex-1 text-text-2">
                  {f.factor}{" "}
                  <span className="text-xs text-text-3">
                    ({f.direction === "neutral" ? "neutral" : `favours ${f.direction === "favours_a" ? nameA : nameB}`}, {f.importance})
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-text-3">Risk flags</h3>
        {view.risk_flags.length === 0 ? (
          <p className="text-text-3">None raised.</p>
        ) : (
          <ul className="space-y-1.5">
            {view.risk_flags.map((r, i) => (
              <li key={i} className="flex items-start gap-2">
                <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-serious" aria-hidden />
                <span className="text-text-2">
                  <span className="font-medium text-text">{RISK_LABELS[r.type]}:</span> {r.detail}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="rounded-lg bg-surface-2 p-3">
        <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-text-3">Suggested adjustment</h3>
        {adj ? (
          <>
            <p className="text-text">
              <span className="tabular font-semibold">
                {adj.points > 0 ? "+" : ""}
                {adj.points.toFixed(1)} pts
              </span>{" "}
              for {nameA}: {pct(data.model_prob_a)} → {pct(data.adjusted_prob_a)}
            </p>
            <p className="mt-1 text-text-2">{adj.reasoning}</p>
          </>
        ) : (
          <p className="text-text-2">None. The analyst saw no reason to move the model&apos;s number.</p>
        )}
        <p className="mt-2 text-xs text-text-3">
          {data.llm_adjustment_enabled
            ? `Adjustments are switched on, so the displayed probability is ${pct(data.displayed_prob_a)}.`
            : "Not applied. Adjustments stay off until a backtest shows they improve accuracy and calibration."}
        </p>
      </section>

      <Button variant="ghost" size="sm" onClick={onRegenerate}>
        <RefreshCw className="h-4 w-4" aria-hidden /> Regenerate
      </Button>
    </div>
  );
}
