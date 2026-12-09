import { useEffect, useState } from "react";
import "./App.css";
import { api } from "./api";
import type { OverviewTotals, RecentSignal, SourceDistributionRow, TopEntity } from "./types";

const SOURCE_COLORS: Record<string, string> = {
  gdelt: "var(--source-gdelt)",
  huggingface: "var(--source-huggingface)",
  github: "var(--source-github)",
  hackernews: "var(--source-hackernews)",
};

interface OverviewData {
  totals: OverviewTotals;
  sourceDistribution: SourceDistributionRow[];
  recentSignals: RecentSignal[];
  topEntities: TopEntity[];
}

function useOverviewData() {
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    Promise.all([
      api.totals(),
      api.sourceDistribution(),
      api.recentSignals(25),
      api.topEntities(10),
    ])
      .then(([totals, sourceDistribution, recentSignals, topEntities]) => {
        if (cancelled) return;
        setData({ totals, sourceDistribution, recentSignals, topEntities });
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
  }, []);

  return { data, error, loading };
}

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  } catch {
    return "—";
  }
}

function App() {
  const { data, error, loading } = useOverviewData();

  return (
    <div className="app">
      <header className="masthead">
        <div>
          <h1>SignalScope</h1>
          <div className="tagline">From scattered signals to ecosystem intelligence — Ecosystem Overview</div>
        </div>
        <div className="status">
          <span className={`status-dot ${error ? "error" : "ok"}`} />
          {error ? "API unreachable" : loading ? "Loading live data…" : "Connected · real pipeline data"}
        </div>
      </header>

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
                Organizations, models, and products resolved from this run's seed alias set (see
                docs/data_model.md).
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
                        style={{
                          width: `${Math.max(row.share * 100, 2)}%`,
                          background: SOURCE_COLORS[row.source_id] ?? "var(--accent)",
                        }}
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
                    <span className="entity-name">{entity.entity_id.replace(/^(org|model|product|technology|topic)-/, "")}</span>
                    <span className="entity-count">{entity.total_mentions}</span>
                  </div>
                ))
              )}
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
                    style={{
                      color: SOURCE_COLORS[signal.source_id] ?? "var(--accent)",
                      background: "rgba(255,255,255,0.05)",
                    }}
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
            fixture or sample data. Metrics shown measure attention and discussion volume only — see
            docs/data_model.md for exact definitions and what these numbers do not imply.
          </div>
        </>
      )}
    </div>
  );
}

export default App;
