import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useFilters } from "../context/FilterContext";
import { useSignalDetail } from "../hooks/useSignalDetail";
import { entityTypeColor, sourceColor } from "../lib/colors";
import { runForceLayout, type LayoutEdge, type LayoutNode, type Point } from "../lib/forceLayout";
import type {
  LandscapeEdge,
  LandscapeEntityNode,
  LandscapeNodes,
  LandscapeTopicNode,
  SourceEntityEdge,
  SourceEntityGraph,
  TopicRelatedEntity,
} from "../types";
import { SignalDetailPanel } from "./SignalDetailPanel";

type SubView = "landscape" | "network" | "sources";
type DisplayMode = "viz" | "table";

type Node =
  | ({ kind: "entity" } & LandscapeEntityNode)
  | ({ kind: "topic" } & LandscapeTopicNode)
  | { kind: "source"; source_id: string; signal_count: number };

function nodeId(n: Node): string {
  if (n.kind === "entity") return n.entity_id;
  if (n.kind === "topic") return `topic::${n.topic}`;
  return `source::${n.source_id}`;
}

function nodeLabel(n: Node): string {
  if (n.kind === "entity") return n.canonical_name;
  if (n.kind === "topic") return n.topic;
  return n.source_id;
}

function nodeColor(n: Node): string {
  if (n.kind === "entity") return entityTypeColor(n.entity_type);
  if (n.kind === "topic") return entityTypeColor("topic");
  return sourceColor(n.source_id);
}

const WIDTH = 760;
const HEIGHT = 560;
const MIN_RADIUS = 10;
const MAX_RADIUS = 42;

const RELATIONSHIP_TYPE_LABEL: Record<string, string> = {
  org_produces_model: "produces",
  org_produces_product: "produces",
  model_has_repo: "has repo on",
  model_has_paper: "has paper on",
  related_signal: "co-mentioned with",
};

const ENTITY_TYPE_FILTERS = ["organization", "model", "product", "person", "technology", "research_topic"];

type SelectedEdge = { kind: "relationship"; edge: LandscapeEdge } | { kind: "mentions"; edge: SourceEntityEdge };

export function EntityLandscape() {
  const { filters } = useFilters();
  const [subView, setSubView] = useState<SubView>("landscape");
  const [displayMode, setDisplayMode] = useState<DisplayMode>("viz");
  const [nodesData, setNodesData] = useState<LandscapeNodes | null>(null);
  const [edges, setEdges] = useState<LandscapeEdge[] | null>(null);
  const [sourceGraph, setSourceGraph] = useState<SourceEntityGraph | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [minMentions, setMinMentions] = useState(1);
  const [showEntities, setShowEntities] = useState(true);
  const [showTopics, setShowTopics] = useState(true);
  const [typeFilter, setTypeFilter] = useState<Set<string>>(new Set(ENTITY_TYPE_FILTERS));
  const [search, setSearch] = useState("");

  const [selectedNode, setSelectedNode] = useState<Node | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<SelectedEdge | null>(null);
  const [relatedEntities, setRelatedEntities] = useState<TopicRelatedEntity[] | null>(null);
  const [loadingRelated, setLoadingRelated] = useState(false);
  const [edgeEvidence, setEdgeEvidence] = useState<Awaited<ReturnType<typeof api.signalDetail>>[] | null>(null);
  const [loadingEdgeEvidence, setLoadingEdgeEvidence] = useState(false);
  const detail = useSignalDetail();

  useEffect(() => {
    setSelectedNode(null);
    setSelectedEdge(null);
    setRelatedEntities(null);
  }, [subView]);

  useEffect(() => {
    setLoading(true);
    setError(null);
    api
      .landscapeNodes({ source: filters.source ?? undefined, dateFrom: filters.dateFrom ?? undefined, dateTo: filters.dateTo ?? undefined, minMentions })
      .then(setNodesData)
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, [filters.source, filters.dateFrom, filters.dateTo, minMentions]);

  useEffect(() => {
    if (subView !== "network" || edges !== null) return;
    api.landscapeRelationships().then((r) => setEdges(r.edges));
  }, [subView, edges]);

  const [loadingSources, setLoadingSources] = useState(false);
  useEffect(() => {
    if (subView !== "sources") return;
    setLoadingSources(true);
    api
      .landscapeSourceEntityEdges(minMentions)
      .then(setSourceGraph)
      .finally(() => setLoadingSources(false));
  }, [subView, minMentions]);

  const sourceEntityEdges = sourceGraph?.edges ?? [];

  const allNodes: Node[] = useMemo(() => {
    if (!nodesData) return [];
    if (subView === "sources") {
      if (!sourceGraph) return [];
      const entityIdsWithEdges = new Set(sourceEntityEdges.map((e) => e.entity_id));
      const entityNodes: Node[] = showEntities
        ? nodesData.entities
            .filter((e) => typeFilter.has(e.entity_type) && entityIdsWithEdges.has(e.entity_id))
            .map((e) => ({ kind: "entity" as const, ...e }))
        : [];
      const sourceNodes: Node[] = sourceGraph.sources.map((s) => ({ kind: "source" as const, ...s }));
      return [...sourceNodes, ...entityNodes];
    }
    const entityNodes: Node[] = showEntities
      ? nodesData.entities.filter((e) => typeFilter.has(e.entity_type)).map((e) => ({ kind: "entity" as const, ...e }))
      : [];
    const topicNodes: Node[] = subView === "landscape" && showTopics ? nodesData.topics.map((t) => ({ kind: "topic" as const, ...t })) : [];
    return [...entityNodes, ...topicNodes];
  }, [nodesData, showEntities, showTopics, typeFilter, subView, sourceGraph, sourceEntityEdges]);

  const maxCount = useMemo(() => Math.max(1, ...allNodes.map((n) => n.signal_count)), [allNodes]);
  const radiusFor = (count: number) => MIN_RADIUS + (Math.sqrt(count) / Math.sqrt(maxCount)) * (MAX_RADIUS - MIN_RADIUS);

  const visibleEdges = useMemo(() => {
    if (subView !== "network" || !edges) return [];
    const ids = new Set(allNodes.map(nodeId));
    return edges.filter((e) => ids.has(e.entity_id_a) && ids.has(e.entity_id_b));
  }, [subView, edges, allNodes]);

  const visibleSourceEdges = useMemo(() => {
    if (subView !== "sources") return [];
    const ids = new Set(allNodes.map(nodeId));
    return sourceEntityEdges.filter((e) => ids.has(`source::${e.source_id}`) && ids.has(e.entity_id));
  }, [subView, sourceEntityEdges, allNodes]);

  const positions = useMemo(() => {
    const layoutNodes: LayoutNode[] = allNodes.map((n) => ({ id: nodeId(n), radius: radiusFor(n.signal_count) }));
    const layoutEdges: LayoutEdge[] =
      subView === "network"
        ? visibleEdges.map((e) => ({ source: e.entity_id_a, target: e.entity_id_b }))
        : subView === "sources"
          ? visibleSourceEdges.map((e) => ({ source: `source::${e.source_id}`, target: e.entity_id }))
          : [];
    return runForceLayout(layoutNodes, layoutEdges, { width: WIDTH, height: HEIGHT });
  }, [allNodes, visibleEdges, visibleSourceEdges, subView, maxCount]);

  const highlightedIds = useMemo(() => {
    if (relatedEntities) return new Set(relatedEntities.map((e) => e.entity_id));
    return null;
  }, [relatedEntities]);

  const searchLower = search.trim().toLowerCase();

  function selectEntity(n: Node & { kind: "entity" }) {
    setSelectedNode(n);
    setSelectedEdge(null);
    setRelatedEntities(null);
  }

  function selectTopic(n: Node & { kind: "topic" }) {
    setSelectedNode(n);
    setSelectedEdge(null);
    setRelatedEntities(null);
    setLoadingRelated(true);
    api
      .topicRelatedEntities(n.topic)
      .then(setRelatedEntities)
      .finally(() => setLoadingRelated(false));
  }

  function selectSource(n: Node & { kind: "source" }) {
    setSelectedNode(n);
    setSelectedEdge(null);
    setRelatedEntities(null);
  }

  function selectEdge(e: LandscapeEdge) {
    setSelectedEdge({ kind: "relationship", edge: e });
    setSelectedNode(null);
    setEdgeEvidence(null);
    if (e.evidence_signal_ids.length > 0) {
      setLoadingEdgeEvidence(true);
      Promise.all(e.evidence_signal_ids.map((id) => api.signalDetail(id)))
        .then(setEdgeEvidence)
        .catch(() => setEdgeEvidence([]))
        .finally(() => setLoadingEdgeEvidence(false));
    }
  }

  function selectSourceEdge(e: SourceEntityEdge) {
    setSelectedEdge({ kind: "mentions", edge: e });
    setSelectedNode(null);
    setEdgeEvidence(null);
  }

  if (loading) return <div className="loading-state">Loading landscape…</div>;
  if (error) return <div className="error-state">Could not load the landscape ({error}).</div>;
  if (!nodesData) return null;

  return (
    <div className="panel">
      <h2>Entity &amp; Topic Landscape</h2>
      <div className="panel-subtitle">
        Node size is confirmed signal volume, color is type.{" "}
        {subView === "network"
          ? "Solid lines are documented facts; dashed lines are inferred from co-occurring signals, never ownership or authorship."
          : subView === "sources"
            ? "Edges are confirmed mentions — a source's signal linked to an entity — weighted by signal count."
            : "Switch to Network or Source Coverage to see relationships between nodes."}
      </div>

      <div className="landscape-controls">
        <div className="landscape-control-group">
          <button className={`pill-button ${subView === "landscape" ? "active" : ""}`} onClick={() => setSubView("landscape")}>
            Landscape
          </button>
          <button className={`pill-button ${subView === "network" ? "active" : ""}`} onClick={() => setSubView("network")}>
            Relationship Network
          </button>
          <button className={`pill-button ${subView === "sources" ? "active" : ""}`} onClick={() => setSubView("sources")}>
            Source Coverage
          </button>
        </div>
        <div className="landscape-control-group">
          <button className={`pill-button ${displayMode === "viz" ? "active" : ""}`} onClick={() => setDisplayMode("viz")}>
            Visual
          </button>
          <button className={`pill-button ${displayMode === "table" ? "active" : ""}`} onClick={() => setDisplayMode("table")}>
            Table
          </button>
        </div>
        <input
          className="search-input landscape-search"
          placeholder="Highlight a node by name…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      <div className="landscape-controls">
        <label className="landscape-checkbox">
          <input type="checkbox" checked={showEntities} onChange={(e) => setShowEntities(e.target.checked)} /> Entities
        </label>
        {subView === "landscape" && (
          <label className="landscape-checkbox">
            <input type="checkbox" checked={showTopics} onChange={(e) => setShowTopics(e.target.checked)} /> Topics
          </label>
        )}
        <label className="landscape-checkbox">
          Min mentions
          <input
            type="number"
            min={1}
            value={minMentions}
            onChange={(e) => setMinMentions(Math.max(1, Number(e.target.value) || 1))}
            style={{ width: 48, marginLeft: 6 }}
          />
        </label>
        {ENTITY_TYPE_FILTERS.map((t) => (
          <label className="landscape-checkbox" key={t}>
            <input
              type="checkbox"
              checked={typeFilter.has(t)}
              onChange={(e) => {
                const next = new Set(typeFilter);
                if (e.target.checked) next.add(t);
                else next.delete(t);
                setTypeFilter(next);
              }}
            />
            <span style={{ color: entityTypeColor(t) }}>{t.replace(/_/g, " ")}</span>
          </label>
        ))}
      </div>

      {subView === "sources" && loadingSources && !sourceGraph ? (
        <div className="loading-state">Loading source coverage…</div>
      ) : allNodes.length === 0 ? (
        <div className="empty-state">No nodes match the current filters.</div>
      ) : displayMode === "table" ? (
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Signals</th>
              {subView !== "sources" && <th>Sources</th>}
            </tr>
          </thead>
          <tbody>
            {[...allNodes]
              .sort((a, b) => b.signal_count - a.signal_count)
              .map((n) => (
                <tr key={nodeId(n)}>
                  <td>
                    {n.kind === "entity" ? (
                      <Link to={`/entities/${n.entity_id}`} className="entity-name-link">
                        {n.canonical_name}
                      </Link>
                    ) : n.kind === "topic" ? (
                      <Link to={`/signals?topic=${encodeURIComponent(n.topic)}`} className="entity-name-link">
                        {n.topic}
                      </Link>
                    ) : (
                      <Link to={`/signals?source=${n.source_id}`} className="entity-name-link">
                        {n.source_id}
                      </Link>
                    )}
                  </td>
                  <td>
                    <span className="entity-type-tag" style={{ color: nodeColor(n) }}>
                      {n.kind === "entity" ? n.entity_type : n.kind === "topic" ? "topic" : "source"}
                    </span>
                  </td>
                  <td>{n.signal_count}</td>
                  {subView !== "sources" && <td>{n.kind !== "source" ? n.source_count : "—"}</td>}
                </tr>
              ))}
          </tbody>
        </table>
      ) : (
        <>
          <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="landscape-svg" role="img" aria-label="Entity and topic landscape">
            {subView === "network" &&
              visibleEdges.map((e, i) => {
                const pa = positions.get(e.entity_id_a);
                const pb = positions.get(e.entity_id_b);
                if (!pa || !pb) return null;
                const isDocumented = e.basis === "documented_fact";
                const key = `${e.entity_id_a}-${e.entity_id_b}-${e.relationship_type}-${i}`;
                const isSelected = selectedEdge?.kind === "relationship" && selectedEdge.edge === e;
                return (
                  <g key={key}>
                    {/* Invisible wide line widens the click target -- the
                        visible 1-2px stroke below is too thin to click
                        reliably. */}
                    <line x1={pa.x} y1={pa.y} x2={pb.x} y2={pb.y} stroke="transparent" strokeWidth={14} style={{ cursor: "pointer" }} onClick={() => selectEdge(e)} />
                    <line
                      x1={pa.x}
                      y1={pa.y}
                      x2={pb.x}
                      y2={pb.y}
                      stroke={isDocumented ? "#d9a15b" : "#4a5268"}
                      strokeWidth={isDocumented ? 2 : 1}
                      strokeDasharray={isDocumented ? undefined : "4 3"}
                      opacity={selectedEdge && !isSelected ? 0.25 : 0.7}
                      style={{ pointerEvents: "none" }}
                    />
                  </g>
                );
              })}
            {subView === "sources" &&
              visibleSourceEdges.map((e, i) => {
                const pa = positions.get(`source::${e.source_id}`);
                const pb = positions.get(e.entity_id);
                if (!pa || !pb) return null;
                const key = `${e.source_id}-${e.entity_id}-${i}`;
                const isSelected = selectedEdge?.kind === "mentions" && selectedEdge.edge === e;
                return (
                  <g key={key}>
                    <line x1={pa.x} y1={pa.y} x2={pb.x} y2={pb.y} stroke="transparent" strokeWidth={14} style={{ cursor: "pointer" }} onClick={() => selectSourceEdge(e)} />
                    <line
                      x1={pa.x}
                      y1={pa.y}
                      x2={pb.x}
                      y2={pb.y}
                      stroke={sourceColor(e.source_id)}
                      strokeWidth={Math.min(1 + e.signal_count / 4, 4)}
                      opacity={selectedEdge && !isSelected ? 0.2 : 0.55}
                      style={{ pointerEvents: "none" }}
                    />
                  </g>
                );
              })}
            {allNodes.map((n) => {
              const p: Point | undefined = positions.get(nodeId(n));
              if (!p) return null;
              const r = radiusFor(n.signal_count);
              const label = nodeLabel(n);
              const isSearchMatch = searchLower.length > 0 && label.toLowerCase().includes(searchLower);
              const isHighlighted = highlightedIds ? n.kind === "entity" && highlightedIds.has(n.entity_id) : false;
              const isSelected = selectedNode ? nodeId(selectedNode) === nodeId(n) : false;
              const dimmed = (searchLower.length > 0 && !isSearchMatch) || (highlightedIds !== null && n.kind === "entity" && !isHighlighted && !isSelected);
              return (
                <g
                  key={nodeId(n)}
                  transform={`translate(${p.x}, ${p.y})`}
                  style={{ cursor: "pointer" }}
                  opacity={dimmed ? 0.25 : 1}
                  onClick={() => (n.kind === "entity" ? selectEntity(n) : n.kind === "topic" ? selectTopic(n) : selectSource(n))}
                >
                  <circle
                    r={r}
                    fill={nodeColor(n)}
                    fillOpacity={n.kind === "topic" ? 0.35 : n.kind === "source" ? 0.7 : 0.55}
                    stroke={isSelected || isSearchMatch || isHighlighted ? "#f4f1ea" : nodeColor(n)}
                    strokeWidth={isSelected || isSearchMatch || isHighlighted ? 2.5 : 1}
                  />
                  {r >= 16 && (
                    <text textAnchor="middle" dy="0.35em" fontSize={10} fill="#f4f1ea" style={{ pointerEvents: "none" }}>
                      {label.length > 14 ? `${label.slice(0, 13)}…` : label}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>

          {(selectedNode || selectedEdge) && (
            <div className="landscape-info-card">
              {selectedNode && selectedNode.kind === "entity" && (
                <>
                  <div className="landscape-info-title">
                    <span className="entity-type-tag" style={{ color: nodeColor(selectedNode) }}>
                      {selectedNode.entity_type}
                    </span>
                    {selectedNode.canonical_name}
                  </div>
                  <div className="landscape-info-detail">
                    {selectedNode.signal_count} confirmed signals across {selectedNode.source_count} source{selectedNode.source_count === 1 ? "" : "s"}
                  </div>
                  <Link to={`/entities/${selectedNode.entity_id}`} className="pill-button">
                    View full profile →
                  </Link>
                </>
              )}
              {selectedNode && selectedNode.kind === "topic" && (
                <>
                  <div className="landscape-info-title">
                    <span className="entity-type-tag" style={{ color: nodeColor(selectedNode) }}>
                      topic
                    </span>
                    {selectedNode.topic}
                  </div>
                  <div className="landscape-info-detail">
                    {selectedNode.signal_count} signals classified under this topic across {selectedNode.source_count} source
                    {selectedNode.source_count === 1 ? "" : "s"}
                  </div>
                  {loadingRelated && <div className="loading-state">Loading related entities…</div>}
                  {relatedEntities && relatedEntities.length > 0 && (
                    <div className="landscape-info-detail">
                      Co-occurring entities (highlighted above): {relatedEntities.map((e) => e.canonical_name).join(", ")}
                    </div>
                  )}
                  <Link to={`/signals?topic=${encodeURIComponent(selectedNode.topic)}`} className="pill-button">
                    View {selectedNode.signal_count} signals →
                  </Link>
                </>
              )}
              {selectedNode && selectedNode.kind === "source" && (
                <>
                  <div className="landscape-info-title">
                    <span className="entity-type-tag" style={{ color: nodeColor(selectedNode) }}>
                      source
                    </span>
                    {selectedNode.source_id}
                  </div>
                  <div className="landscape-info-detail">{selectedNode.signal_count} confirmed signals from this source</div>
                  <Link to={`/signals?source=${selectedNode.source_id}`} className="pill-button">
                    View {selectedNode.signal_count} signals →
                  </Link>
                </>
              )}
              {selectedEdge?.kind === "relationship" && (
                <>
                  <div className="landscape-info-title">
                    <span className={`badge ${selectedEdge.edge.basis === "documented_fact" ? "ok" : "neutral"}`}>
                      {selectedEdge.edge.basis === "documented_fact" ? "documented fact" : "co-occurrence"}
                    </span>
                    {selectedEdge.edge.entity_name_a} {RELATIONSHIP_TYPE_LABEL[selectedEdge.edge.relationship_type] ?? selectedEdge.edge.relationship_type.replace(/_/g, " ")}{" "}
                    {selectedEdge.edge.entity_name_b}
                  </div>
                  {selectedEdge.edge.basis === "documented_fact" ? (
                    <div className="landscape-info-detail">Curated fact, not inferred from co-occurring signals.</div>
                  ) : (
                    <div className="landscape-info-detail">
                      {selectedEdge.edge.supporting_signal_count} supporting signal{selectedEdge.edge.supporting_signal_count === 1 ? "" : "s"} — never
                      interpreted as ownership or authorship, only that these entities appeared in the same signal(s).
                    </div>
                  )}
                  {loadingEdgeEvidence && <div className="loading-state">Loading evidence…</div>}
                  {edgeEvidence && edgeEvidence.length > 0 && (
                    <div className="relationship-evidence-list">
                      {edgeEvidence.map((s) => (
                        <button key={s.signal_id} className="relationship-evidence-item" onClick={() => detail.open(s.signal_id)}>
                          <span className="signal-title">{s.title || "(untitled)"}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </>
              )}
              {selectedEdge?.kind === "mentions" && (
                <>
                  <div className="landscape-info-title">
                    <span className="entity-type-tag" style={{ color: sourceColor(selectedEdge.edge.source_id) }}>
                      {selectedEdge.edge.source_id}
                    </span>
                    mentions {selectedEdge.edge.entity_name}
                  </div>
                  <div className="landscape-info-detail">
                    {selectedEdge.edge.signal_count} confirmed signal{selectedEdge.edge.signal_count === 1 ? "" : "s"} from{" "}
                    {selectedEdge.edge.source_id} link this entity.
                  </div>
                  <Link
                    to={`/signals?source=${selectedEdge.edge.source_id}&entity_id=${selectedEdge.edge.entity_id}&entity_name=${encodeURIComponent(selectedEdge.edge.entity_name)}`}
                    className="pill-button"
                  >
                    View signals →
                  </Link>
                </>
              )}
            </div>
          )}
        </>
      )}
      <SignalDetailPanel selected={detail.selected} loading={detail.loading} error={detail.error} onClose={detail.close} />
    </div>
  );
}
