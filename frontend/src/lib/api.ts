/**
 * Typed client for the SpinEdge API. Types mirror backend/src/spinedge/api/schemas.py.
 * Probabilities are for player A (0–1). Times are naive UTC ISO strings.
 */

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8077").replace(/\/$/, "");

export type PlayerRef = { id: number; name: string };

export type MatchState = "upcoming" | "awaiting_result" | "finished" | "cancelled";

export type MatchSummary = {
  id: number;
  start_time: string;
  competition: string;
  status: string;
  state: MatchState;
  player_a: PlayerRef;
  player_b: PlayerRef;
  winner: "A" | "B" | null;
  sets_a: number | null;
  sets_b: number | null;
  /** SpinEdge's probability for player A: the model, else the rating estimate. */
  prob_a: number | null;
  prob_source: "model" | "rating" | null;
  /** Margin-free market probability for A (latest pre-start odds, all bookmakers). */
  market_prob_a: number | null;
  /** Model minus market for A, in probability (0.05 = 5 points). */
  edge_a: number | null;
  /** Best latest pre-start price per player across bookmakers. */
  odds_a: number | null;
  odds_b: number | null;
  bookmakers: number | null;
  /** Set when SpinEdge rates a side 3+ points above the market with a positive expected return. */
  value_side: "A" | "B" | null;
  value_edge: number | null;
  value_price: number | null;
  value_ev: number | null;
};

export type MatchList = {
  items: MatchSummary[];
  total: number;
  competitions: string[];
  dataset: string;
  now: string;
};

export type Health = {
  status: string;
  matches: number;
  dataset: string;
  dataset_id: string;
  live: boolean;
  now: string;
  has_model: boolean;
};

export type SetScore = { number: number; points_a: number; points_b: number };

export type FactorRow = {
  key: string;
  label: string;
  value_a: number | null;
  value_b: number | null;
  format: "rating" | "pct" | "count" | "days";
  favours: "A" | "B" | "even" | null;
};

export type HeadToHeadMatch = { id: number; start_time: string; winner_name: string | null; score: string | null };

export type OddsPoint = {
  bookmaker: string;
  kind: string;
  captured_at: string;
  odds_a: number;
  odds_b: number;
  fair_prob_a: number;
};

export type MatchDetail = {
  match: MatchSummary;
  best_of: number;
  sets: SetScore[];
  prediction: {
    elo_prob_a: number;
    model_prob_a: number | null;
    market_open_prob_a: number | null;
    market_latest_prob_a: number | null;
    edge_a: number | null;
  };
  factors: FactorRow[];
  odds: OddsPoint[];
  head_to_head: HeadToHeadMatch[];
  dataset: string;
};

export type PlayerRow = {
  id: number;
  name: string;
  elo: number;
  rank: number | null;
  played: number;
  wins: number;
  losses: number;
  win_rate: number | null;
  form: boolean[];
  competition: string;
  last_played: string | null;
  next_match_id: number | null;
  next_match_time: string | null;
};

export type PlayerList = { items: PlayerRow[]; total: number; ranked: number };

export type PlayerProfile = {
  player: PlayerRef;
  rank: number | null;
  ranked_players: number;
  competition: string;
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
  upcoming: MatchSummary[];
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
  confidence_bands: { low: number; high: number; matches: number; predicted: number; favourite_won: number }[];
};

export type RiskType = "suspicious_line_movement" | "small_sample" | "fatigue" | "missing_data" | "model_market_disagreement" | "other";

export type AnalystView = {
  summary: string;
  /** What the odds say (v3). In the fan preview prompt (v2): "How they match up". */
  market_view: string;
  /** Why model and market differ (v3). In v2: "Why SpinEdge leans this way". */
  model_vs_market: string;
  key_factors: { factor: string; direction: "favours_a" | "favours_b" | "neutral"; importance: "low" | "medium" | "high" }[];
  risk_flags: { type: RiskType; detail: string }[];
  confidence: "low" | "medium" | "high";
  suggested_adjustment: { points: number; reasoning: string } | null;
};

export type ResearchInfo = {
  status: string;
  searched_at: string;
  findings: string | null;
  sources: { title: string; url: string }[];
  queries: string[];
  error: string | null;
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
  llm_adjustment_enabled: boolean;
  research: ResearchInfo | null;
  /** Why web research can't run for this match (null = it can). */
  web_research_unavailable: string | null;
};

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export const OFFLINE_MESSAGE = "SpinEdge can't reach its data right now.";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError(OFFLINE_MESSAGE, 0);
  }
  if (!response.ok) {
    let detail = response.statusText;
    try {
      detail = (await response.json()).detail ?? detail;
    } catch {}
    throw new ApiError(typeof detail === "string" ? detail : JSON.stringify(detail), response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export type MatchFilters = {
  status?: "upcoming" | "pending" | "completed" | "all";
  competition?: string;
  date_from?: string;
  date_to?: string;
  search?: string;
  ids?: number[];
  player_ids?: number[];
  value_only?: boolean;
  limit?: number;
  offset?: number;
};

export type PlayerFilters = {
  search?: string;
  sort?: "rating" | "matches" | "win_rate" | "name";
  ranked_only?: boolean;
  ids?: number[];
  limit?: number;
  offset?: number;
};

type Params = Record<string, string | number | boolean | number[] | undefined>;

function query(params: Params): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === "") continue;
    q.set(k, Array.isArray(v) ? v.join(",") : String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const api = {
  health: () => request<Health>("/health"),
  matches: (f: MatchFilters) => request<MatchList>(`/matches${query(f)}`),
  match: (id: number) => request<MatchDetail>(`/matches/${id}`),
  interest: (id: number) => request<void>(`/matches/${id}/interest`, { method: "POST" }),
  players: (f: PlayerFilters) => request<PlayerList>(`/players${query(f)}`),
  player: (id: number) => request<PlayerProfile>(`/players/${id}`),
  trackRecord: (historyLimit = 100) => request<TrackRecord>(`/track-record${query({ history_limit: historyLimit })}`),
  analysis: (id: number) => request<AnalystResponse>(`/analyst/${id}`),
  generateAnalysis: (id: number, refresh = false) =>
    request<AnalystResponse>(`/analyst/${id}${query({ refresh: refresh || undefined })}`, { method: "POST" }),
};
