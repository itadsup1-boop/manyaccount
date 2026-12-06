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

export type LearningSubTab = 'playbook' | 'knowledge' | 'brain_map' | 'decision_logs' | 'audit' | 'optimizer';


export const SOURCE_LABELS: Record<string, string> = {
  article: 'Bài Báo',
  facebook_page: 'Facebook Page',
  facebook_group: 'Facebook Group',
  tiktok: 'TikTok Matrix',
  telegram: 'Telegram Bot',
  unattributed: 'Chưa gắn nguồn (cũ)',
};
