import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import Plot from "react-plotly.js";
import { api } from "../api";
import { ErrorState } from "../components/ErrorState";
import { GrowthBadge } from "../components/GrowthBadge";
import { GrowthDiagnosticsToggle } from "../components/GrowthDiagnostics";
import { useFilters } from "../context/FilterContext";
import { entityDisplayName } from "../lib/format";
import type { CrossSourceSignal, EntityMomentum, TopicMomentum, TopicTrendPoint } from "../types";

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

const DEFAULT_TOPIC_COUNT = 5;

type RangeOption = "30d" | "90d" | "6m" | "all";
const RANGE_DAYS: Record<RangeOption, number | null> = { "30d": 30, "90d": 90, "6m": 182, all: null };

type ViewMode = "volume" | "change";

interface ChartTrace {
  x: string[];
  y: (number | null)[];
  type: "scatter";
  mode: "lines" | "lines+markers";
  name: string;
  line: { color: string; width: number; dash?: "dot" };
  marker: { size: number };
  connectgaps: boolean;
  hovertemplate: string;
  customdata?: string[];
  showlegend?: boolean;
}

function groupByTopic(points: TopicTrendPoint[]): Record<string, TopicTrendPoint[]> {
  const grouped: Record<string, TopicTrendPoint[]> = {};
  for (const p of points) {
    (grouped[p.topic] ??= []).push(p);
  }
  return grouped;
}

// Gold only has rows for (date, topic) pairs that actually had at least
// one classified signal -- there's no zero-filled row for a quiet day.
// Day-over-day % change is only meaningful between two *consecutive*
// calendar days that both have a row; a gap of several days (the topic
// went quiet, not "fell to zero and we don't know when") is left as a
// break in the line rather than interpolated or treated as -100%.
function addDays(dateStr: string, n: number): string {
  const d = new Date(`${dateStr}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

function daysBetween(a: string, b: string): number {
  return Math.round((new Date(`${b}T00:00:00Z`).getTime() - new Date(`${a}T00:00:00Z`).getTime()) / 86400000);
}

// Zero-fills a topic's series against every date the CORPUS had any
// confirmed signal on (api.dailyCoverage, gold_signal_daily) -- a date
// missing from gold_topic_trends is otherwise ambiguous between "this
// topic had zero mentions that day" (a real, meaningful zero) and "the
// corpus has no coverage at all that day" (before systematic backfill,
// or an outage) -- those need different treatment, and plotting only
// the non-zero points (the previous behavior) drew a straight line
// connecting distant real points across real coverage gaps, implying a
// smooth trend that was never actually observed.
function densifyAgainstCoverage(points: TopicTrendPoint[], coverageDates: string[]): { x: string[]; y: (number | null)[] } {
  const countByDate = new Map(points.map((p) => [p.published_date, p.signal_count]));
  const x: string[] = [];
  const y: (number | null)[] = [];
  for (let i = 0; i < coverageDates.length; i++) {
    const date = coverageDates[i];
    x.push(date);
    y.push(countByDate.get(date) ?? 0);
    const next = coverageDates[i + 1];
    if (next && daysBetween(date, next) > 1) {
      // Force a visual break immediately after the last day the corpus
      // actually had coverage, rather than let Plotly draw a line
      // straight through the uncovered gap to the next real point.
      x.push(addDays(date, 1));
      y.push(null);
    }
  }
  return { x, y };
}

// A 7-day *calendar* window, averaged only over days the corpus had
// coverage for (a day with no coverage is excluded from the average
// entirely, not counted as zero -- counting it as zero would understate
// the average using data that was never observed).
function rollingAverage(x: string[], y: (number | null)[]): (number | null)[] {
  return x.map((date, i) => {
    let sum = 0;
    let count = 0;
    for (let j = i; j >= 0 && daysBetween(x[j], date) < 7; j--) {
      if (y[j] !== null) {
        sum += y[j]!;
        count += 1;
      }
    }
    return count > 0 ? Math.round((sum / count) * 10) / 10 : null;
  });
}

function toDayOverDayChange(points: TopicTrendPoint[]): { x: string[]; y: (number | null)[] } {
  const x: string[] = [];
  const y: (number | null)[] = [];
  for (let i = 1; i < points.length; i++) {
    const prev = points[i - 1];
    const curr = points[i];
    const prevDate = new Date(prev.published_date);
    const currDate = new Date(curr.published_date);
    const dayGap = Math.round((currDate.getTime() - prevDate.getTime()) / 86400000);
    x.push(curr.published_date);
    if (dayGap === 1 && prev.signal_count > 0) {
      y.push(Math.round(((curr.signal_count - prev.signal_count) / prev.signal_count) * 1000) / 10);
    } else {
      y.push(null);
    }
  }
  return { x, y };
}

export default function TrendExplorer() {
  const navigate = useNavigate();
  const { setFilter } = useFilters();
  const [topicTrends, setTopicTrends] = useState<TopicTrendPoint[] | null>(null);
  const [coverageDates, setCoverageDates] = useState<string[] | null>(null);
  const [momentum, setMomentum] = useState<EntityMomentum[] | null>(null);
  const [topicMomentum, setTopicMomentum] = useState<TopicMomentum[] | null>(null);
  const [crossSource, setCrossSource] = useState<CrossSourceSignal[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedTopics, setSelectedTopics] = useState<Set<string> | null>(null);
  const [range, setRange] = useState<RangeOption>("all");
  const [view, setView] = useState<ViewMode>("volume");
  const [showRollingAvg, setShowRollingAvg] = useState(false);
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    setError(null);
    Promise.all([
      api.topicTrends(undefined, CHART_START_DATE),
      api.dailyCoverage(CHART_START_DATE),
      api.entityMomentum(20),
      api.topicMomentum(20),
      api.crossSourceSignals(20),
    ])
      .then(([t, cov, m, tm, c]) => {
        setTopicTrends(t);
        setCoverageDates(cov);
        setMomentum(m);
        setTopicMomentum(tm);
        setCrossSource(c);
      })
      .catch((err: Error) => setError(err.message));
  }, [retryKey]);

  const grouped = useMemo(() => (topicTrends ? groupByTopic(topicTrends) : {}), [topicTrends]);

  const topicsByVolume = useMemo(
    () =>
      Object.entries(grouped)
        .map(([topic, points]) => ({ topic, total: points.reduce((s, p) => s + p.signal_count, 0) }))
        .sort((a, b) => b.total - a.total),
    [grouped]
  );

  // Defaults to the top 5 topics by volume the first time data loads, but
  // once the user has toggled anything, their selection is never silently
  // reset by a re-render.
  useEffect(() => {
    if (selectedTopics === null && topicsByVolume.length > 0) {
      setSelectedTopics(new Set(topicsByVolume.slice(0, DEFAULT_TOPIC_COUNT).map((t) => t.topic)));
    }
  }, [topicsByVolume, selectedTopics]);

  const latestDate = useMemo(() => {
    if (!topicTrends || topicTrends.length === 0) return null;
    return topicTrends.reduce((max, p) => (p.published_date > max ? p.published_date : max), topicTrends[0].published_date);
  }, [topicTrends]);

  const rangeStartDate = useMemo(() => {
    const days = RANGE_DAYS[range];
    if (days === null || !latestDate) return CHART_START_DATE;
    const d = new Date(latestDate);
    d.setDate(d.getDate() - days);
    const cutoff = d.toISOString().slice(0, 10);
    return cutoff > CHART_START_DATE ? cutoff : CHART_START_DATE;
  }, [range, latestDate]);

  if (error) return <ErrorState message={`Could not load trend data (${error}).`} onRetry={() => setRetryKey((k) => k + 1)} />;
  if (!topicTrends || !coverageDates || !momentum || !topicMomentum || !crossSource || selectedTopics === null) {
    return <div className="loading-state">Loading trends…</div>;
  }

  const visibleTopics = topicsByVolume.filter((t) => selectedTopics.has(t.topic));
  const visibleCoverageDates = coverageDates.filter((d) => d >= rangeStartDate);
  const traces: ChartTrace[] = visibleTopics.flatMap(({ topic }): ChartTrace[] => {
    const points = grouped[topic].filter((p) => p.published_date >= rangeStartDate);
    const color = PALETTE[topicsByVolume.findIndex((t) => t.topic === topic) % PALETTE.length];
    if (view === "change") {
      const { x, y } = toDayOverDayChange(points);
      return [
        {
          x,
          y,
          type: "scatter" as const,
          mode: "lines+markers" as const,
          name: topic,
          line: { color, width: 2 },
          marker: { size: 4 },
          connectgaps: false,
          hovertemplate: "%{x}<br>%{y}%% day-over-day<extra>%{fullData.name}</extra>",
        },
      ];
    }
    const { x, y } = densifyAgainstCoverage(points, visibleCoverageDates);
    const volumeTrace = {
      x,
      y,
      type: "scatter" as const,
      mode: "lines+markers" as const,
      name: topic,
      line: { color, width: 2 },
      marker: { size: 4 },
      connectgaps: false,
      hovertemplate: "%{x}<br>%{y} signals<extra>%{fullData.name}</extra>",
      customdata: x.map(() => topic),
    };
    if (!showRollingAvg) return [volumeTrace];
    return [
      volumeTrace,
      {
        x,
        y: rollingAverage(x, y),
        type: "scatter" as const,
        mode: "lines" as const,
        name: `${topic} (7d avg)`,
        line: { color, width: 1.5, dash: "dot" as const },
        marker: { size: 0 },
        connectgaps: false,
        hovertemplate: "%{x}<br>%{y} signals (7d avg)<extra>%{fullData.name}</extra>",
        showlegend: false,
      },
    ];
  });

  function handlePlotClick(evt: { points?: { x?: string; customdata?: string; data?: { name?: string } }[] }) {
    const point = evt.points?.[0];
    const topic = point?.customdata ?? point?.data?.name;
    if (!point?.x || !topic) return;
    // Jump to Signal Explorer pre-filtered to the exact topic and day the
    // user clicked, so "what made this spike" is one click away instead
    // of a manual re-filter -- the global date filter carries the day
    // over, and Signal Explorer's own URL param carries the topic.
    setFilter("dateFrom", point.x);
    setFilter("dateTo", point.x);
    navigate(`/signals?topic=${encodeURIComponent(topic)}`);
  }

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
          Daily signal count per controlled-taxonomy topic (docs/data_model.md), from {CHART_START_DATE} — the
          start of real month-by-month historical coverage. A day the corpus had activity on but this topic had
          none plots as a real 0; a break in the line is a day the corpus itself has no recorded coverage for at
          all, not a true zero. Topic classification is keyword-based — it measures mention volume, not adoption
          or demand. Click a point to see the signals behind it.
        </div>

        <div className="trend-controls">
          <div className="topic-chip-row">
            {topicsByVolume.map(({ topic, total }) => {
              const active = selectedTopics.has(topic);
              return (
                <button
                  key={topic}
                  className={`pill-button ${active ? "active" : ""}`}
                  onClick={() =>
                    setSelectedTopics((prev) => {
                      const next = new Set(prev);
                      if (next.has(topic)) next.delete(topic);
                      else next.add(topic);
                      return next;
                    })
                  }
                >
                  {topic} <span style={{ opacity: 0.6 }}>{total}</span>
                </button>
              );
            })}
          </div>
          <div className="trend-controls-row">
            <div className="segmented-control">
              {(["30d", "90d", "6m", "all"] as RangeOption[]).map((r) => (
                <button key={r} className={range === r ? "active" : ""} onClick={() => setRange(r)}>
                  {r === "30d" ? "30 days" : r === "90d" ? "90 days" : r === "6m" ? "6 months" : "All time"}
                </button>
              ))}
            </div>
            <div className="segmented-control">
              <button className={view === "volume" ? "active" : ""} onClick={() => setView("volume")}>
                Volume
              </button>
              <button className={view === "change" ? "active" : ""} onClick={() => setView("change")}>
                % change
              </button>
            </div>
            {view === "volume" && (
              <label className="landscape-checkbox">
                <input type="checkbox" checked={showRollingAvg} onChange={(e) => setShowRollingAvg(e.target.checked)} /> 7-day
                rolling average (dotted, alongside raw daily counts)
              </label>
            )}
          </div>
        </div>

        {traces.length === 0 ? (
          <div className="empty-state">
            {selectedTopics.size === 0 ? "No topics selected — toggle one above." : "No topic-classified signals yet."}
          </div>
        ) : (
          <Plot
            data={traces}
            layout={plotlyLayout("")}
            config={{ displayModeBar: false, responsive: true }}
            style={{ width: "100%" }}
            onClick={handlePlotClick}
          />
        )}
      </div>

      <div className="panel-grid">
        <div className="panel">
          <h2>Entity Momentum</h2>
          <div className="panel-subtitle">
            % change vs. the preceding 7-day period, anchored to each entity's own most recent signal — not one
            shared date across every entity, since sources update on different cadences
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
                    <td>
                      <Link to={`/entities/${m.entity_id}`} className="entity-name-link">
                        {m.canonical_name}
                      </Link>
                    </td>
                    <td>{m.current_period_count}</td>
                    <td>{m.preceding_period_count}</td>
                    <td>
                      <GrowthBadge category={m.growth_category} label={m.growth_label} />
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
                    <td>
                      <Link to={`/entities/${c.entity_id}`} className="entity-name-link">
                        {c.canonical_name ?? entityDisplayName(c.entity_id)}
                      </Link>
                    </td>
                    <td>{c.published_date}</td>
                    <td>{c.sources}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      <div className="panel" style={{ marginTop: 24 }}>
        <h2>Topic Momentum</h2>
        <div className="panel-subtitle">
          Same current-vs-preceding comparison as Entity Momentum, computed per topic. A large percentage against a
          small preceding count is labeled "low baseline," not "rising" — expand a row to see what's contributing to
          the current window.
        </div>
        {topicMomentum.length === 0 ? (
          <div className="empty-state">No topic momentum data yet.</div>
        ) : (
          <table className="data-table">
            <thead>
              <tr>
                <th>Topic</th>
                <th>Current</th>
                <th>Preceding</th>
                <th>Category</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {topicMomentum.map((tm) => (
                <tr key={tm.topic}>
                  <td>
                    <Link to={`/signals?topic=${encodeURIComponent(tm.topic)}`} className="entity-name-link">
                      {tm.topic}
                    </Link>
                  </td>
                  <td>{tm.current_period_count}</td>
                  <td>{tm.preceding_period_count}</td>
                  <td>
                    <GrowthBadge category={tm.growth_category} label={tm.growth_label} />
                  </td>
                  <td>{tm.current_period_count > 0 && <GrowthDiagnosticsToggle topic={tm.topic} />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
