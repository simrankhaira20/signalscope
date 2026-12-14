import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import Plot from "react-plotly.js";
import { api } from "../api";
import { sourceColor } from "../lib/colors";
import { formatDate, formatMomentum } from "../lib/format";
import type { EntityProfile, EntitySearchResult } from "../types";

export default function EntityExplorer() {
  const { entityId } = useParams();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<EntitySearchResult[]>([]);
  const [profile, setProfile] = useState<EntityProfile | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!query) {
      setResults([]);
      return;
    }
    const controller = new AbortController();
    const handle = setTimeout(() => {
      api
        .searchEntities(query, 20, controller.signal)
        .then(setResults)
        .catch((err: Error) => {
          if (err.name === "AbortError") return;
          setResults([]);
        });
    }, 200);
    return () => {
      clearTimeout(handle);
      controller.abort();
    };
  }, [query]);

  useEffect(() => {
    if (!entityId) {
      setProfile(null);
      return;
    }
    // Clicking a second search result before the first entity's profile
    // finishes loading fires a second fetch; without this, if the first
    // (now-superseded) entity's request resolves after the second one,
    // the slower response would overwrite the profile the URL/UI has
    // already moved on to.
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    api
      .entityProfile(entityId, controller.signal)
      .then(setProfile)
      .catch((err: Error) => {
        if (err.name === "AbortError") return;
        setError(err.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [entityId]);

  return (
    <div>
      <div className="page-header">
        <h2>Entity Explorer</h2>
        <div className="page-subtitle">
          Search an organization, model, product, or technology to see its profile across every source.
        </div>
      </div>

      <div className="panel" style={{ marginBottom: 24, position: "relative" }}>
        <input
          className="search-input"
          placeholder="Search entities — e.g. OpenAI, Claude, Llama…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {results.length > 0 && (
          <div className="entity-search-results">
            {results.map((r) => (
              <div
                key={r.entity_id}
                className="entity-search-result"
                onClick={() => {
                  setQuery("");
                  setResults([]);
                  navigate(`/entities/${r.entity_id}`);
                }}
              >
                <span>{r.canonical_name}</span>
                <span className="entity-type-tag">{r.entity_type}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {!entityId && <div className="empty-state">Search for an entity above to see its profile.</div>}
      {error && <div className="error-state">Could not load entity profile ({error}).</div>}
      {loading && <div className="loading-state">Loading entity profile…</div>}

      {profile && !loading && (
        <>
          <div className="panel" style={{ marginBottom: 24 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
              <h2 style={{ fontSize: 22 }}>{profile.canonical_name}</h2>
              <span className="entity-type-tag">{profile.entity_type}</span>
            </div>
            {profile.aliases.length > 1 && (
              <div className="panel-subtitle">Also known as: {profile.aliases.filter((a) => a !== profile.canonical_name).join(", ")}</div>
            )}
            {profile.momentum && (
              <div style={{ marginTop: 12 }}>
                <span className={profile.momentum.momentum_status === "measured" ? "badge ok" : "badge neutral"}>
                  {formatMomentum(profile.momentum.momentum_pct, profile.momentum.momentum_status)}
                </span>
                <span style={{ marginLeft: 10, fontSize: 12, color: "var(--text-tertiary)" }}>
                  {profile.momentum.current_period_count} signals this period vs {profile.momentum.preceding_period_count} preceding
                </span>
              </div>
            )}
          </div>

          <div className="panel" style={{ marginBottom: 24 }}>
            <h2>Attention Timeline</h2>
            <div className="panel-subtitle">Daily signal count mentioning this entity, across all sources</div>
            {profile.timeline.length === 0 ? (
              <div className="empty-state">No dated signals yet for this entity.</div>
            ) : (
              <Plot
                data={[
                  {
                    x: profile.timeline.map((t) => t.published_date),
                    y: profile.timeline.map((t) => t.signal_count),
                    type: "bar",
                    marker: { color: "#d9a15b" },
                  },
                ]}
                layout={{
                  paper_bgcolor: "transparent",
                  plot_bgcolor: "transparent",
                  font: { color: "#9aa3b5", family: "Inter, sans-serif", size: 11 },
                  margin: { t: 10, r: 16, l: 40, b: 40 },
                  xaxis: { gridcolor: "rgba(255,255,255,0.06)" },
                  yaxis: { gridcolor: "rgba(255,255,255,0.06)" },
                  height: 240,
                }}
                config={{ displayModeBar: false, responsive: true }}
                style={{ width: "100%" }}
              />
            )}
          </div>

          <div className="panel-grid">
            <div className="panel">
              <h2>Source Distribution</h2>
              <div className="panel-subtitle">Which source families mention this entity</div>
              {profile.source_distribution.length === 0 ? (
                <div className="empty-state">No confirmed mentions yet.</div>
              ) : (
                profile.source_distribution.map((s) => (
                  <div className="source-bar-row" key={s.source_id}>
                    <div className="source-name">{s.source_id}</div>
                    <div className="source-bar-track">
                      <div
                        className="source-bar-fill"
                        style={{
                          width: `${Math.min((s.signal_count / Math.max(...profile.source_distribution.map((x) => x.signal_count))) * 100, 100)}%`,
                          background: sourceColor(s.source_id),
                        }}
                      />
                    </div>
                    <div className="count">{s.signal_count}</div>
                  </div>
                ))
              )}
            </div>

            <div className="panel">
              <h2>Relationships</h2>
              <div className="panel-subtitle">Entity-to-entity links, each backed by evidence</div>
              {profile.relationships.length === 0 ? (
                <div className="empty-state">No relationships recorded for this entity.</div>
              ) : (
                profile.relationships.map((r, i) => (
                  <div className="entity-row" key={i}>
                    <span className="entity-name">
                      {r.from_name} → {r.to_name}
                    </span>
                    <span style={{ fontSize: 11, color: "var(--text-tertiary)" }}>
                      {r.relationship_type.replace(/_/g, " ")}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>

          <div className="signal-feed">
            <h2>Related Signals</h2>
            <div className="panel-subtitle">Confirmed, deduplicated mentions across every source</div>
            {profile.related_signals.length === 0 ? (
              <div className="empty-state">No related signals yet.</div>
            ) : (
              profile.related_signals.map((s) => (
                <div className="signal-item" key={s.signal_id}>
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
                  <span className="signal-meta">
                    {s.author ?? "—"} · {formatDate(s.published_at)}
                  </span>
                </div>
              ))
            )}
          </div>
        </>
      )}
    </div>
  );
}
