import { useEffect, useState } from "react";
import { api } from "../api";
import { useFilters } from "../context/FilterContext";
import { sourceColor } from "../lib/colors";
import { formatDate } from "../lib/format";
import type { OverviewTotals, RecentSignal, SourceDistributionRow, TopEntity, TrendingTopic } from "../types";
import "./Overview.css";

interface OverviewData {
  totals: OverviewTotals;
  sourceDistribution: SourceDistributionRow[];
  recentSignals: RecentSignal[];
  topEntities: TopEntity[];
  trendingTopics: TrendingTopic[];
}

function useOverviewData(filters: {
  source: string | null;
  signalType: string | null;
  dateFrom: string | null;
  dateTo: string | null;
}) {
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    // Totals/source-distribution/top-entities/trending-topics are
    // corpus-wide Gold aggregates (recomputed per pipeline run, not per
    // request) — only the Recent Signals feed honors the global filter
    // bar, via the same /api/signals endpoint Signal Explorer uses.
    Promise.all([
      api.totals(),
      api.sourceDistribution(),
      api.listSignals({
        source: filters.source ?? undefined,
        signal_type: filters.signalType ?? undefined,
        date_from: filters.dateFrom ?? undefined,
        date_to: filters.dateTo ?? undefined,
        limit: 25,
      }),
      api.topEntities(10),
      api.trendingTopics(8),
    ])
      .then(([totals, sourceDistribution, signalPage, topEntities, trendingTopics]) => {
        if (cancelled) return;
        setData({ totals, sourceDistribution, recentSignals: signalPage.signals as unknown as RecentSignal[], topEntities, trendingTopics });
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [filters.source, filters.signalType, filters.dateFrom, filters.dateTo]);

  return { data, error, loading };
}

export default function Overview() {
  const { filters } = useFilters();
  const { data, error, loading } = useOverviewData(filters);

  return (
    <div className="overview-page">
      <div className="page-header">
        <h2>Ecosystem Overview</h2>
        <div className="page-subtitle">
          {error ? "API unreachable" : loading ? "Loading live data…" : "Connected · real pipeline data, not fixtures"}
        </div>
      </div>

      {error && (
        <div className="error-state">
          Could not load data from the SignalScope API ({error}). Is <code>uvicorn api.main:app</code> running?
        </div>
      )}
      {loading && !error && <div className="loading-state">Loading signals from the Gold tables…</div>}

      {data && !loading && !error && (
        <>
          <div className="kpi-row">
            <div className="kpi-card">
              <div className="label">Total Signals</div>
              <div className="value">{data.totals.total_signals.toLocaleString()}</div>
              <div className="definition">
                Count of canonical Signal rows across all ingested sources — raw attention volume, not
                deduplicated engagement.
              </div>
            </div>
            <div className="kpi-card">
              <div className="label">Source Families</div>
              <div className="value">{data.totals.source_count}</div>
              <div className="definition">Distinct source families currently contributing signals.</div>
            </div>
            <div className="kpi-card">
              <div className="label">Tracked Entities</div>
              <div className="value">{data.topEntities.length}</div>
              <div className="definition">
                Organizations, models, and products with at least one confirmed mention this run.
              </div>
            </div>
          </div>

          <div className="panel-grid">
            <div className="panel">
              <h2>Source Distribution</h2>
              <div className="panel-subtitle">Share of total signal volume by source family</div>
              {data.sourceDistribution.length === 0 ? (
                <div className="empty-state">No signals ingested yet for this source.</div>
              ) : (
                data.sourceDistribution.map((row) => (
                  <div className="source-bar-row" key={row.source_id}>
                    <div className="source-name">{row.source_id}</div>
                    <div className="source-bar-track">
                      <div
                        className="source-bar-fill"
                        style={{ width: `${Math.max(row.share * 100, 2)}%`, background: sourceColor(row.source_id) }}
                      />
                    </div>
                    <div className="count">{row.signal_count}</div>
                  </div>
                ))
              )}
            </div>

            <div className="panel">
              <h2>Most-Discussed Entities</h2>
              <div className="panel-subtitle">
                Total signal mentions resolved to an entity — attention, not adoption or quality
              </div>
              {data.topEntities.length === 0 ? (
                <div className="empty-state">No entities resolved yet from this run's seed set.</div>
              ) : (
                data.topEntities.map((entity) => (
                  <div className="entity-row" key={entity.entity_id}>
                    <span className="entity-name">{entity.canonical_name}</span>
                    <span className="entity-count">{entity.total_mentions}</span>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="panel-grid">
            <div className="panel">
              <h2>Trending Topics</h2>
              <div className="panel-subtitle">Controlled taxonomy — keyword classification, not adoption signal</div>
              <div className="topic-chip-row">
                {data.trendingTopics.length === 0 ? (
                  <div className="empty-state">No topics classified yet.</div>
                ) : (
                  data.trendingTopics.map((t) => (
                    <span className="topic-chip" key={t.topic}>
                      {t.topic} <span className="topic-chip-count">{t.signal_count}</span>
                    </span>
                  ))
                )}
              </div>
            </div>
            <div className="panel">
              <h2>What this page does not claim</h2>
              <div className="panel-subtitle" style={{ marginBottom: 0 }}>
                These are attention/visibility metrics only. They do not measure adoption, revenue, product
                quality, or market success — see <code>docs/data_model.md</code> for exact definitions.
              </div>
            </div>
          </div>

          <div className="signal-feed">
            <h2>Recent Signals</h2>
            <div className="panel-subtitle">Most recently discovered, deduplicated records across all sources</div>
            {data.recentSignals.length === 0 ? (
              <div className="empty-state">No signals ingested yet. Run scripts/run_ingestion.py.</div>
            ) : (
              data.recentSignals.map((signal) => (
                <div className="signal-item" key={signal.signal_id}>
                  <span
                    className="source-tag"
                    style={{ color: sourceColor(signal.source_id), background: "rgba(255,255,255,0.05)" }}
                  >
                    {signal.source_id}
                  </span>
                  <span className="signal-title">
                    {signal.url ? (
                      <a href={signal.url} target="_blank" rel="noreferrer">
                        {signal.title || "(untitled)"}
                      </a>
                    ) : (
                      signal.title || "(untitled)"
                    )}
                  </span>
                  <span className="signal-meta">
                    {signal.author ?? "—"} · {formatDate(signal.published_at)}
                  </span>
                </div>
              ))
            )}
          </div>

          <div className="footnote">
            All figures on this page come from a live SignalScope pipeline run (Bronze → Silver → Gold), not
            fixture or sample data.
          </div>
        </>
      )}
    </div>
  );
}
