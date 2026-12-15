export interface OverviewTotals {
  total_signals: number;
  canonical_signals: number;
  duplicate_count: number;
  source_count: number;
}

export interface SourceDistributionRow {
  source_id: string;
  signal_count: number;
  share: number;
}

export interface RecentSignal {
  signal_id: string;
  source_id: string;
  signal_type: string;
  title: string;
  url: string | null;
  author: string | null;
  published_at: string | null;
}

export interface TopEntity {
  entity_id: string;
  canonical_name: string;
  entity_type: string;
  total_mentions: number;
}

export interface TrendingTopic {
  topic: string;
  signal_count: number;
}

export interface FilterOptions {
  sources: string[];
  signal_types: string[];
  topics: string[];
  entity_types: string[];
  date_min: string | null;
  date_max: string | null;
}

export interface Filters {
  source: string | null;
  signalType: string | null;
  topic: string | null;
  entityType: string | null;
  dateFrom: string | null;
  dateTo: string | null;
}

export interface TopicTrendPoint {
  published_date: string;
  topic: string;
  signal_count: number;
}

export type GrowthCategory =
  | "insufficient_history"
  | "early_signal"
  | "low_baseline"
  | "stable"
  | "rising"
  | "sustained_growth"
  | "declining";

export interface GrowthFields {
  growth_category: GrowthCategory;
  growth_label: string;
  growth_explanation: string;
  low_baseline: boolean;
}

export interface EntityMomentum extends GrowthFields {
  entity_id: string;
  canonical_name: string;
  entity_type: string;
  current_period_count: number;
  preceding_period_count: number;
  momentum_pct: number | null;
  momentum_status: string;
  entity_anchor_date: string | null;
}

export interface TopicMomentum extends GrowthFields {
  topic: string;
  current_period_count: number;
  preceding_period_count: number;
  momentum_pct: number | null;
  momentum_status: string;
  topic_anchor_date: string | null;
}

export interface GrowthDiagnostics extends GrowthFields {
  current_period_count: number;
  preceding_period_count: number;
  momentum_pct: number | null;
  momentum_status: string;
  sufficient_evidence: boolean;
  statistical_note: string;
  distinct_source_count: number;
  source_contribution: { source_id: string; signal_count: number; share: number }[];
  dominant_source: string | null;
  single_day_concentration: { date: string; signal_count: number; share: number } | null;
  backfill_signature: { discovery_spread_minutes: number; distinct_published_dates: number; note: string } | null;
  duplicate_signal_count: number;
  sample_signals: { signal_id: string; source_id: string; title: string; url: string | null }[];
}

export interface CrossSourceSignal {
  entity_id: string;
  canonical_name: string;
  published_date: string;
  source_count: number;
  sources: string;
}

export interface EntitySearchResult {
  entity_id: string;
  canonical_name: string;
  entity_type: string;
}

export interface EntityProfile {
  entity_id: string;
  canonical_name: string;
  entity_type: string;
  aliases: string[];
  timeline: { published_date: string; signal_count: number }[];
  momentum:
    | ({
        current_period_count: number;
        preceding_period_count: number;
        momentum_pct: number | null;
        momentum_status: string;
        entity_anchor_date: string | null;
      } & GrowthFields)
    | null;
  source_distribution: { source_id: string; signal_count: number }[];
  relationships: EntityRelationship[];
  related_signals: RecentSignal[];
}

export interface EntityRelationship {
  other_entity_id: string;
  other_name: string;
  relationship_type: string;
  basis: "documented_fact" | "inferred_cooccurrence";
  evidence_signal_ids: string[];
  max_confidence: number;
  supporting_signal_count: number;
}

export interface SignalListItem {
  signal_id: string;
  source_id: string;
  signal_type: string;
  title: string;
  description: string;
  url: string | null;
  author: string | null;
  published_at: string | null;
  discovered_at: string;
  duplicate_group_id: string | null;
  content_hash: string;
  duplicate_count: number;
}

export interface SignalListResponse {
  total: number;
  limit: number;
  offset: number;
  signals: SignalListItem[];
}

export interface PipelineRun {
  source_id: string;
  status: string;
  records_fetched: number;
  error?: string;
  bronze_path?: string | null;
  latency_seconds: number;
  logged_at: string;
}

export interface OperationsSummary {
  total_runs_logged: number;
  latest_run_per_source: Record<string, PipelineRun>;
  latest_success_per_source: Record<string, PipelineRun>;
  failure_count: number;
  success_count: number;
}

export interface SourceFreshness {
  source_id: string;
  latest_published_date: string;
  days_stale: number;
}

export interface SignalDetail extends SignalListItem {
  topics: { topic: string; confidence: number }[];
  entities: { entity_id: string; canonical_name: string; entity_type: string; confidence: number; match_method: string }[];
  duplicate_siblings: { signal_id: string; source_id: string; discovered_at: string }[];
}

export interface QualityReport {
  run_at: string;
  total_signals: number;
  duplicate_signal_id_count?: number;
  null_url_rate?: number;
  null_published_at_rate?: number;
  future_published_at_count?: number;
  schema_check_passed?: boolean;
  signals_per_source?: Record<string, number>;
  entity_resolution_coverage?: number;
  candidate_match_rate?: number;
  match_method_counts?: Record<string, number>;
  freshness_seconds?: number | null;
  status: string;
}

export interface QualityHistory {
  latest: QualityReport | null;
  history: QualityReport[];
}

export interface LandscapeEntityNode {
  entity_id: string;
  canonical_name: string;
  entity_type: string;
  signal_count: number;
  source_count: number;
}

export interface LandscapeTopicNode {
  topic: string;
  signal_count: number;
  source_count: number;
}

export interface LandscapeNodes {
  entities: LandscapeEntityNode[];
  topics: LandscapeTopicNode[];
}

export interface LandscapeEdge {
  entity_id_a: string;
  entity_name_a: string;
  entity_id_b: string;
  entity_name_b: string;
  relationship_type: string;
  basis: "documented_fact" | "inferred_cooccurrence";
  evidence_signal_ids: string[];
  max_confidence: number;
  supporting_signal_count: number;
}

export interface TopicRelatedEntity {
  entity_id: string;
  canonical_name: string;
  entity_type: string;
  co_occurrence_count: number;
}

export interface SourceEntityEdge {
  source_id: string;
  entity_id: string;
  entity_name: string;
  entity_type: string;
  signal_count: number;
}

export interface SourceEntityGraph {
  sources: { source_id: string; signal_count: number }[];
  edges: SourceEntityEdge[];
}
