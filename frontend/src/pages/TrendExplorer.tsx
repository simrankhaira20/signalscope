import { useEffect, useState } from "react";
import Plot from "react-plotly.js";
import { api } from "../api";
import { formatMomentum, entityDisplayName } from "../lib/format";
import type { CrossSourceSignal, EntityMomentum, TopicTrendPoint } from "../types";

function plotlyLayout(title: string) {
  return {
    title: { text: title, font: { family: "Source Serif Pro, Georgia, serif", size: 14, color: "#f4f1ea" } },
    paper_bgcolor: "transparent",
    plot_bgcolor: "transparent",
    font: { color: "#9aa3b5", family: "Inter, sans-serif", size: 11 },
    margin: { t: 40, r: 16, l: 48, b: 40 },
    legend: { orientation: "h" as const, y: -0.2 },
    xaxis: { gridcolor: "rgba(255,255,255,0.06)" },
    yaxis: { gridcolor: "rgba(255,255,255,0.06)" },
    height: 340,
  };
}

const PALETTE = ["#d9a15b", "#6e9bd1", "#7fb892", "#e07856", "#b98ad9", "#d98ab9", "#5bc2d9", "#aab06e"];

// Bronze only has systematic, month-by-month coverage from 2026-01-01
// onward (scripts/run_backfill.py backfilled arXiv/OpenAlex through all
// of 2026; see docs/implementation_plan.md Phase 6). A handful of older
// stray points exist (organic hits from un-ranged fetch_since calls),
// but they're sparse single-day outliers, not real coverage of 2025 —
// plotting them stretches the x-axis without showing anything validated.
const CHART_START_DATE = "2026-01-01";

function groupByTopic(points: TopicTrendPoint[]): Record<string, TopicTrendPoint[]> {
  const grouped: Record<string, TopicTrendPoint[]> = {};
  for (const p of points) {
    (grouped[p.topic] ??= []).push(p);
  }
  return grouped;
}

function statusBadgeClass(status: string): string {
  if (status === "measured") return "badge ok";
  if (status === "new_or_insufficient_history") return "badge warn";
  return "badge neutral";
}

export default function TrendExplorer() {
  const [topicTrends, setTopicTrends] = useState<TopicTrendPoint[] | null>(null);
  const [momentum, setMomentum] = useState<EntityMomentum[] | null>(null);
  const [crossSource, setCrossSource] = useState<CrossSourceSignal[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.topicTrends(undefined, CHART_START_DATE), api.entityMomentum(20), api.crossSourceSignals(20)])
      .then(([t, m, c]) => {
        setTopicTrends(t);
        setMomentum(m);
        setCrossSource(c);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  if (error) return <div className="error-state">Could not load trend data ({error}).</div>;
  if (!topicTrends || !momentum || !crossSource) return <div className="loading-state">Loading trends…</div>;

  const grouped = groupByTopic(topicTrends);
  const traces = Object.entries(grouped).map(([topic, points], i) => ({
    x: points.map((p) => p.published_date),
    y: points.map((p) => p.signal_count),
    type: "scatter" as const,
    mode: "lines+markers" as const,
    name: topic,
    line: { color: PALETTE[i % PALETTE.length], width: 2 },
    marker: { size: 4 },
  }));

  return (
    <div>
      <div className="page-header">
        <h2>Trend Explorer</h2>
        <div className="page-subtitle">
          Topic volume over time, entity momentum, and emerging cross-source attention — all computed from
          Gold tables, not live queries per chart.
        </div>
      </div>

      <div className="panel" style={{ marginBottom: 24 }}>
        <h2>Topic Volume Over Time</h2>
        <div className="panel-subtitle">
          Daily signal count per controlled-taxonomy topic (docs/data_model.md), from{" "}
          {CHART_START_DATE} — the start of real month-by-month historical coverage
        </div>
        {traces.length === 0 ? (
          <div className="empty-state">No topic-classified signals yet.</div>
        ) : (
          <Plot
            data={traces}
            layout={plotlyLayout("")}
            config={{ displayModeBar: false, responsive: true }}
            style={{ width: "100%" }}
          />
        )}
      </div>

      <div className="panel-grid">
        <div className="panel">
          <h2>Entity Momentum</h2>
          <div className="panel-subtitle">
            % change vs. the preceding comparable period, relative to the latest date in the corpus
          </div>
          {momentum.length === 0 ? (
            <div className="empty-state">No momentum data yet.</div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Entity</th>
                  <th>Current</th>
                  <th>Preceding</th>
                  <th>Momentum</th>
                </tr>
              </thead>
              <tbody>
                {momentum.map((m) => (
                  <tr key={m.entity_id}>
                    <td>{m.canonical_name}</td>
                    <td>{m.current_period_count}</td>
                    <td>{m.preceding_period_count}</td>
                    <td>
                      <span className={statusBadgeClass(m.momentum_status)}>
                        {formatMomentum(m.momentum_pct, m.momentum_status)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="panel">
          <h2>Cross-Source Emergence</h2>
          <div className="panel-subtitle">
            Entities mentioned by 2+ distinct source families on the same day — a proxy for broad attention,
            not a quality signal
          </div>
          {crossSource.length === 0 ? (
            <div className="empty-state">No cross-source co-occurrences found yet.</div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Entity</th>
                  <th>Date</th>
                  <th>Sources</th>
                </tr>
              </thead>
              <tbody>
                {crossSource.map((c, i) => (
                  <tr key={`${c.entity_id}-${c.published_date}-${i}`}>
                    <td>{c.canonical_name ?? entityDisplayName(c.entity_id)}</td>
                    <td>{c.published_date}</td>
                    <td>{c.sources}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
