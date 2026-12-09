import type { OverviewTotals, RecentSignal, SourceDistributionRow, TopEntity } from "./types";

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
};
