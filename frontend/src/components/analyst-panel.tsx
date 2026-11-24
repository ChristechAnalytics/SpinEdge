"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, ArrowRight, Bot, Info, Loader2, Minus, RefreshCw, Sparkles } from "lucide-react";

import { Badge, Button, Card, CardBody, CardHeader, ErrorState, Skeleton } from "@/components/ui";
import { api, type AnalystView, type RiskType } from "@/lib/api";
import { dateTime } from "@/lib/format";

/** Fan-facing labels. Betting-only flag types (from older prompts) are never shown. */
const NOTE_LABELS: Partial<Record<RiskType, string>> = {
  small_sample: "Limited data",
  fatigue: "Fatigue",
  missing_data: "Missing data",
  other: "Worth knowing",
};

function AiLabel() {
  return (
    <Badge tone="ai">
      <Bot className="h-3 w-3" aria-hidden /> AI-generated
    </Badge>
  );
}

export function AnalystPanel({
  matchId,
  nameA,
  nameB,
  revealed,
  onPeek,
}: {
  matchId: number;
  nameA: string;
  nameB: string;
  revealed: boolean;
  onPeek: () => void;
}) {
  const qc = useQueryClient();
  const key = ["analysis", matchId];
  const { data, error, isPending, refetch } = useQuery({ queryKey: key, queryFn: () => api.analysis(matchId) });
  const generate = useMutation({
    mutationFn: (refresh: boolean) => api.generateAnalysis(matchId, refresh),
    onSuccess: (result) => qc.setQueryData(key, result),
  });

  return (
    <Card className="border-ai/30 lg:sticky lg:top-20">
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-ai" aria-hidden /> Match preview
          </span>
        }
        description="A short read of the matchup, written by AI from SpinEdge's data."
        action={<AiLabel />}
      />
      <CardBody>
        {!revealed ? (
          <div className="rounded-xl bg-surface-2 p-4 text-center">
            <p className="text-sm font-medium text-text">Pick first, then read the preview</p>
            <p className="mt-1 text-sm text-text-2">It explains SpinEdge&apos;s call, so it would give the game away.</p>
            <Button variant="ghost" size="sm" className="mt-2" onClick={onPeek}>
              Read it anyway
            </Button>
          </div>
        ) : error ? (
          <ErrorState error={error} onRetry={() => refetch()} />
        ) : isPending ? (
          <PanelSkeleton />
        ) : generate.isPending ? (
          <div className="space-y-3" aria-live="polite">
            <p className="flex items-center gap-2 text-sm text-text-2">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> Writing the preview… this takes about half a minute.
            </p>
            <PanelSkeleton />
          </div>
        ) : generate.error ? (
          <ErrorState error={generate.error} onRetry={() => generate.mutate(false)} />
        ) : data.status === "none" ? (
          <div className="space-y-3">
            <p className="text-sm text-text-2">
              Get a plain-English preview: how the two players match up, why SpinEdge leans the way it does, and what to
              keep in mind.
            </p>
            <Button onClick={() => generate.mutate(false)}>
              <Sparkles className="h-4 w-4" aria-hidden /> Write a preview
            </Button>
            <p className="text-xs text-text-3">
              Uses only SpinEdge&apos;s stats for this match. Takes about 30 seconds; saved for everyone after that.
            </p>
          </div>
        ) : data.status !== "ok" || !data.view ? (
          <div role="alert" className="space-y-3">
            <p className="flex items-start gap-2 text-sm text-text">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-critical" aria-hidden />
              {data.status === "refused" ? "The AI declined to write this preview." : "The preview couldn't be written this time."}
            </p>
            <Button variant="outline" size="sm" onClick={() => generate.mutate(true)}>
              <RefreshCw className="h-4 w-4" aria-hidden /> Try again
            </Button>
          </div>
        ) : (
          <Preview view={data.view} nameA={nameA} nameB={nameB} createdAt={data.created_at} />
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

function Direction({ d, nameA, nameB }: { d: "favours_a" | "favours_b" | "neutral"; nameA: string; nameB: string }) {
  if (d === "neutral") return <Minus className="h-3.5 w-3.5 text-text-3" aria-label="neutral" />;
  return d === "favours_a" ? (
    <ArrowLeft className="h-3.5 w-3.5 text-player-a" aria-label={`favours ${nameA}`} />
  ) : (
    <ArrowRight className="h-3.5 w-3.5 text-player-b" aria-label={`favours ${nameB}`} />
  );
}

function Preview({ view, nameA, nameB, createdAt }: { view: AnalystView; nameA: string; nameB: string; createdAt: string | null }) {
  const notes = view.risk_flags.filter((r) => NOTE_LABELS[r.type]);
  return (
    <div className="animate-in space-y-5 text-sm">
      <p className="text-[15px] leading-relaxed text-text">{view.summary}</p>

      <section>
        <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-text-3">How they match up</h3>
        <p className="leading-relaxed text-text-2">{view.market_view}</p>
      </section>

      <section>
        <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-text-3">Why SpinEdge leans this way</h3>
        <p className="leading-relaxed text-text-2">{view.model_vs_market}</p>
      </section>

      {view.key_factors.length > 0 && (
        <section>
          <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-text-3">Key factors</h3>
          <ul className="space-y-1.5">
            {view.key_factors.map((f, i) => (
              <li key={i} className="flex items-start gap-2">
                <span className="mt-0.5">
                  <Direction d={f.direction} nameA={nameA} nameB={nameB} />
                </span>
                <span className="flex-1 text-text-2">
                  {f.factor}{" "}
                  <span className="text-xs text-text-3">
                    ({f.direction === "neutral" ? "neutral" : f.direction === "favours_a" ? nameA : nameB}, {f.importance})
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {notes.length > 0 && (
        <section>
          <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-text-3">Things to keep in mind</h3>
          <ul className="space-y-1.5">
            {notes.map((r, i) => (
              <li key={i} className="flex items-start gap-2">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-text-3" aria-hidden />
                <span className="text-text-2">
                  <span className="font-medium text-text">{NOTE_LABELS[r.type]}:</span> {r.detail}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <p className="flex flex-wrap items-center gap-2 border-t border-border pt-3 text-xs text-text-3">
        <Badge tone={view.confidence === "high" ? "good" : view.confidence === "medium" ? "accent" : "warning"}>
          {view.confidence === "high" ? "Solid data" : view.confidence === "medium" ? "Decent data" : "Thin data"}
        </Badge>
        {createdAt && <span>Written {dateTime(createdAt)}</span>}
      </p>
    </div>
  );
}
