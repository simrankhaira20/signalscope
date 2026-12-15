import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { ErrorState } from "../components/ErrorState";
import { SignalDetailPanel } from "../components/SignalDetailPanel";
import { useFilters } from "../context/FilterContext";
import { useSignalDetail } from "../hooks/useSignalDetail";
import { sourceColor } from "../lib/colors";
import { formatDate } from "../lib/format";
import type { FilterOptions, SignalListItem, SignalListResponse } from "../types";

const PAGE_SIZE = 20;
type SortKey = "newest" | "oldest" | "source";

// Sorting is implemented client-side over the current page of results,
// not a new backend sort parameter: the backend only ever orders by
// discovered_at DESC (ingestion recency). "Oldest"/"source" reorder what
// was fetched rather than requesting a different ordering from the API,
// which keeps this a frontend-only change with no backend contract edit.
function applySort(signals: SignalListItem[], sort: SortKey): SignalListItem[] {
  if (sort === "oldest") return [...signals].reverse();
  if (sort === "source") return [...signals].sort((a, b) => a.source_id.localeCompare(b.source_id));
  return signals;
}

export default function SignalExplorer() {
  const { filters, setFilter } = useFilters();
  const [searchParams, setSearchParams] = useSearchParams();
  const topic = searchParams.get("topic");
  const entityId = searchParams.get("entity_id");
  const entityName = searchParams.get("entity_name");
  const q = searchParams.get("q") ?? "";
  const sort = (searchParams.get("sort") as SortKey) ?? "newest";

  const [options, setOptions] = useState<FilterOptions | null>(null);
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<SignalListResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [retryKey, setRetryKey] = useState(0);
  const detail = useSignalDetail();

  // A source arriving via ?source= (e.g. clicked from Overview's source
  // distribution bar) is applied to the global filter bar, not kept as a
  // separate local value — one source of truth for "source", shared with
  // every other page, instead of a page-local copy that could drift from it.
  useEffect(() => {
    const urlSource = searchParams.get("source");
    if (urlSource && urlSource !== filters.source) {
      setFilter("source", urlSource);
      const next = new URLSearchParams(searchParams);
      next.delete("source");
      setSearchParams(next, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    api.filterOptions().then(setOptions).catch(() => setOptions(null));
  }, []);

  useEffect(() => {
    setOffset(0);
  }, [filters.source, filters.signalType, filters.dateFrom, filters.dateTo, topic, entityId, q]);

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
          entity_id: entityId ?? undefined,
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
  }, [filters.source, filters.signalType, filters.dateFrom, filters.dateTo, topic, entityId, q, offset, retryKey]);

  function setParam(key: string, value: string | null) {
    const next = new URLSearchParams(searchParams);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "entity_id" && key !== "entity_name") next.delete("entity_name");
    setSearchParams(next);
  }

  const totalPages = data ? Math.ceil(data.total / PAGE_SIZE) : 0;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;
  const sortedSignals = data ? applySort(data.signals, sort) : [];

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
          onChange={(e) => setParam("q", e.target.value || null)}
          style={{ marginBottom: 14 }}
        />
        {options && (
          <div className="topic-chip-row" style={{ marginBottom: entityId ? 10 : 0 }}>
            <button className={`pill-button ${topic === null ? "active" : ""}`} onClick={() => setParam("topic", null)}>
              All topics
            </button>
            {options.topics.map((t) => (
              <button key={t} className={`pill-button ${topic === t ? "active" : ""}`} onClick={() => setParam("topic", t)}>
                {t}
              </button>
            ))}
          </div>
        )}
        {entityId && (
          <div className="active-entity-filter">
            Filtered to entity: <strong>{entityName ?? entityId}</strong>
            <button className="clear-btn" onClick={() => setParam("entity_id", null)}>
              Clear
            </button>
          </div>
        )}
      </div>

      {error && <ErrorState message={`Could not load signals (${error}).`} onRetry={() => setRetryKey((k) => k + 1)} />}
      {loading && !error && <div className="loading-state">Loading signals…</div>}

      {data && !loading && !error && (
        <div className="signal-feed">
          <div className="signal-feed-header">
            <div className="panel-subtitle" style={{ marginBottom: 0 }}>
              {data.total.toLocaleString()} matching signals
            </div>
            <div className="sort-control">
              <label htmlFor="sort-select">Sort</label>
              <select id="sort-select" value={sort} onChange={(e) => setParam("sort", e.target.value)}>
                <option value="newest">Newest first</option>
                <option value="oldest">Oldest first</option>
                <option value="source">Source</option>
              </select>
            </div>
          </div>
          {data.signals.length === 0 ? (
            <div className="empty-state">No signals match these filters.</div>
          ) : (
            sortedSignals.map((s) => (
              <button
                className="signal-item signal-item-clickable"
                key={s.signal_id}
                style={{ gridTemplateColumns: "90px 1fr 70px 140px" }}
                onClick={() => detail.open(s.signal_id)}
              >
                <span className="source-tag" style={{ color: sourceColor(s.source_id), background: "rgba(255,255,255,0.05)" }}>
                  {s.source_id}
                </span>
                <span className="signal-title">{s.title || "(untitled)"}</span>
                <span style={{ fontSize: 11, color: "var(--text-tertiary)" }}>
                  {s.duplicate_count > 1 ? `${s.duplicate_count} dupes` : ""}
                </span>
                <span className="signal-meta">
                  {s.author ?? "—"} · {formatDate(s.published_at)}
                </span>
              </button>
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

      <SignalDetailPanel
        selected={detail.selected}
        loading={detail.loading}
        error={detail.error}
        onClose={detail.close}
        onTopicClick={(t) => {
          detail.close();
          setParam("topic", t);
        }}
      />
    </div>
  );
}
