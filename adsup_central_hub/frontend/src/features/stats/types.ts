export interface SourceCounts {
  article: number;
  tiktok: number;
  facebook_page: number;
  facebook_group: number;
  facebook: number;
  total: number;
}

export interface ChannelRow {
  id: string;
  name: string;
  today: SourceCounts;
  all_time: SourceCounts;
}

export interface FacebookPageRow {
  source_name: string;
  today: number;
  all_time: number;
}

export interface ProductionStatsResponse {
  updated_at: string;
  today_date: string;
  today: SourceCounts;
  all_time: SourceCounts;
  channels: ChannelRow[];
  facebook_pages: FacebookPageRow[];
  facebook_group_queue: {
    pending: number;
    approved: number;
  };
  last_activity: {
    article: string;
    tiktok: string;
    facebook: string;
  };
  supabase_warning?: string;
}

export type StatsTableMode = 'both' | 'today' | 'all_time';

export type HermesImpactMode = 'last_content_change' | 'latest_approval' | 'first_hermes';
export type HermesImpactWindow = '1d' | '3d' | '7d' | 'all';
export type HermesImpactTab = 'daily' | 'before_after';

export interface HermesRuleListDiff {
  changed: boolean;
  added: string[];
  removed: string[];
  kept: string[];
  before: string[];
  after: string[];
}

export interface HermesSourceBreakdown {
  article: number;
  tiktok: number;
  facebook_page: number;
  facebook_group: number;
  facebook: number;
  vnego: number;
  youtube: number;
}

export interface HermesMilestoneDiff {
  added: string[];
  removed: string[];
  kept: string[];
  before_lessons: string[];
  after_lessons: string[];
  do_rules?: HermesRuleListDiff;
  avoid_rules?: HermesRuleListDiff;
}

export interface HermesMilestone {
  change_id: string;
  kind: 'playbook' | 'directive';
  version: number;
  prev_version: number | null;
  label: string;
  changed_at_utc: string;
  changed_at: string;
  changed_date_vn?: string;
  model_used: string;
  sample_size: number;
  content_changed: boolean;
  lessons_count: number;
  prompt_lessons?: string[];
  do_rules?: string[];
  avoid_rules?: string[];
  summary: string;
  diff: HermesMilestoneDiff;
}

export interface HermesProductionBucket {
  total: number;
  per_day: number;
  days: number;
  by_source: HermesSourceBreakdown;
}

export interface HermesTikTokBucket {
  videos_count: number;
  videos_per_day: number;
  total_views: number;
  median_views: number;
  avg_views: number;
  total_likes: number;
  avg_likes: number;
  likes_per_1000: number;
  total_comments: number;
  avg_comments: number;
  comments_per_1000: number;
  total_shares: number;
  avg_shares: number;
  shares_per_1000: number;
  followers_gained: number | null;
  followers_per_day: number | null;
  followers_days: number;
  median_score: number;
  avg_engagement_per_1k: number;
  views_1k_plus_count: number;
  views_1k_plus_rate: number;
  exact_tagged_videos?: number;
  top_video: {
    title: string;
    views: number;
    posted_at: string;
    video_url: string;
  } | null;
}

export interface HermesWindowSnapshot {
  start_at: string;
  end_at: string;
  produced: HermesProductionBucket;
  tiktok: HermesTikTokBucket;
}

export interface HermesChannelDelta {
  produced_total_diff: number;
  produced_total_pct: number | null;
  produced_per_day_diff: number;
  produced_per_day_pct: number | null;
  tiktok_videos_diff: number;
  median_views_diff: number;
  median_views_pct: number | null;
  avg_views_diff: number;
  avg_views_pct: number | null;
  total_likes_diff: number;
  avg_likes_pct: number | null;
  likes_per_1000_diff: number;
  total_comments_diff: number;
  avg_comments_pct: number | null;
  comments_per_1000_diff: number;
  total_shares_diff: number;
  avg_shares_pct: number | null;
  followers_gained_diff: number | null;
  followers_per_day_diff: number | null;
  followers_per_day_pct: number | null;
  median_score_diff: number;
  median_score_pct: number | null;
  engagement_per_1k_diff: number;
  engagement_per_1k_pct: number | null;
  views_1k_plus_rate_diff: number;
}

export interface HermesVersionPeriod {
  change_id: string;
  kind: 'baseline' | 'playbook' | 'directive';
  version: number;
  label: string;
  start_at: string;
  end_at: string;
  duration_days: number;
  content_changed: boolean;
  model_used: string;
  produced_total: number;
  produced_per_day: number;
  tiktok_videos: number;
  median_views: number;
  avg_likes?: number;
  avg_comments?: number;
  median_score: number;
}

export interface HermesDailyRow {
  date: string;
  day_label: string;
  is_today: boolean;
  is_yesterday: boolean;
  data_source: 'api_daily_overview' | 'video_posted_fallback';
  produced_total: number;
  videos_posted: number;
  views: number;
  views_per_video: number;
  likes: number;
  likes_per_video: number;
  comments: number;
  comments_per_video: number;
  shares: number;
  shares_per_video: number;
  followers_gained: number | null;
  views_dod_pct: number | null;
  views_per_video_dod_pct: number | null;
  likes_dod_pct: number | null;
  comments_dod_pct: number | null;
  followers_dod_pct: number | null;
  prompt_changed_today: boolean;
  prompt_content_changed_today: boolean;
  // Channel-specific fields
  active_playbook_version?: number;
  active_playbook_label?: string;
  active_model_used?: string;
  changed_milestones?: {
    change_id: string;
    kind: string;
    version: number;
    label: string;
    changed_at: string;
    content_changed: boolean;
    model_used: string;
  }[];
  prompt_lessons?: string[];
  do_rules?: string[];
  avoid_rules?: string[];
  // System-level fields
  prompt_changed_channels?: {
    channel_id: string;
    channel_name: string;
    label: string;
    content_changed: boolean;
  }[];
}

export interface HermesDailyPctGroup {
  views: number | null;
  views_per_video: number | null;
  likes: number | null;
  likes_per_video: number | null;
  comments: number | null;
  comments_per_video: number | null;
  shares: number | null;
  followers_gained: number | null;
}

export interface HermesDailyComparison {
  today: HermesDailyRow | null;
  yesterday: HermesDailyRow | null;
  prev_7d_avg: {
    days_count: number;
    produced_total: number;
    videos_posted: number;
    views: number;
    views_per_video: number;
    likes: number;
    likes_per_video: number;
    comments: number;
    comments_per_video: number;
    shares: number;
    followers_gained: number | null;
  };
  today_vs_yesterday_pct: HermesDailyPctGroup;
  yesterday_vs_prev7d_pct: HermesDailyPctGroup;
  today_vs_prev7d_pct: HermesDailyPctGroup;
  prompt_vs_yesterday?: {
    changed: boolean;
    lessons: HermesRuleListDiff;
    do_rules: HermesRuleListDiff;
    avoid_rules: HermesRuleListDiff;
  } | null;
  prompt_vs_week_ago?: {
    base_date: string;
    base_label: string;
    changed: boolean;
    lessons: HermesRuleListDiff;
    do_rules: HermesRuleListDiff;
    avoid_rules: HermesRuleListDiff;
  } | null;
}

export interface HermesChannelImpact {
  channel_id: string;
  channel_name: string;
  hermes_enabled: boolean;
  hermes_mode: string;
  active_version: number;
  followers: number;
  growth24h_followers: number;
  has_pending_playbook: boolean;
  has_pending_directive: boolean;
  milestones_count: number;
  content_changes_count: number;
  selected_milestone: HermesMilestone | null;
  milestones: HermesMilestone[];
  before: HermesWindowSnapshot | null;
  after: HermesWindowSnapshot | null;
  delta: HermesChannelDelta | null;
  after_window_incomplete: boolean;
  verdict:
    | 'improved_strong'
    | 'improved'
    | 'stable'
    | 'watch'
    | 'declined'
    | 'waiting_after'
    | 'missing_before'
    | 'no_prompt_change';
  verdict_label: string;
  version_periods: HermesVersionPeriod[];
  daily_timeline: HermesDailyRow[];
  daily_comparison: HermesDailyComparison;
}

export interface HermesImpactSummary {
  channels_total: number;
  channels_with_changes: number;
  channels_improved: number;
  channels_stable: number;
  channels_declined: number;
  channels_waiting: number;
  followers_current: number;
  growth24h_followers: number;
  before_followers_gained: number | null;
  after_followers_gained: number | null;
  before_followers_per_day: number | null;
  after_followers_per_day: number | null;
  followers_per_day_pct: number | null;
  before_produced_total: number;
  after_produced_total: number;
  produced_total_pct: number | null;
  before_produced_per_day: number;
  after_produced_per_day: number;
  produced_per_day_diff: number;
  produced_per_day_pct: number | null;
  before_by_source: HermesSourceBreakdown;
  after_by_source: HermesSourceBreakdown;
  before_tiktok_videos: number;
  after_tiktok_videos: number;
  before_median_views: number;
  after_median_views: number;
  median_views_diff: number;
  median_views_pct: number | null;
  before_avg_views: number;
  after_avg_views: number;
  avg_views_pct: number | null;
  before_total_likes: number;
  after_total_likes: number;
  before_avg_likes: number;
  after_avg_likes: number;
  avg_likes_pct: number | null;
  before_total_comments: number;
  after_total_comments: number;
  before_avg_comments: number;
  after_avg_comments: number;
  avg_comments_pct: number | null;
  before_total_shares: number;
  after_total_shares: number;
  before_avg_shares: number;
  after_avg_shares: number;
  avg_shares_pct: number | null;
  before_median_score: number;
  after_median_score: number;
  median_score_diff: number;
  median_score_pct: number | null;
  before_engagement_per_1k: number;
  after_engagement_per_1k: number;
  engagement_per_1k_pct: number | null;
  before_views_1k_plus_rate: number;
  after_views_1k_plus_rate: number;
  views_1k_plus_rate_diff: number;
}

export interface HermesPromptImpactResponse {
  generated_at: string;
  analytics_synced_at: string;
  has_daily_api_series: boolean;
  mode: HermesImpactMode;
  window: HermesImpactWindow;
  summary: HermesImpactSummary;
  daily_timeline: HermesDailyRow[];
  daily_comparison: HermesDailyComparison;
  channels: HermesChannelImpact[];
}

export const REFRESH_INTERVAL_SEC = 15;

export function fmtNum(n: number): string {
  return new Intl.NumberFormat('vi-VN').format(n || 0);
}

export function fmtDec(n: number, digits = 1): string {
  return new Intl.NumberFormat('vi-VN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number.isFinite(n) ? n : 0);
}

export function fmtSignedPct(pct: number | null | undefined): string {
  if (pct === null || pct === undefined || Number.isNaN(pct)) return '—';
  const sign = pct > 0 ? '+' : '';
  return `${sign}${pct.toFixed(1)}%`;
}

export function fmtSignedNum(n: number, digits = 0): string {
  if (!Number.isFinite(n)) return '0';
  const sign = n > 0 ? '+' : '';
  return `${sign}${digits > 0 ? fmtDec(n, digits) : fmtNum(Math.round(n))}`;
}

export function fmtDateCompact(iso: string): string {
  if (!iso || iso === 'Từ đầu' || iso === 'Hiện tại') return iso || '—';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString('vi-VN', {
      day: '2-digit',
      month: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function fmtPct(part: number, total: number): string {
  if (!total) return '0%';
  return `${((part / total) * 100).toFixed(1)}%`;
}

export function fmtTimeShort(iso: string): string {
  if (!iso) return 'Chưa có dữ liệu';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString('vi-VN', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      day: '2-digit',
      month: '2-digit',
    });
  } catch {
    return iso;
  }
}
