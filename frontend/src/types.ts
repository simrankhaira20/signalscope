export interface OverviewTotals {
  total_signals: number;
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
  total_mentions: number;
}
