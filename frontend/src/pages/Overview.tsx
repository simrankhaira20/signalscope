import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ErrorState } from "../components/ErrorState";
import { GrowthBadge } from "../components/GrowthBadge";
import { useFilters } from "../context/FilterContext";
import { sourceColor } from "../lib/colors";
import { formatDate } from "../lib/format";
import type {
  CrossSourceSignal,
  EntityMomentum,
  OperationsSummary,
  OverviewTotals,
  RecentSignal,
  SourceDistributionRow,
  TopEntity,
  TrendingTopic,
} from "../types";
import "./Overview.css";

interface OverviewData {
  totals: OverviewTotals;
  sourceDistribution: SourceDistributionRow[];
  recentSignals: RecentSignal[];
  topEntities: TopEntity[];
  trendingTopics: TrendingTopic[];
  momentum: EntityMomentum[];
  opsSummary: OperationsSummary;
  crossSource: CrossSourceSignal[];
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
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    // Totals/source-distribution/top-entities/trending-topics/momentum are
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
      api.entityMomentum(50),
      api.operationsSummary(),
      api.crossSourceSignals(10),
    ])
      .then(([totals, sourceDistribution, signalPage, topEntities, trendingTopics, momentum, opsSummary, crossSource]) => {
        if (cancelled) return;
        setData({
          totals,
          sourceDistribution,
          recentSignals: signalPage.signals as unknown as RecentSignal[],
          topEntities,
          trendingTopics,
          momentum,
          opsSummary,
          crossSource,
        });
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
  }, [filters.source, filters.signalType, filters.dateFrom, filters.dateTo, retryKey]);

  return { data, error, loading, retry: () => setRetryKey((k) => k + 1) };
}

interface Insight {
  key: string;
  label: string;
  headline: string;
  detail: string;
  to: string;
  category?: EntityMomentum["growth_category"];
  categoryLabel?: string;
}

// A category qualifies as the headline "attention change" insight in
// this priority order -- a genuinely evidenced trend always outranks a
// bigger-looking but unreliable percentage. "declining"/"stable" are
// included too (there's nothing to hide if the biggest real signal is a
// decline), but "insufficient_history" never is: there's no change to
// report yet. See processing/analytics/growth.py for where these
// categories and their thresholds come from -- this ranking is a
// read of that classification, not a second one.
const GROWTH_INSIGHT_PRIORITY: Record<string, number> = {
  sustained_growth: 0,
  rising: 1,
  declining: 2,
  low_baseline: 3,
  stable: 4,
};

// Every insight here is a direct read of an existing Gold table or
// operational log row -- nothing summarized, scored, or generated. If a
// category has no real signal to show (e.g. no source is currently
// failing), it's simply omitted rather than padded out.
function deriveInsights(data: OverviewData): Insight[] {
  const insights: Insight[] = [];

  // "early_signal" and "insufficient_history" entities have no
  // week-over-week comparison to rank by priority/magnitude -- they get
  // their own "New or emerging" card below instead of competing here.
  const best = [...data.momentum]
    .filter((m) => m.growth_category in GROWTH_INSIGHT_PRIORITY && m.current_period_count > 0)
    .sort((a, b) => {
      const priorityDiff = GROWTH_INSIGHT_PRIORITY[a.growth_category] - GROWTH_INSIGHT_PRIORITY[b.growth_category];
      if (priorityDiff !== 0) return priorityDiff;
      const changeA = a.current_period_count - a.preceding_period_count;
      const changeB = b.current_period_count - b.preceding_period_count;
      return changeB - changeA;
    })[0];
  if (best) {
    insights.push({
      key: "attention-change",
      label: "Attention change",
      headline: best.canonical_name,
      // growth_explanation already states the counts, the percentage,
      // and why the category applies -- reusing it directly instead of
      // re-deriving a headline percentage here.
      detail: best.growth_explanation,
      to: `/entities/${best.entity_id}`,
      category: best.growth_category,
      categoryLabel: best.growth_label,
    });
  }

  const emerging = [...data.momentum]
    .filter((m) => m.growth_category === "early_signal")
    .sort((a, b) => b.current_period_count - a.current_period_count)[0];
  if (emerging) {
    insights.push({
      key: "emerging",
      label: "New or emerging",
      headline: emerging.canonical_name,
      detail: emerging.growth_explanation,
      to: `/entities/${emerging.entity_id}`,
      category: emerging.growth_category,
      categoryLabel: emerging.growth_label,
    });
  }

  const crossSourceTop = data.crossSource[0];
  if (crossSourceTop) {
    insights.push({
      key: "cross-source",
      label: "Cross-source attention",
      headline: `${crossSourceTop.canonical_name} appeared in ${crossSourceTop.source_count} source families on ${crossSourceTop.published_date}`,
      detail: `Sources: ${crossSourceTop.sources}. Same-day coverage across independent source families, not a quality signal.`,
      to: `/entities/${crossSourceTop.entity_id}`,
    });
  }

  const failingSources = Object.entries(data.opsSummary.latest_run_per_source).filter(
    ([, run]) => run.status === "failed"
  );
  if (failingSources.length > 0) {
    const [sourceId, run] = failingSources[0];
    insights.push({
      key: "ingestion",
      label: "Ingestion issue",
      headline: `${sourceId}'s latest run failed`,
      detail: `${failingSources.length} of ${Object.keys(data.opsSummary.latest_run_per_source).length} sources' most recent run failed${run.error ? `: ${run.error.slice(0, 120)}` : ""}. Other sources are unaffected — failures are isolated per connector.`,
      to: "/operations",
    });
  }

  return insights;
}

export default function Overview() {
  const { filters } = useFilters();
  const { data, error, loading, retry } = useOverviewData(filters);

  return (
    <div className="overview-page">
      <div className="page-header">
        <h2>Ecosystem Overview</h2>
        <div className="page-subtitle">
          {error ? "API unreachable" : loading ? "Loading live data…" : "Connected · real pipeline data, not fixtures"}
        </div>
      </div>

      {error && (
        <ErrorState
          message={`Could not load data from the SignalScope API (${error}). Is uvicorn api.main:app running?`}
          onRetry={retry}
        />
      )}
      {loading && !error && <div className="loading-state">Loading signals from the Gold tables…</div>}

      {data && !loading && !error && (
        <>
          <div className="kpi-row">
            <Link to="/signals" className="kpi-card kpi-card-clickable">
              <div className="label">Total Signals</div>
              <div className="value">{data.totals.canonical_signals.toLocaleString()}</div>
              <div className="definition">
                Canonical signals (duplicates collapsed to one record each) — raw attention volume, not
                adoption or quality.
                {data.totals.duplicate_count > 0 && (
                  <>
                    {" "}
                    {data.totals.total_signals.toLocaleString()} records were ingested in total;{" "}
                    {data.totals.duplicate_count} were collapsed as duplicates of an existing signal.
                  </>
                )}
              </div>
            </Link>
            <div className="kpi-card">
              <div className="label">Source Families</div>
              <div className="value">{data.totals.source_count}</div>
              <div className="definition">Distinct source families currently contributing signals.</div>
            </div>
            <Link to="/entities" className="kpi-card kpi-card-clickable">
              <div className="label">Tracked Entities</div>
              <div className="value">{data.topEntities.length}</div>
              <div className="definition">
                Organizations, models, and products with at least one confirmed mention this run.
              </div>
            </Link>
          </div>

          {(() => {
            const insights = deriveInsights(data);
            return insights.length > 0 ? (
              <div className="panel" style={{ marginBottom: 24 }}>
                <h2>What Changed Recently</h2>
                <div className="panel-subtitle">
                  Observations computed directly from Gold tables and pipeline run logs — not a generated summary
                </div>
                <div className="insight-grid">
                  {insights.map((insight) => (
                    <Link to={insight.to} className="insight-card" key={insight.key}>
                      <span className="insight-label-row">
                        <span className="insight-label">{insight.label}</span>
                        {insight.category && insight.categoryLabel && (
                          <GrowthBadge category={insight.category} label={insight.categoryLabel} />
                        )}
                      </span>
                      <span className="insight-headline">{insight.headline}</span>
                      <span className="insight-detail">{insight.detail}</span>
                    </Link>
                  ))}
                </div>
              </div>
            ) : null;
          })()}

          <div className="panel-grid">
            <div className="panel">
              <h2>Source Distribution</h2>
              <div className="panel-subtitle">Share of total signal volume by source family — click to filter Signal Explorer</div>
              {data.sourceDistribution.length === 0 ? (
                <div className="empty-state">No signals ingested yet for this source.</div>
              ) : (
                data.sourceDistribution.map((row) => (
                  <Link to={`/signals?source=${row.source_id}`} className="source-bar-row source-bar-row-clickable" key={row.source_id}>
                    <div className="source-name">{row.source_id}</div>
                    <div className="source-bar-track">
                      <div
                        className="source-bar-fill"
                        style={{ width: `${Math.max(row.share * 100, 2)}%`, background: sourceColor(row.source_id) }}
                      />
                    </div>
                    <div className="count">{row.signal_count}</div>
                  </Link>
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
                  <Link to={`/entities/${entity.entity_id}`} className="entity-row entity-row-clickable" key={entity.entity_id}>
                    <span className="entity-name">{entity.canonical_name}</span>
                    <span className="entity-count">{entity.total_mentions}</span>
                  </Link>
                ))
              )}
            </div>
          </div>

          <div className="panel-grid">
            <div className="panel">
              <h2>Trending Topics</h2>
              <div className="panel-subtitle">Controlled taxonomy — keyword classification, not adoption signal. Click a topic to see its signals.</div>
              <div className="topic-chip-row">
                {data.trendingTopics.length === 0 ? (
                  <div className="empty-state">No topics classified yet.</div>
                ) : (
                  data.trendingTopics.map((t) => (
                    <Link to={`/signals?topic=${encodeURIComponent(t.topic)}`} className="topic-chip topic-chip-clickable" key={t.topic}>
                      {t.topic} <span className="topic-chip-count">{t.signal_count}</span>
                    </Link>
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
