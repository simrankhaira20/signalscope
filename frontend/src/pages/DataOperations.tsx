import { useEffect, useState } from "react";
import { api } from "../api";
import { formatDateTime } from "../lib/format";
import type { OperationsSummary, PipelineRun, QualityHistory } from "../types";

function statusBadge(status: string) {
  if (status === "success") return <span className="badge ok">success</span>;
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

export default function DataOperations() {
  const [summary, setSummary] = useState<OperationsSummary | null>(null);
  const [runs, setRuns] = useState<PipelineRun[] | null>(null);
  const [quality, setQuality] = useState<QualityHistory | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.operationsSummary(), api.pipelineRuns(50), api.qualityHistory(20)])
      .then(([s, r, q]) => {
        setSummary(s);
        setRuns(r);
        setQuality(q);
      })
      .catch((err: Error) => setError(err.message));
  }, []);

  if (error) return <div className="error-state">Could not load operations data ({error}).</div>;
  if (!summary || !runs || !quality) return <div className="loading-state">Loading pipeline run history…</div>;

  const latest = quality.latest;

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
          <div className="label">Data Freshness</div>
          <div className="value">{freshnessLabel(latest?.freshness_seconds)}</div>
          <div className="definition">Time since the most recently discovered signal, as of the last quality run.</div>
        </div>
      </div>

      <div className="panel" style={{ marginBottom: 24 }}>
        <h2>Latest Run Per Source</h2>
        <div className="panel-subtitle">Most recent connector execution for each source family</div>
        <table className="data-table">
          <thead>
            <tr>
              <th>Source</th>
              <th>Status</th>
              <th>Records Fetched</th>
              <th>Latency</th>
              <th>Logged At</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(summary.latest_run_per_source).map(([sourceId, run]) => (
              <tr key={sourceId}>
                <td style={{ textTransform: "capitalize" }}>{sourceId}</td>
                <td>{statusBadge(run.status)}</td>
                <td>{run.records_fetched}</td>
                <td>{run.latency_seconds.toFixed(1)}s</td>
                <td>{formatDateTime(run.logged_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="panel-grid">
        <div className="panel">
          <h2>Data Quality — Latest Report</h2>
          <div className="panel-subtitle">Measured against the Silver signals table, not simulated</div>
          {latest ? (
            <table className="data-table">
              <tbody>
                <tr>
                  <td>Total signals</td>
                  <td>{latest.total_signals}</td>
                </tr>
                <tr>
                  <td>Duplicate signal_ids</td>
                  <td>{latest.duplicate_signal_id_count ?? "—"}</td>
                </tr>
                <tr>
                  <td>Null URL rate</td>
                  <td>{latest.null_url_rate !== undefined ? `${(latest.null_url_rate * 100).toFixed(1)}%` : "—"}</td>
                </tr>
                <tr>
                  <td>Null published_at rate</td>
                  <td>
                    {latest.null_published_at_rate !== undefined
                      ? `${(latest.null_published_at_rate * 100).toFixed(1)}%`
                      : "—"}
                  </td>
                </tr>
                <tr>
                  <td>Future-dated published_at</td>
                  <td>{latest.future_published_at_count ?? "—"}</td>
                </tr>
                <tr>
                  <td>Entity resolution coverage</td>
                  <td>
                    {latest.entity_resolution_coverage !== undefined
                      ? `${(latest.entity_resolution_coverage * 100).toFixed(1)}%`
                      : "—"}
                  </td>
                </tr>
                <tr>
                  <td>Candidate match rate</td>
                  <td>{latest.candidate_match_rate !== undefined ? `${(latest.candidate_match_rate * 100).toFixed(1)}%` : "—"}</td>
                </tr>
                <tr>
                  <td>Schema check</td>
                  <td>{latest.schema_check_passed ? statusBadge("success") : statusBadge("failed")}</td>
                </tr>
              </tbody>
            </table>
          ) : (
            <div className="empty-state">No quality report yet. Run the data_quality_checks DAG.</div>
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
                    <td>{statusBadge(r.status)}</td>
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
