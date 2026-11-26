"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";

import { useToast } from "@/components/toast";
import { api, type MatchSummary } from "@/lib/api";
import { useFan, type Side } from "@/lib/fan-store";
import { displayName, odds, pct, signedPct } from "@/lib/format";
import { expectedReturn, scorecard, scorePick, type ScoredPick } from "@/lib/scoring";

/** Dataset info: id (namespaces the fan's data), clock and whether the model has predictions. */
export function useHealth() {
  return useQuery({ queryKey: ["health"], queryFn: api.health, staleTime: 5 * 60_000, retry: 1 });
}

/** The fan's saved data for the dataset being served. */
export function useFanState() {
  const health = useHealth();
  const fan = useFan(health.data?.dataset_id);
  return { health, fan, now: health.data?.now };
}

const CHUNK = 200;

/** Every pick, scored against the latest results, plus the scorecard. */
export function useScoredPicks() {
  const { fan, health } = useFanState();
  const ids = useMemo(() => fan.picks.map((p) => p.matchId).sort((a, b) => a - b), [fan.picks]);
  const results = useQuery({
    queryKey: ["pick-matches", health.data?.dataset_id, ids],
    enabled: fan.ready && ids.length > 0,
    queryFn: async () => {
      const chunks: number[][] = [];
      for (let i = 0; i < ids.length; i += CHUNK) chunks.push(ids.slice(i, i + CHUNK));
      const lists = await Promise.all(chunks.map((c) => api.matches({ ids: c, limit: CHUNK })));
      return new Map(lists.flatMap((l) => l.items).map((m) => [m.id, m]));
    },
  });
  const scored: ScoredPick[] = useMemo(
    () => fan.picks.map((p) => scorePick(p, results.data?.get(p.matchId))),
    [fan.picks, results.data],
  );
  return {
    ready: fan.ready && (ids.length === 0 || !results.isPending),
    error: results.error,
    refetch: results.refetch,
    scored,
    card: scorecard(scored),
  };
}

/** Pick a winner for a match, with feedback. Returns undefined while the fan's data is loading. */
export function usePickAction() {
  const { fan, health } = useFanState();
  const toast = useToast();
  const qc = useQueryClient();
  const datasetId = health.data?.dataset_id;

  return useCallback(
    (m: MatchSummary, side: Side) => {
      if (!fan.ready || m.state !== "upcoming") return;
      const previous = fan.pickFor(m.id);
      const price = side === "A" ? m.odds_a : m.odds_b;
      fan.makePick({
        matchId: m.id,
        side,
        probA: m.prob_a,
        source: m.prob_source,
        odds: price,
        marketA: m.market_prob_a,
        playerA: m.player_a.name,
        playerB: m.player_b.name,
        startTime: m.start_time,
        competition: m.competition,
      });
      if (!previous) api.interest(m.id).catch(() => {});
      qc.invalidateQueries({ queryKey: ["pick-matches", datasetId] });

      const name = displayName(side === "A" ? m.player_a.name : m.player_b.name);
      const p = m.prob_a === null ? null : side === "A" ? m.prob_a : 1 - m.prob_a;
      const ev = m.prob_source === "model" ? expectedReturn(m.prob_a, side, price) : null;
      const at = price ? ` at ${odds(price)}` : " (no price available)";
      const verdict =
        p === null
          ? "SpinEdge has no prediction for this match yet."
          : ev === null
            ? `SpinEdge gives ${name} ${pct(p)}. No value check: ${m.prob_source === "rating" ? "this is a rating estimate, not the model" : "no odds for this match"}.`
            : ev > 0
              ? `SpinEdge gives ${name} ${pct(p)}; the price implies ${pct(1 / (price as number))}. Expected return ${signedPct(ev)} per unit.`
              : `Careful: SpinEdge gives ${name} ${pct(p)}, but the price implies ${pct(1 / (price as number))}. Expected return ${signedPct(ev)}.`;
      toast.show({
        title: previous ? `Changed to ${name}${at}` : `Tracking ${name}${at}`,
        body: verdict,
        action: previous ? undefined : { label: "Undo", onClick: () => fan.removePick(m.id) },
      });
    },
    [fan, toast, qc, datasetId],
  );
}
