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
  SignalListResponse,
  SourceDistributionRow,
  TopEntity,
  TopicTrendPoint,
  TrendingTopic,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`);
  if (!res.ok) {
    throw new Error(`${path} -> HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  totals: () => getJson<OverviewTotals>("/api/overview/totals"),
  sourceDistribution: () => getJson<SourceDistributionRow[]>("/api/overview/source_distribution"),
  recentSignals: (limit = 25) => getJson<RecentSignal[]>(`/api/overview/recent_signals?limit=${limit}`),
  topEntities: (limit = 10) => getJson<TopEntity[]>(`/api/overview/top_entities?limit=${limit}`),
  trendingTopics: (limit = 8) => getJson<TrendingTopic[]>(`/api/overview/trending_topics?limit=${limit}`),

  filterOptions: () => getJson<FilterOptions>("/api/filters/options"),

  topicTrends: (topic?: string, dateFrom?: string) => {
    const params = new URLSearchParams();
    if (topic) params.set("topic", topic);
    if (dateFrom) params.set("date_from", dateFrom);
    const qs = params.toString();
    return getJson<TopicTrendPoint[]>(`/api/trends/topics${qs ? `?${qs}` : ""}`);
  },
  entityMomentum: (limit = 20) => getJson<EntityMomentum[]>(`/api/trends/momentum?limit=${limit}`),
  crossSourceSignals: (limit = 20) => getJson<CrossSourceSignal[]>(`/api/trends/cross_source?limit=${limit}`),
  compareEntities: (ids: string[]) => getJson<{ published_date: string; entity_id: string; signal_count: number }[]>(`/api/entities/compare?ids=${ids.join(",")}`),

  searchEntities: (q: string, limit = 20) => getJson<EntitySearchResult[]>(`/api/entities/search?q=${encodeURIComponent(q)}&limit=${limit}`),
  entityProfile: (entityId: string) => getJson<EntityProfile>(`/api/entities/${encodeURIComponent(entityId)}`),

  listSignals: (params: Record<string, string | number | boolean | undefined>) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") query.set(k, String(v));
    });
    return getJson<SignalListResponse>(`/api/signals?${query.toString()}`);
  },

  pipelineRuns: (limit = 100) => getJson<PipelineRun[]>(`/api/operations/runs?limit=${limit}`),
  operationsSummary: () => getJson<OperationsSummary>("/api/operations/summary"),
  qualityHistory: (limit = 50) => getJson<QualityHistory>(`/api/operations/quality?limit=${limit}`),
};
