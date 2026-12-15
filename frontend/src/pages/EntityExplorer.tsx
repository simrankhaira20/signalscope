import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import Plot from "react-plotly.js";
import { api } from "../api";
import { EntityLandscape } from "../components/EntityLandscape";
import { ErrorState } from "../components/ErrorState";
import { GrowthBadge } from "../components/GrowthBadge";
import { GrowthDiagnosticsToggle } from "../components/GrowthDiagnostics";
import { SignalDetailPanel } from "../components/SignalDetailPanel";
import { useSignalDetail } from "../hooks/useSignalDetail";
import { sourceColor } from "../lib/colors";
import { formatDate, momentumPeriodWindow } from "../lib/format";
import type { EntityProfile, EntityRelationship, EntitySearchResult, SignalDetail } from "../types";

const RELATIONSHIP_TYPE_LABEL: Record<string, string> = {
  org_produces_model: "produces",
  org_produces_product: "produces",
  model_has_repo: "has repo on",
  model_has_paper: "has paper on",
  related_signal: "co-mentioned with",
};

function RelationshipRow({ rel }: { rel: EntityRelationship }) {
  const [expanded, setExpanded] = useState(false);
  const [evidence, setEvidence] = useState<SignalDetail[] | null>(null);
  const [loadingEvidence, setLoadingEvidence] = useState(false);
  const detail = useSignalDetail();
  const isDocumented = rel.basis === "documented_fact";

  function toggle() {
    const next = !expanded;
    setExpanded(next);
    if (next && !evidence && rel.evidence_signal_ids.length > 0) {
      setLoadingEvidence(true);
      Promise.all(rel.evidence_signal_ids.map((id) => api.signalDetail(id)))
        .then(setEvidence)
        .catch(() => setEvidence([]))
        .finally(() => setLoadingEvidence(false));
    }
  }

  return (
    <div className="relationship-row">
      <div className="relationship-row-main">
        <span className={`badge ${isDocumented ? "ok" : "neutral"}`}>
          {isDocumented ? "documented fact" : "co-occurrence"}
        </span>
        <Link to={`/entities/${rel.other_entity_id}`} className="entity-name entity-name-link">
          {rel.other_name}
        </Link>
        <span className="relationship-type-label">{RELATIONSHIP_TYPE_LABEL[rel.relationship_type] ?? rel.relationship_type.replace(/_/g, " ")}</span>
        {!isDocumented && (
          <button className="pill-button relationship-evidence-toggle" onClick={toggle}>
            {rel.supporting_signal_count} supporting signal{rel.supporting_signal_count === 1 ? "" : "s"}
            {expanded ? " ▲" : " ▼"}
          </button>
        )}
      </div>
      {isDocumented && (
        <div className="relationship-row-note">Curated fact, not inferred from co-occurring signals.</div>
      )}
      {expanded && !isDocumented && (
        <div className="relationship-evidence-list">
          {loadingEvidence && <span className="loading-state" style={{ padding: "8px 0" }}>Loading evidence…</span>}
          {evidence?.map((s) => (
            <button key={s.signal_id} className="relationship-evidence-item" onClick={() => detail.open(s.signal_id)}>
              <span className="source-tag" style={{ color: sourceColor(s.source_id), background: "rgba(255,255,255,0.05)" }}>
                {s.source_id}
              </span>
              <span>{s.title || "(untitled)"}</span>
            </button>
          ))}
        </div>
      )}
      <SignalDetailPanel selected={detail.selected} loading={detail.loading} error={detail.error} onClose={detail.close} />
    </div>
  );
}

export default function EntityExplorer() {
  const { entityId } = useParams();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const mode = !entityId && searchParams.get("view") === "landscape" ? "landscape" : "search";
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<EntitySearchResult[]>([]);
  const [profile, setProfile] = useState<EntityProfile | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryKey, setRetryKey] = useState(0);
  const relatedSignalDetail = useSignalDetail();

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
  }, [entityId, retryKey]);

  const window_ = profile?.momentum ? momentumPeriodWindow(profile.momentum.entity_anchor_date) : null;

  return (
    <div>
      <div className="page-header">
        <h2>Entity Explorer</h2>
        <div className="page-subtitle">
          Search an organization, model, product, or technology to see its profile across every source, or explore
          the whole ecosystem visually.
        </div>
      </div>

      <div className="landscape-control-group" style={{ marginBottom: 16 }}>
        <button
          className={`pill-button ${mode === "search" ? "active" : ""}`}
          onClick={() => setSearchParams((p) => { p.delete("view"); return p; })}
        >
          Search
        </button>
        <button
          className={`pill-button ${mode === "landscape" ? "active" : ""}`}
          onClick={() => setSearchParams({ view: "landscape" })}
        >
          Landscape
        </button>
      </div>

      {mode === "landscape" && <EntityLandscape />}

      {mode === "search" && (
        <>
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

          {!entityId && <div className="empty-state">Search for an entity above, or switch to Landscape to browse visually.</div>}
        </>
      )}
      {mode === "search" && error && (
        <ErrorState message={`Could not load entity profile (${error}).`} onRetry={() => setRetryKey((k) => k + 1)} />
      )}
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
                <GrowthBadge category={profile.momentum.growth_category} label={profile.momentum.growth_label} />
                <span style={{ marginLeft: 10, fontSize: 12, color: "var(--text-tertiary)" }}>
                  {profile.momentum.current_period_count} signals
                  {window_ ? ` (${window_.current})` : " this period"} vs {profile.momentum.preceding_period_count}
                  {window_ ? ` (${window_.preceding})` : " preceding"}
                </span>
                <div style={{ fontSize: 11, color: "var(--text-tertiary)", marginTop: 4 }}>
                  {profile.momentum.growth_explanation}
                </div>
                <div style={{ fontSize: 11, color: "var(--text-tertiary)", marginTop: 4 }}>
                  Anchored to this entity's own most recent signal ({profile.momentum.entity_anchor_date ?? "—"}), not a
                  shared date across every entity — sources update on different cadences.
                </div>
                {profile.momentum.current_period_count > 0 && (
                  <GrowthDiagnosticsToggle entityId={profile.entity_id} />
                )}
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
              <div className="panel-subtitle">Which source families mention this entity — click to filter Signal Explorer</div>
              {profile.source_distribution.length === 0 ? (
                <div className="empty-state">No confirmed mentions yet.</div>
              ) : (
                profile.source_distribution.map((s) => (
                  <Link
                    to={`/signals?source=${s.source_id}&entity_id=${profile.entity_id}&entity_name=${encodeURIComponent(profile.canonical_name)}`}
                    className="source-bar-row source-bar-row-clickable"
                    key={s.source_id}
                  >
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
                  </Link>
                ))
              )}
            </div>

            <div className="panel">
              <h2>Relationships &amp; Related Entities</h2>
              <div className="panel-subtitle">
                Documented facts shown separately from inferred co-occurrence — co-occurrence is never presented as
                ownership or authorship. Expand a row to see its supporting signals.
              </div>
              {profile.relationships.length === 0 ? (
                <div className="empty-state">No relationships recorded for this entity.</div>
              ) : (
                profile.relationships.map((r) => (
                  <RelationshipRow key={`${r.other_entity_id}-${r.relationship_type}`} rel={r} />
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
                <button
                  className="signal-item signal-item-clickable"
                  key={s.signal_id}
                  onClick={() => relatedSignalDetail.open(s.signal_id)}
                >
                  <span className="source-tag" style={{ color: sourceColor(s.source_id), background: "rgba(255,255,255,0.05)" }}>
                    {s.source_id}
                  </span>
                  <span className="signal-title">{s.title || "(untitled)"}</span>
                  <span className="signal-meta">
                    {s.author ?? "—"} · {formatDate(s.published_at)}
                  </span>
                </button>
              ))
            )}
          </div>
          <SignalDetailPanel
            selected={relatedSignalDetail.selected}
            loading={relatedSignalDetail.loading}
            error={relatedSignalDetail.error}
            onClose={relatedSignalDetail.close}
          />
        </>
      )}
    </div>
  );
}
