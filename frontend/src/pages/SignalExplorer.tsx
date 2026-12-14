import { useEffect, useState } from "react";
import { api } from "../api";
import { useFilters } from "../context/FilterContext";
import { sourceColor } from "../lib/colors";
import { formatDate } from "../lib/format";
import type { FilterOptions, SignalListResponse } from "../types";

const PAGE_SIZE = 20;

export default function SignalExplorer() {
  const { filters } = useFilters();
  const [options, setOptions] = useState<FilterOptions | null>(null);
  const [topic, setTopic] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<SignalListResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.filterOptions().then(setOptions).catch(() => setOptions(null));
  }, []);

  useEffect(() => {
    setOffset(0);
  }, [filters.source, filters.signalType, filters.dateFrom, filters.dateTo, topic, q]);

  useEffect(() => {
    // Typing in the search box (q) re-fires this on every keystroke with
    // no debounce, so without cancellation an earlier, slower request
    // (e.g. for "G") could resolve after a later one (e.g. "GPT") and
    // overwrite the screen with stale results for what's no longer in
    // the search box. AbortController both cancels the superseded
    // request and lets the cleanup-aborted fetch's rejection be told
    // apart from a real error below.
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .listSignals(
        {
          source: filters.source ?? undefined,
          signal_type: filters.signalType ?? undefined,
          date_from: filters.dateFrom ?? undefined,
          date_to: filters.dateTo ?? undefined,
          topic: topic ?? undefined,
          q: q || undefined,
          limit: PAGE_SIZE,
          offset,
        },
        controller.signal
      )
      .then(setData)
      .catch((err: Error) => {
        if (err.name === "AbortError") return;
        setError(err.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [filters.source, filters.signalType, filters.dateFrom, filters.dateTo, topic, q, offset]);

  const totalPages = data ? Math.ceil(data.total / PAGE_SIZE) : 0;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <div>
      <div className="page-header">
        <h2>Signal Explorer</h2>
        <div className="page-subtitle">
          Every canonical signal, filterable and searchable — duplicates are grouped, never deleted.
        </div>
      </div>

      <div className="panel" style={{ marginBottom: 20 }}>
        <input
          className="search-input"
          placeholder="Search signal titles…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          style={{ marginBottom: 14 }}
        />
        {options && (
          <div className="topic-chip-row">
            <button className={`pill-button ${topic === null ? "active" : ""}`} onClick={() => setTopic(null)}>
              All topics
            </button>
            {options.topics.map((t) => (
              <button key={t} className={`pill-button ${topic === t ? "active" : ""}`} onClick={() => setTopic(t)}>
                {t}
              </button>
            ))}
          </div>
        )}
      </div>

      {error && <div className="error-state">Could not load signals ({error}).</div>}
      {loading && !error && <div className="loading-state">Loading signals…</div>}

      {data && !loading && !error && (
        <div className="signal-feed">
          <div className="panel-subtitle">{data.total.toLocaleString()} matching signals</div>
          {data.signals.length === 0 ? (
            <div className="empty-state">No signals match these filters.</div>
          ) : (
            data.signals.map((s) => (
              <div className="signal-item" key={s.signal_id} style={{ gridTemplateColumns: "90px 1fr 70px 140px" }}>
                <span className="source-tag" style={{ color: sourceColor(s.source_id), background: "rgba(255,255,255,0.05)" }}>
                  {s.source_id}
                </span>
                <span className="signal-title">
                  {s.url ? (
                    <a href={s.url} target="_blank" rel="noreferrer">
                      {s.title || "(untitled)"}
                    </a>
                  ) : (
                    s.title || "(untitled)"
                  )}
                </span>
                <span style={{ fontSize: 11, color: "var(--text-tertiary)" }}>
                  {s.duplicate_count > 1 ? `${s.duplicate_count} dupes` : ""}
                </span>
                <span className="signal-meta">
                  {s.author ?? "—"} · {formatDate(s.published_at)}
                </span>
              </div>
            ))
          )}

          <div className="pagination">
            <span>
              Page {currentPage} of {Math.max(totalPages, 1)}
            </span>
            <div style={{ display: "flex", gap: 8 }}>
              <button disabled={offset === 0} onClick={() => setOffset(Math.max(offset - PAGE_SIZE, 0))}>
                Previous
              </button>
              <button disabled={currentPage >= totalPages} onClick={() => setOffset(offset + PAGE_SIZE)}>
                Next
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
