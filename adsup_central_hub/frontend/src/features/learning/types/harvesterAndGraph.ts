import type { KnowledgeKind, VerificationStage } from './vault';

export type KnowledgeSourceType =
  | 'rss'
  | 'google_trends'
  | 'url'
  | 'youtube'
  | 'tiktok_channel'
  | 'tiktok_video';

export interface KnowledgeSourceItem {
  id: number;
  channel_id: string;
  source_type: KnowledgeSourceType;
  label: string;
  url: string;
  enabled: boolean;
  max_items_per_run: number;
  // P3 #16: Competitor & market profile metadata
  country?: string;
  language?: string;
  topic?: string;
  channel_type?: string;
  priority?: number;
  allowlist?: string[];
  blocklist?: string[];
  list_status?: 'allowed' | 'excluded';
  last_harvested_at: string;
  last_status: string;
  last_error: string;
  total_entries_created: number;
  created_at: string;
}

export const COMPETITOR_CHANNEL_TYPE_LABELS: Record<string, string> = {
  competitor_news: 'Kênh tin tức đối thủ',
  news_media: 'Báo chí / Media',
  publisher_rss: 'RSS Báo chính thống',
  trend_feed: 'Nguồn xu hướng',
  finance_analysis: 'Phân tích tài chính',
  beauty_health: 'Thẩm mỹ & Sức khỏe',
  auto_review: 'Đánh giá Ô tô / Xe',
  sports_commentary: 'Bình luận thể thao',
  entertainment_news: 'Tin giải trí / Showbiz',
  creator_commentary: 'Creator bình luận',
};

export interface HarvestHistoryItem {
  url_hash: string;
  channel_id: string;
  url: string;
  title: string;
  source_id: number | null;
  entries_created: number;
  harvested_at: string;
}

export const KNOWLEDGE_SOURCE_TYPE_LABELS: Record<KnowledgeSourceType, string> = {
  rss: 'RSS Báo Chuyên Ngành',
  google_trends: 'Google Trends VN',
  url: 'Trang Web / Tài Liệu',
  youtube: 'YouTube (Phụ Đề)',
  tiktok_channel: 'Kênh TikTok Đối Thủ',
  tiktok_video: 'Video TikTok Viral',
};

export interface KnowledgeHeatmapRow {
  channel_id: string;
  display_name: string;
  total: number;
  avg_confidence: number;
  verified_count?: number;
  by_verification_stage?: Record<VerificationStage, number>;
  total_usage: number;
  sources_count: number;
  counts: Record<KnowledgeKind, number>;
  hypotheses: {
    active: number;
    validated: number;
    rejected: number;
  };
}

export interface KnowledgeGraphNode {
  id: string;
  type: 'core' | 'channel' | 'topic' | 'entry';
  channel_id: string;
  label: string;
  count?: number;
  avg_confidence?: number;
  sources_count?: number;
  tag?: string;
  entry_id?: number;
  kind?: KnowledgeKind;
  title?: string;
  content?: string;
  example_text?: string;
  tags?: string[];
  source?: string;
  confidence?: number;
  source_quality?: number;
  empirical_support?: number;
  freshness?: number;
  final_priority?: number;
  verification_stage?: VerificationStage;
  verification_label?: string;
  is_experiment_verified?: boolean;
  operator_approved?: boolean;
  has_ab_evidence?: boolean;
  source_url?: string;
  publisher_name?: string;
  related_experiments?: string[];
  related_videos?: string[];
  do_not_apply_when?: string[];
  wins_count?: number;
  losses_count?: number;
  usage_count?: number;
  status?: string;
  updated_at?: string;
}

export interface KnowledgeGraphEdge {
  source: string;
  target: string;
  kind: 'core_channel' | 'channel_topic' | 'belongs_to' | 'cross_bridge';
  weight: number;
  label?: string;
}

export interface KnowledgeGraphData {
  summary: {
    total_nodes: number;
    total_edges: number;
    total_entries: number;
    total_channels: number;
    avg_confidence: number;
    total_verified?: number;
    by_verification_stage?: Record<VerificationStage, number>;
    cross_bridges: number;
  };
  heatmap: KnowledgeHeatmapRow[];
  nodes: KnowledgeGraphNode[];
  edges: KnowledgeGraphEdge[];
}

