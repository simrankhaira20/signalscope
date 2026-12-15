import { useEffect, useState } from "react";
import { api } from "../api";
import { ErrorState } from "../components/ErrorState";
import { formatDateTime } from "../lib/format";
import type { OperationsSummary, OverviewTotals, PipelineRun, QualityHistory, SourceFreshness } from "../types";

function statusBadge(status: string, recordsFetched?: number) {
  if (status === "success") {
    // A successful run that fetched zero new records (the source has
    // nothing new right now) looks identical to a failure if the badge
    // just says "success" with no count next to it -- distinguishing
    // them was one of the concrete asks for this page.
    if (recordsFetched === 0) return <span className="badge neutral">success · 0 new</span>;
    return <span className="badge ok">success{recordsFetched !== undefined ? ` · ${recordsFetched} new` : ""}</span>;
  }
  if (status === "failed") return <span className="badge error">failed</span>;
  return <span className="badge neutral">{status}</span>;
}

function freshnessLabel(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
  return `${Math.round(seconds / 86400)}d ago`;
}

const METRIC_TOOLTIPS: Record<string, string> = {
  "Entity resolution coverage":
    "Share of canonical signals with at least one confirmed (non-candidate) entity link. Measures extraction coverage, not entity importance.",
  "Candidate match rate":
    "Share of all entity links (across every signal) that are low-confidence 'candidate' matches awaiting review, not confirmed links.",
  "Duplicate signal_ids":
    "Count of signal_id values appearing more than once in Silver. Should always be 0 — signal_id is meant to be a unique key; a nonzero value means the ID-generation or dedup step has a real bug, not an expected condition.",
  "Null URL rate": "Share of signals with no source URL recorded. A source-quality issue, not a classification confidence measure.",
  "Schema check": "Passes only when duplicate_signal_ids = 0, future_published_at_count = 0, and every required field (signal_id, source_id, source_item_id, signal_type, title, discovered_at) is non-null for every row. No partial-credit threshold — any one violation fails the whole check.",
};

function MetricRow({ label, value }: { label: string; value: React.ReactNode }) {
  const tooltip = METRIC_TOOLTIPS[label];
  return (
    <tr>
      <td title={tooltip} style={tooltip ? { cursor: "help", borderBottom: "1px dotted var(--text-tertiary)" } : undefined}>
        {label}
      </td>
      <td>{value}</td>
    </tr>
  );
}

export default function DataOperations() {
  const [summary, setSummary] = useState<OperationsSummary | null>(null);
  const [runs, setRuns] = useState<PipelineRun[] | null>(null);
  const [quality, setQuality] = useState<QualityHistory | null>(null);
  const [freshness, setFreshness] = useState<SourceFreshness[] | null>(null);
  const [totals, setTotals] = useState<OverviewTotals | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    setError(null);
    Promise.all([api.operationsSummary(), api.pipelineRuns(50), api.qualityHistory(20), api.sourceFreshness(), api.totals()])
      .then(([s, r, q, f, t]) => {
        setSummary(s);
        setRuns(r);
        setQuality(q);
        setFreshness(f.sources);
        setTotals(t);
      })
      .catch((err: Error) => setError(err.message));
  }, [retryKey]);

  if (error) return <ErrorState message={`Could not load operations data (${error}).`} onRetry={() => setRetryKey((k) => k + 1)} />;
  if (!summary || !runs || !quality || !freshness || !totals) {
    return <div className="loading-state">Loading pipeline run history…</div>;
  }

  const latest = quality.latest;
  const signalsIngestedSinceReport = latest ? totals.total_signals - latest.total_signals : 0;
  const allSources = Array.from(
    new Set([...Object.keys(summary.latest_run_per_source), ...freshness.map((f) => f.source_id)])
  ).sort();

  return (
    <div>
      <div className="page-header">
        <h2>Data Operations</h2>
        <div className="page-subtitle">
          Real execution metadata from the ingestion and data-quality pipeline — no simulated metrics.
        </div>
      </div>

      <div className="kpi-row">
        <div className="kpi-card">
          <div className="label">Logged Runs</div>
          <div className="value">{summary.total_runs_logged}</div>
          <div className="definition">Total connector invocations recorded in pipeline_runs.jsonl.</div>
        </div>
        <div className="kpi-card">
          <div className="label">Success / Failure</div>
          <div className="value">
            {summary.success_count} / {summary.failure_count}
          </div>
          <div className="definition">Isolated per-connector outcomes — one source failing never blocks others.</div>
        </div>
        <div className="kpi-card">
          <div className="label">Ingestion Freshness</div>
          <div className="value">{freshnessLabel(latest?.freshness_seconds)}</div>
          <div className="definition">
            Time since the most recently <em>discovered</em> (ingested) signal, as of the last quality run — not
            the same as when that content was originally published.
          </div>
        </div>
      </div>

      <div className="panel" style={{ marginBottom: 24 }}>
        <h2>Connector Status Per Source</h2>
        <div className="panel-subtitle">
          Three different "latest" dates, deliberately distinct: an attempt can fail while a prior success still
          stands, and either can be older than the content itself was published.
        </div>
        <table className="data-table">
          <thead>
            <tr>
              <th>Source</th>
              <th>Latest Attempt</th>
              <th>Latest Success</th>
              <th>Latest Published Signal</th>
            </tr>
          </thead>
          <tbody>
            {allSources.map((sourceId) => {
              const attempt = summary.latest_run_per_source[sourceId];
              const success = summary.latest_success_per_source[sourceId];
              const freshnessRow = freshness.find((f) => f.source_id === sourceId);
              return (
                <tr key={sourceId}>
                  <td style={{ textTransform: "capitalize" }}>{sourceId}</td>
                  <td>
                    {attempt ? (
                      <>
                        {statusBadge(attempt.status, attempt.records_fetched)}
                        <div style={{ fontSize: 11, color: "var(--text-tertiary)", marginTop: 3 }}>
                          {formatDateTime(attempt.logged_at)}
                        </div>
                        {attempt.status === "failed" && attempt.error && (
                          <div className="run-error-text" title={attempt.error}>
                            {attempt.error.length > 90 ? `${attempt.error.slice(0, 90)}…` : attempt.error}
                          </div>
                        )}
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>
                    {success ? (
                      <>
                        {success.records_fetched} records
                        <div style={{ fontSize: 11, color: "var(--text-tertiary)", marginTop: 3 }}>
                          {formatDateTime(success.logged_at)}
                        </div>
                      </>
                    ) : (
                      <span className="badge error">never succeeded</span>
                    )}
                  </td>
                  <td>
                    {freshnessRow ? (
                      <>
                        {freshnessRow.latest_published_date}
                        <div style={{ fontSize: 11, color: "var(--text-tertiary)", marginTop: 3 }}>
                          {freshnessRow.days_stale === 0 ? "today" : `${freshnessRow.days_stale}d stale`}
                        </div>
                      </>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="panel-grid">
        <div className="panel">
          <h2>Data Quality — Latest Report</h2>
          <div className="panel-subtitle">
            {latest ? (
              <>
                As of {formatDateTime(latest.run_at)} — a point-in-time snapshot from the last data_quality_checks
                run, not a live query.
                {signalsIngestedSinceReport > 0 && (
                  <> {signalsIngestedSinceReport} more signal{signalsIngestedSinceReport === 1 ? "" : "s"} ingested since.</>
                )}
              </>
            ) : (
              "Measured against the Silver signals table, not simulated"
            )}
          </div>
          {latest ? (
            <table className="data-table">
              <tbody>
                <MetricRow label="Total signals (at report time)" value={latest.total_signals} />
                <MetricRow label="Duplicate signal_ids" value={latest.duplicate_signal_id_count ?? "—"} />
                <MetricRow
                  label="Null URL rate"
                  value={latest.null_url_rate !== undefined ? `${(latest.null_url_rate * 100).toFixed(1)}%` : "—"}
                />
                <MetricRow
                  label="Null published_at rate"
                  value={
                    latest.null_published_at_rate !== undefined ? `${(latest.null_published_at_rate * 100).toFixed(1)}%` : "—"
                  }
                />
                <MetricRow label="Future-dated published_at" value={latest.future_published_at_count ?? "—"} />
                <MetricRow
                  label="Entity resolution coverage"
                  value={
                    latest.entity_resolution_coverage !== undefined
                      ? `${(latest.entity_resolution_coverage * 100).toFixed(1)}%`
                      : "—"
                  }
                />
                <MetricRow
                  label="Candidate match rate"
                  value={latest.candidate_match_rate !== undefined ? `${(latest.candidate_match_rate * 100).toFixed(1)}%` : "—"}
                />
                <MetricRow label="Schema check" value={latest.schema_check_passed ? statusBadge("success") : statusBadge("failed")} />
              </tbody>
            </table>
          ) : (
            <div className="empty-state">No quality report yet. Run the data_quality_checks DAG.</div>
          )}
          {quality.history.length > 1 && (
            <div style={{ marginTop: 18 }}>
              <div className="panel-subtitle" style={{ marginBottom: 8 }}>
                Recent report history
              </div>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Total signals</th>
                    <th>Schema check</th>
                  </tr>
                </thead>
                <tbody>
                  {quality.history.slice(0, 6).map((h, i) => (
                    <tr key={i}>
                      <td>{formatDateTime(h.run_at)}</td>
                      <td>{h.total_signals}</td>
                      <td>{h.schema_check_passed ? statusBadge("success") : statusBadge("failed")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="panel">
          <h2>Recent Pipeline Runs</h2>
          <div className="panel-subtitle">Chronological log of connector executions</div>
          {runs.length === 0 ? (
            <div className="empty-state">No runs logged yet.</div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Source</th>
                  <th>Status</th>
                  <th>Logged At</th>
                </tr>
              </thead>
              <tbody>
                {runs.slice(0, 12).map((r, i) => (
                  <tr key={i}>
                    <td style={{ textTransform: "capitalize" }}>{r.source_id}</td>
                    <td>{statusBadge(r.status, r.records_fetched)}</td>
                    <td>{formatDateTime(r.logged_at)}</td>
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
