import { Link } from "react-router-dom";
import { sourceColor } from "../lib/colors";
import { formatDate, formatDateTime } from "../lib/format";
import type { SignalDetail } from "../types";

export function SignalDetailPanel({
  selected,
  loading,
  error,
  onClose,
  onTopicClick,
}: {
  selected: SignalDetail | null;
  loading: boolean;
  error: string | null;
  onClose: () => void;
  // Optional: when provided, clicking a topic chip filters in place
  // instead of just linking to Signal Explorer (Signal Explorer passes
  // this; pages without a topic filter of their own can omit it).
  onTopicClick?: (topic: string) => void;
}) {
  if (!selected && !loading && !error) return null;

  return (
    <div className="detail-panel-backdrop" onClick={onClose}>
      <div className="detail-panel" onClick={(e) => e.stopPropagation()}>
        <button className="detail-panel-close" onClick={onClose} aria-label="Close">
          ×
        </button>
        {loading && <div className="loading-state">Loading signal…</div>}
        {error && <div className="error-state">Could not load signal ({error}).</div>}
        {selected && !loading && (
          <>
            <span className="source-tag" style={{ color: sourceColor(selected.source_id), background: "rgba(255,255,255,0.05)" }}>
              {selected.source_id}
            </span>
            <h2 style={{ marginTop: 10 }}>{selected.title || "(untitled)"}</h2>
            <div className="detail-meta-grid">
              <div>
                <span className="label">Author</span>
                <span>{selected.author ?? "—"}</span>
              </div>
              <div>
                <span className="label">Published</span>
                <span>{formatDate(selected.published_at)}</span>
              </div>
              <div>
                <span className="label">Discovered (ingested)</span>
                <span>{formatDateTime(selected.discovered_at)}</span>
              </div>
              <div>
                <span className="label">Signal type</span>
                <span>{selected.signal_type}</span>
              </div>
            </div>
            {selected.description && (
              <div className="detail-description">
                <span className="label">Description — original source content, not generated</span>
                <p>{selected.description}</p>
              </div>
            )}
            {selected.url && (
              <a className="detail-source-link" href={selected.url} target="_blank" rel="noreferrer">
                View original source ↗
              </a>
            )}

            {selected.entities.length > 0 && (
              <div className="detail-section">
                <span className="label">Extracted entities</span>
                <div className="topic-chip-row">
                  {selected.entities.map((e) => (
                    <Link
                      to={`/entities/${e.entity_id}`}
                      className="topic-chip topic-chip-clickable"
                      key={e.entity_id}
                      title={`${e.match_method} match, ${(e.confidence * 100).toFixed(0)}% confidence`}
                    >
                      {e.canonical_name}
                    </Link>
                  ))}
                </div>
              </div>
            )}

            {selected.topics.length > 0 && (
              <div className="detail-section">
                <span className="label">Topics</span>
                <div className="topic-chip-row">
                  {selected.topics.map((t) =>
                    onTopicClick ? (
                      <button
                        className="topic-chip topic-chip-clickable"
                        key={t.topic}
                        onClick={() => onTopicClick(t.topic)}
                      >
                        {t.topic}
                      </button>
                    ) : (
                      <Link to={`/signals?topic=${encodeURIComponent(t.topic)}`} className="topic-chip topic-chip-clickable" key={t.topic}>
                        {t.topic}
                      </Link>
                    )
                  )}
                </div>
              </div>
            )}

            {selected.duplicate_siblings.length > 0 && (
              <div className="detail-section">
                <span className="label">
                  Also ingested as ({selected.duplicate_siblings.length} duplicate{selected.duplicate_siblings.length > 1 ? "s" : ""})
                </span>
                <div style={{ fontSize: 12, color: "var(--text-tertiary)" }}>
                  {selected.duplicate_siblings.map((d) => `${d.source_id} (${formatDate(d.discovered_at)})`).join(", ")}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
