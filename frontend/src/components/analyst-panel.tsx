"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Bot,
  ExternalLink,
  Globe,
  Loader2,
  Minus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from "lucide-react";

import { Badge, Button, Card, CardBody, CardHeader, ErrorState, Skeleton } from "@/components/ui";
import { api, type AnalystResponse, type AnalystView, type ResearchInfo, type RiskType } from "@/lib/api";
import { dateTime, pct } from "@/lib/format";

const RISK_LABELS: Record<RiskType, string> = {
  suspicious_line_movement: "Suspicious line movement",
  small_sample: "Small sample",
  fatigue: "Fatigue",
  missing_data: "Missing data",
  model_market_disagreement: "Model and market disagree",
  other: "Note",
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
  const searches = data && data.web_research_unavailable === null;

  return (
    <Card className="border-ai/30 lg:sticky lg:top-20">
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-ai" aria-hidden /> AI analysis
          </span>
        }
        description="Reads the numbers, the odds, both players' recent matches and (for upcoming live matches) the web."
        action={<AiLabel />}
      />
      <CardBody>
        {!revealed ? (
          <div className="rounded-xl bg-surface-2 p-4 text-center">
            <p className="text-sm font-medium text-text">Hidden until you track a side</p>
            <p className="mt-1 text-sm text-text-2">It discusses SpinEdge&apos;s numbers, which you chose to hide.</p>
            <Button variant="ghost" size="sm" className="mt-2" onClick={onPeek}>
              Show it anyway
            </Button>
          </div>
        ) : error ? (
          <ErrorState error={error} onRetry={() => refetch()} />
        ) : isPending ? (
          <PanelSkeleton />
        ) : generate.isPending ? (
          <div className="space-y-3" aria-live="polite">
            <p className="flex items-center gap-2 text-sm text-text-2">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              {searches ? "Searching the web, then analysing… up to a minute." : "Analysing… about half a minute."}
            </p>
            <PanelSkeleton />
          </div>
        ) : generate.error ? (
          <ErrorState error={generate.error} onRetry={() => generate.mutate(false)} />
        ) : data.status === "none" ? (
          <div className="space-y-3">
            <p className="text-sm text-text-2">
              Get a written analysis: what the odds and line movement say, why SpinEdge and the market differ, recent form
              against strong and weak opponents, and the risks to watch.
            </p>
            <Button onClick={() => generate.mutate(false)}>
              <Sparkles className="h-4 w-4" aria-hidden /> Run analysis
            </Button>
            <p className="flex items-start gap-1.5 text-xs text-text-3">
              <Globe className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
              {searches
                ? "Searches the web first (Google, via Gemini) for news on both players."
                : data.web_research_unavailable}
            </p>
          </div>
        ) : data.status !== "ok" || !data.view ? (
          <div role="alert" className="space-y-3">
            <p className="flex items-start gap-2 text-sm text-text">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-critical" aria-hidden />
              {data.status === "refused" ? "The AI declined to analyse this match." : "The analysis couldn't be completed this time."}
            </p>
            {data.error && <p className="wrap-break-word text-xs text-text-3">{data.error}</p>}
            <Button variant="outline" size="sm" onClick={() => generate.mutate(true)}>
              <RefreshCw className="h-4 w-4" aria-hidden /> Try again
            </Button>
          </div>
        ) : (
          <Analysis data={data} view={data.view} nameA={nameA} nameB={nameB} onRefresh={() => generate.mutate(true)} searches={!!searches} />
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

function Heading({ children }: { children: React.ReactNode }) {
  return <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-text-3">{children}</h3>;
}

function hostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/** Prompt versions that include web research. */
const WEB_PROMPTS = new Set(["analyst/v3", "analyst/v4"]);

function Research({ research, unavailable }: { research: ResearchInfo | null; unavailable: string | null }) {
  if (!research) {
    return (
      <section className="rounded-xl bg-surface-2 p-3">
        <Heading>Web research</Heading>
        <p className="text-text-2">{unavailable ?? "No web research for this match yet."}</p>
      </section>
    );
  }
  return (
    <section className="rounded-xl bg-surface-2 p-3">
      <Heading>
        <span className="inline-flex items-center gap-1.5">
          <Globe className="h-3.5 w-3.5" aria-hidden /> Web research · {dateTime(research.searched_at)}
        </span>
      </Heading>
      <p className="whitespace-pre-line leading-relaxed text-text-2">{research.findings}</p>
      {research.sources.length > 0 && (
        <ul className="mt-3 space-y-1">
          {research.sources.slice(0, 8).map((s) => (
            <li key={s.url}>
              <a
                href={s.url}
                target="_blank"
                rel="noopener noreferrer nofollow"
                className="inline-flex max-w-full items-center gap-1 text-xs text-accent hover:underline"
              >
                <ExternalLink className="h-3 w-3 shrink-0" aria-hidden />
                <span className="truncate">{s.title || hostname(s.url)}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-text-3">Unverified: found by AI web search. Coverage of these leagues is thin.</p>
    </section>
  );
}

function Analysis({
  data,
  view,
  nameA,
  nameB,
  onRefresh,
  searches,
}: {
  data: AnalystResponse;
  view: AnalystView;
  nameA: string;
  nameB: string;
  onRefresh: () => void;
  searches: boolean;
}) {
  const adj = view.suggested_adjustment;
  return (
    <div className="animate-in space-y-5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={view.confidence === "high" ? "good" : view.confidence === "medium" ? "accent" : "warning"}>
          Confidence: {view.confidence}
        </Badge>
        {data.created_at && <span className="text-xs text-text-3">{dateTime(data.created_at)}</span>}
      </div>

      <p className="text-[15px] leading-relaxed text-text">{view.summary}</p>

      {WEB_PROMPTS.has(data.prompt_version) && <Research research={data.research} unavailable={data.web_research_unavailable} />}

      <section>
        <Heading>What the market says</Heading>
        <p className="leading-relaxed text-text-2">{view.market_view}</p>
      </section>

      <section>
        <Heading>SpinEdge vs the market</Heading>
        <p className="leading-relaxed text-text-2">{view.model_vs_market}</p>
      </section>

      {view.key_factors.length > 0 && (
        <section>
          <Heading>Key factors</Heading>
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

      <section>
        <Heading>Risk flags</Heading>
        {view.risk_flags.length === 0 ? (
          <p className="text-text-3">None raised.</p>
        ) : (
          <ul className="space-y-1.5">
            {view.risk_flags.map((r, i) => (
              <li key={i} className="flex items-start gap-2">
                <ShieldAlert
                  className={`mt-0.5 h-3.5 w-3.5 shrink-0 ${r.type === "suspicious_line_movement" ? "text-critical" : "text-serious"}`}
                  aria-hidden
                />
                <span className="text-text-2">
                  <span className="font-medium text-text">{RISK_LABELS[r.type]}:</span> {r.detail}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {adj && (
        <section className="rounded-xl bg-surface-2 p-3">
          <Heading>Suggested adjustment</Heading>
          <p className="text-text">
            <span className="tabular font-semibold">
              {adj.points > 0 ? "+" : ""}
              {adj.points.toFixed(1)} pts
            </span>{" "}
            for {nameA}: {pct(data.model_prob_a)} → {pct(data.adjusted_prob_a)}
          </p>
          <p className="mt-1 text-text-2">{adj.reasoning}</p>
          <p className="mt-2 text-xs text-text-3">
            {data.llm_adjustment_enabled
              ? "Adjustments are switched on for this server."
              : "Not applied to SpinEdge's number: adjustments stay off until testing shows they improve accuracy."}
          </p>
        </section>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
        <span className="text-xs text-text-3">Can be wrong. Not betting advice.</span>
        <Button variant="ghost" size="sm" onClick={onRefresh}>
          <RefreshCw className="h-4 w-4" aria-hidden /> {searches ? "Search again & refresh" : "Refresh"}
        </Button>
      </div>
    </div>
  );
}
