import { useState } from "react";
import { api } from "../api";
import { useSignalDetail } from "../hooks/useSignalDetail";
import type { GrowthDiagnostics as GrowthDiagnosticsData } from "../types";
import { SignalDetailPanel } from "./SignalDetailPanel";

// Supporting evidence for a momentum number, expanded on demand so it
// doesn't clutter every momentum row by default. Every field here is a
// real count from the same underlying signals the momentum number came
// from (api/main.py's _growth_diagnostics) -- this component only lays
// it out, it never computes or infers a cause itself.
export function GrowthDiagnosticsToggle({ entityId, topic }: { entityId?: string; topic?: string }) {
  const [expanded, setExpanded] = useState(false);
  const [data, setData] = useState<GrowthDiagnosticsData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const detail = useSignalDetail();

  function toggle() {
    const next = !expanded;
    setExpanded(next);
    if (next && !data && !loading) {
      setLoading(true);
      api
        .growthDiagnostics({ entityId, topic })
        .then(setData)
        .catch((err: Error) => setError(err.message))
        .finally(() => setLoading(false));
    }
  }

  return (
    <div className="growth-diagnostics">
      <button className="pill-button" onClick={toggle}>
        Why this number? {expanded ? "▲" : "▼"}
      </button>
      {expanded && (
        <div className="growth-diagnostics-body">
          {loading && <div className="loading-state">Loading diagnostics…</div>}
          {error && <div className="error-state">Could not load diagnostics ({error}).</div>}
          {data && (
            <>
              {!data.sufficient_evidence && (
                <div className="growth-diagnostics-note">
                  Too few signals in this window to break down further ({data.current_period_count}).
                </div>
              )}
              <div className="growth-diagnostics-note">{data.statistical_note}</div>

              <div className="growth-diagnostics-section">
                <div className="growth-diagnostics-section-title">
                  Source contribution ({data.distinct_source_count} source{data.distinct_source_count === 1 ? "" : "s"})
                </div>
                {data.dominant_source && (
                  <div className="growth-diagnostics-flag">
                    {data.dominant_source} alone accounts for most of this window's volume — a single-source spike,
                    not necessarily a broad trend.
                  </div>
                )}
                <ul className="growth-diagnostics-source-list">
                  {data.source_contribution.map((s) => (
                    <li key={s.source_id}>
                      {s.source_id}: {s.signal_count} ({Math.round(s.share * 100)}%)
                    </li>
                  ))}
                </ul>
              </div>

              {data.single_day_concentration && (
                <div className="growth-diagnostics-flag">
                  {Math.round(data.single_day_concentration.share * 100)}% of this window's volume landed on a
                  single day ({data.single_day_concentration.date}) — check whether this is a sustained increase or
                  a one-day spike.
                </div>
              )}

              {data.backfill_signature && <div className="growth-diagnostics-flag">{data.backfill_signature.note}</div>}

              {data.duplicate_signal_count > 0 && (
                <div className="growth-diagnostics-flag">
                  {data.duplicate_signal_count} additional duplicate record{data.duplicate_signal_count === 1 ? "" : "s"} in
                  this window were excluded from the count above (already collapsed, not double counted).
                </div>
              )}

              {data.sample_signals.length > 0 && (
                <div className="growth-diagnostics-section">
                  <div className="growth-diagnostics-section-title">Sample signals</div>
                  <ul className="growth-diagnostics-sample-list">
                    {data.sample_signals.map((s) => (
                      <li key={s.signal_id}>
                        <button className="link-button" onClick={() => detail.open(s.signal_id)}>
                          {s.title}
                        </button>{" "}
                        <span className="growth-diagnostics-source-tag">{s.source_id}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </div>
      )}
      <SignalDetailPanel selected={detail.selected} loading={detail.loading} error={detail.error} onClose={detail.close} />
    </div>
  );
}
