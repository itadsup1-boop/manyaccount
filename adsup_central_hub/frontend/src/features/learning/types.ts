export interface BestHour {
  hour: number;
  count: number;
  avg_views: number;
  avg_likes: number;
}

export interface SourceStat {
  source_type: string;
  count: number;
  median_views: number;
  median_score: number;
  avg_shares_per_1000: number;
}

export interface VideoRow {
  video_id: string;
  title: string;
  hook?: string;
  source_type: string;
  views: number;
  likes: number;
  comments: number;
  shares: number;
  performance_score: number;
  posted_at?: string;
}

export interface Playbook {
  version?: number;
  proposed_version?: number;
  created_at?: string;
  approved_at?: string;
  model_used?: string;
  sample_size?: number;
  valid_sample_size?: number;
  comparison_group_min_size?: number;
  learning_status?: 'ready' | 'observe_only';
  eligible_for_prompt?: boolean;
  expires_at?: string;
  baseline_median_views?: number;
  baseline_median_score?: number;
  best_posting_hours?: number[];
  summary?: string;
  do_rules?: string[];
  avoid_rules?: string[];
  winning_hooks?: string[];
  source_advice?: string;
  prompt_lessons?: string[];
}

export interface ChannelLearningItem {
  channel_id: string;
  username: string;
  display_name: string;
  followers: number;
  growth24h_followers: number;
  total_videos: number;
  matched_videos: number;
  median_views: number;
  median_score: number;
  best_posting_hours: BestHour[];
  source_breakdown: SourceStat[];
  top_videos: VideoRow[];
  bottom_videos: VideoRow[];
  synced_at: string;
  mode: 'semi_auto' | 'full_auto';
  enabled: boolean;
  active_version: number;
  active_playbook: Playbook | null;
  pending_playbook: Playbook | null;
  versions: Playbook[];
}

export interface LearningNotice {
  type: 'ok' | 'err';
  text: string;
}

export type LearningSubTab = 'playbook' | 'knowledge' | 'brain_map' | 'audit' | 'optimizer';

export type KnowledgeKind =
  | 'hook_pattern'
  | 'editorial_rule'
  | 'domain_knowledge'
  | 'competitor_insight'
  | 'anti_pattern';

export interface KnowledgeEntry {
  id: number;
  channel_id: string;
  kind: KnowledgeKind;
  title: string;
  content: string;
  example_text: string;
  tags: string[];
  source: string;
  confidence: number;
  wins_count: number;
  losses_count: number;
  usage_count: number;
  status: 'active' | 'testing' | 'archived';
  created_at: string;
  updated_at: string;
  last_verified_at: string;
  relevance_score?: number;
  final_score?: number;
  scope?: 'channel' | 'global' | 'cross_channel';
}

export interface KnowledgeStats {
  total_active: number;
  channel_active: number;
  global_active: number;
  avg_confidence: number;
  by_kind: Record<string, number>;
  hypotheses: {
    active: number;
    validated: number;
    rejected: number;
  };
}

export interface KnowledgeRagResult {
  channel_id: string;
  cold_start_transfer: boolean;
  items: KnowledgeEntry[];
  rules_and_knowledge: KnowledgeEntry[];
  winning_patterns: KnowledgeEntry[];
  anti_patterns: KnowledgeEntry[];
}

export interface LearningHypothesis {
  id: number;
  channel_id: string;
  hypothesis: string;
  target_metric: 'median_views' | 'median_score' | 'shares_per_1k';
  baseline_value: number;
  observed_value: number | null;
  delta_pct: number | null;
  status: 'active' | 'validated' | 'rejected';
  linked_entry_id: number | null;
  min_wait_hours: number;
  evidence_note: string;
  created_at: string;
  evaluated_at: string;
}

export const KNOWLEDGE_KIND_LABELS: Record<KnowledgeKind, string> = {
  hook_pattern: 'Mẫu Hook Thắng',
  editorial_rule: 'Quy Tắc Biên Tập',
  domain_knowledge: 'Kiến Thức Chuyên Ngành',
  competitor_insight: 'Chiến Lược Đối Thủ',
  anti_pattern: 'Lỗi Flop Cần Né',
};

export type KnowledgeSourceType = 'rss' | 'google_trends' | 'url' | 'youtube';

export interface KnowledgeSourceItem {
  id: number;
  channel_id: string;
  source_type: KnowledgeSourceType;
  label: string;
  url: string;
  enabled: boolean;
  max_items_per_run: number;
  last_harvested_at: string;
  last_status: string;
  last_error: string;
  total_entries_created: number;
  created_at: string;
}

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
};

export interface KnowledgeHeatmapRow {
  channel_id: string;
  display_name: string;
  total: number;
  avg_confidence: number;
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
    cross_bridges: number;
  };
  heatmap: KnowledgeHeatmapRow[];
  nodes: KnowledgeGraphNode[];
  edges: KnowledgeGraphEdge[];
}

export const SOURCE_LABELS: Record<string, string> = {
  article: 'Bài Báo',
  facebook_page: 'Facebook Page',
  facebook_group: 'Facebook Group',
  tiktok: 'TikTok Matrix',
  telegram: 'Telegram Bot',
  unattributed: 'Chưa gắn nguồn (cũ)',
};
