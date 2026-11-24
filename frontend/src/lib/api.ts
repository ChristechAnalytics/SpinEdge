/**
 * Typed client for the SpinEdge API. Types mirror backend/src/spinedge/api/schemas.py.
 * Probabilities are for player A (0–1); edges are probability points (0.05 = 5 points).
 */

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8077").replace(/\/$/, "");

export type PlayerRef = { id: number; name: string };

export type MatchSummary = {
  id: number;
  start_time: string;
  competition: string;
  status: string;
  player_a: PlayerRef;
  player_b: PlayerRef;
  winner: "A" | "B" | null;
  sets_a: number | null;
  sets_b: number | null;
  model_prob_a: number | null;
  market_prob_a: number | null;
  edge_a: number | null;
};

export type MatchList = {
  items: MatchSummary[];
  total: number;
  competitions: string[];
  dataset: string;
};

export type SetScore = { number: number; points_a: number; points_b: number };

export type OddsPoint = {
  bookmaker: string;
  kind: string;
  captured_at: string;
  odds_a: number;
  odds_b: number;
  fair_prob_a: number;
};

export type FactorRow = {
  key: string;
  label: string;
  value_a: number | null;
  value_b: number | null;
  format: "rating" | "pct" | "count" | "days";
  favours: "A" | "B" | "even" | null;
};

export type HeadToHeadMatch = { id: number; start_time: string; winner_name: string | null; score: string | null };

export type Prediction = {
  match_id: number;
  model_prob_a: number | null;
  elo_prob_a: number;
  market_open_prob_a: number | null;
  market_latest_prob_a: number | null;
  edge_a: number | null;
  displayed_prob_a: number | null;
  llm_adjustment_enabled: boolean;
};

export type MatchDetail = {
  match: MatchSummary;
  best_of: number;
  sets: SetScore[];
  prediction: Prediction;
  factors: FactorRow[];
  odds: OddsPoint[];
  head_to_head: HeadToHeadMatch[];
  dataset: string;
};

export type PlayerProfile = {
  player: PlayerRef;
  elo: number;
  matches_played: number;
  wins: number;
  losses: number;
  win_rate: number | null;
  set_win_pct: number | null;
  form_last10: boolean[];
  rating_history: { time: string; elo: number }[];
  recent_matches: {
    id: number;
    start_time: string;
    opponent: PlayerRef;
    won: boolean | null;
    score: string | null;
    status: string;
  }[];
};

export type TrackRecord = {
  dataset: string;
  matches: number;
  metrics: { name: string; label: string; log_loss: number; brier: number; accuracy: number; ece: number }[];
  calibration: { model: string; mean_pred: number; observed: number; count: number }[];
  roi: { time: string; cumulative_profit: number; bets: number }[];
  betting: {
    bets: number;
    roi: number | null;
    roi_ci_low: number | null;
    roi_ci_high: number | null;
    clv: number | null;
    max_drawdown: number;
    edge_threshold: number;
  } | null;
  history: {
    id: number;
    start_time: string;
    player_a: string;
    player_b: string;
    model_prob_a: number;
    market_prob_a: number | null;
    a_won: boolean;
  }[];
};

export type AnalystView = {
  summary: string;
  market_view: string;
  model_vs_market: string;
  key_factors: { factor: string; direction: "favours_a" | "favours_b" | "neutral"; importance: "low" | "medium" | "high" }[];
  risk_flags: {
    type:
      | "suspicious_line_movement"
      | "small_sample"
      | "fatigue"
      | "missing_data"
      | "model_market_disagreement"
      | "other";
    detail: string;
  }[];
  confidence: "low" | "medium" | "high";
  suggested_adjustment: { points: number; reasoning: string } | null;
};

export type AnalystResponse = {
  match_id: number;
  ai_generated: true;
  status: "ok" | "refused" | "invalid" | "error" | "none";
  provider: string;
  model: string;
  prompt_version: string;
  created_at: string | null;
  view: AnalystView | null;
  error: string | null;
  model_prob_a: number | null;
  adjusted_prob_a: number | null;
  displayed_prob_a: number | null;
  llm_adjustment_enabled: boolean;
  as_of_minutes: number;
};

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(`Can't reach the SpinEdge API at ${API_URL}. Is \`spinedge serve\` running?`, 0);
  }
  if (!response.ok) {
    let detail = response.statusText;
    try {
      detail = (await response.json()).detail ?? detail;
    } catch {}
    throw new ApiError(typeof detail === "string" ? detail : JSON.stringify(detail), response.status);
  }
  return response.json() as Promise<T>;
}

export type MatchFilters = {
  status?: "upcoming" | "completed" | "all";
  competition?: string;
  date_from?: string;
  date_to?: string;
  search?: string;
  with_prediction?: boolean;
  limit?: number;
  offset?: number;
};

function query(params: Record<string, string | number | boolean | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const api = {
  matches: (f: MatchFilters) => request<MatchList>(`/matches${query(f)}`),
  match: (id: number) => request<MatchDetail>(`/matches/${id}`),
  player: (id: number) => request<PlayerProfile>(`/players/${id}`),
  trackRecord: (historyLimit = 200) => request<TrackRecord>(`/track-record${query({ history_limit: historyLimit })}`),
  analysis: (id: number) => request<AnalystResponse>(`/analyst/${id}`),
  generateAnalysis: (id: number, refresh = false) =>
    request<AnalystResponse>(`/analyst/${id}${query({ refresh: refresh || undefined })}`, { method: "POST" }),
};
