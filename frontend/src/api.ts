import type {
  CrossSourceSignal,
  EntityMomentum,
  EntityProfile,
  EntitySearchResult,
  FilterOptions,
  OperationsSummary,
  OverviewTotals,
  PipelineRun,
  QualityHistory,
  RecentSignal,
  SignalDetail,
  SignalListResponse,
  SourceDistributionRow,
  SourceFreshness,
  TopEntity,
  TopicTrendPoint,
  TrendingTopic,
} from "./types";

// No default: a production build must set this explicitly. Falling
// back to localhost here used to mean a misconfigured prod build would
// silently try to call a developer's own machine instead of failing at
// build/boot time where the mistake is obvious.
const API_BASE = import.meta.env.VITE_API_BASE ?? (import.meta.env.DEV ? "http://localhost:8000" : "");

if (!API_BASE && !import.meta.env.DEV) {
  // eslint-disable-next-line no-console
  console.error("VITE_API_BASE is not set — every API call will fail. Set it in the production build environment.");
}

type QueryValue = string | number | boolean | undefined | null;

// Every endpoint with query params builds them the same way, via
// URLSearchParams, instead of some methods hand-interpolating template
// strings (which skips encoding entirely for things like
// compareEntities' comma-joined ids) while others used URLSearchParams
// — one consistent, always-encoded path for every call.
function buildQuery(params: Record<string, QueryValue>): string {
  const query = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") query.set(k, String(v));
  }
  const qs = query.toString();
  return qs ? `?${qs}` : "";
}

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, { signal });
  if (!res.ok) {
    throw new Error(`${path} -> HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  totals: (signal?: AbortSignal) => getJson<OverviewTotals>("/api/overview/totals", signal),
  sourceDistribution: (signal?: AbortSignal) =>
    getJson<SourceDistributionRow[]>("/api/overview/source_distribution", signal),
  recentSignals: (limit = 25, signal?: AbortSignal) =>
    getJson<RecentSignal[]>(`/api/overview/recent_signals${buildQuery({ limit })}`, signal),
  topEntities: (limit = 10, signal?: AbortSignal) =>
    getJson<TopEntity[]>(`/api/overview/top_entities${buildQuery({ limit })}`, signal),
  trendingTopics: (limit = 8, signal?: AbortSignal) =>
    getJson<TrendingTopic[]>(`/api/overview/trending_topics${buildQuery({ limit })}`, signal),

  filterOptions: (signal?: AbortSignal) => getJson<FilterOptions>("/api/filters/options", signal),

  topicTrends: (topic?: string, dateFrom?: string, signal?: AbortSignal) =>
    getJson<TopicTrendPoint[]>(`/api/trends/topics${buildQuery({ topic, date_from: dateFrom })}`, signal),
  entityMomentum: (limit = 20, signal?: AbortSignal) =>
    getJson<EntityMomentum[]>(`/api/trends/momentum${buildQuery({ limit })}`, signal),
  crossSourceSignals: (limit = 20, signal?: AbortSignal) =>
    getJson<CrossSourceSignal[]>(`/api/trends/cross_source${buildQuery({ limit })}`, signal),
  compareEntities: (ids: string[], signal?: AbortSignal) =>
    getJson<{ published_date: string; entity_id: string; signal_count: number }[]>(
      `/api/entities/compare${buildQuery({ ids: ids.join(",") })}`,
      signal
    ),

  searchEntities: (q: string, limit = 20, signal?: AbortSignal) =>
    getJson<EntitySearchResult[]>(`/api/entities/search${buildQuery({ q, limit })}`, signal),
  entityProfile: (entityId: string, signal?: AbortSignal) =>
    getJson<EntityProfile>(`/api/entities/${encodeURIComponent(entityId)}`, signal),

  listSignals: (params: Record<string, QueryValue>, signal?: AbortSignal) =>
    getJson<SignalListResponse>(`/api/signals${buildQuery(params)}`, signal),
  signalDetail: (signalId: string, signal?: AbortSignal) =>
    getJson<SignalDetail>(`/api/signals/${encodeURIComponent(signalId)}`, signal),

  pipelineRuns: (limit = 100, signal?: AbortSignal) =>
    getJson<PipelineRun[]>(`/api/operations/runs${buildQuery({ limit })}`, signal),
  operationsSummary: (signal?: AbortSignal) => getJson<OperationsSummary>("/api/operations/summary", signal),
  qualityHistory: (limit = 50, signal?: AbortSignal) =>
    getJson<QualityHistory>(`/api/operations/quality${buildQuery({ limit })}`, signal),
  sourceFreshness: (signal?: AbortSignal) =>
    getJson<{ sources: SourceFreshness[]; checked_at: string }>("/api/health/freshness", signal),
};
