export type Summary = {
  sample_size: number;
  total_views: number;
  median_views: number;
  median_average_watch_time: number;
  median_watch_percentage: number;
  weighted_average_watch_time: number;
  weighted_watch_percentage: number;
  median_watched_full_rate: number;
  median_retention_2s: number;
  median_retention_6s: number;
  median_retention_drop_2s_to_6s: number;
  likes_per_1000: number;
  comments_per_1000: number;
  shares_per_1000: number;
  saves_per_1000: number;
  follows_per_1000: number;
  engagements_per_1000: number;
  measured_from: string;
  measured_to: string;
  data_quality?: {
    with_duration: number;
    with_watch_time: number;
    watch_time_view_coverage: number;
    with_completion: number;
    with_retention_2s: number;
    with_retention_6s: number;
  };
  eligible?: boolean;
};

export type BreakdownRow = Summary & {
  value: string;
  eligible: boolean;
};

export type CountRow = {
  value: string;
  count: number;
};

export type PipelineFailure = {
  ts: string;
  pipeline: string;
  channel_id: string;
  stage: string;
  error_code: string;
  retryable: boolean;
  message: string;
  item_id: string;
};

export type TopVideo = Summary & {
  video_id: string;
  channel_id: string;
  title: string;
  story_type: string;
  hook_type: string;
  duration_bucket: string;
  music_mood: string;
  views: number;
  source_url: string;
};

export type TrendRow = Summary & {
  date: string;
};

export type DashboardFilters = {
  start_date: string;
  end_date: string;
  channel_id: string;
  measurement_window: string;
  min_samples: number;
};

export type DashboardPayload = {
  status: 'ready' | 'insufficient_sample' | 'empty';
  generated_at: string;
  filters: DashboardFilters & { timezone: string };
  available_filters: {
    channels: string[];
    measurement_windows: string[];
  };
  overview: Summary;
  breakdowns: Record<string, BreakdownRow[]>;
  trends: TrendRow[];
  top_videos: TopVideo[];
  data_quality: {
    snapshot_count: number;
    latest_video_count: number;
    anomaly_count: number;
    malformed_quality_lines: number;
  };
  pipeline: {
    total_events: number;
    status_counts: CountRow[];
    stage_counts: CountRow[];
    successful_items_by_pipeline: CountRow[];
    failures: {
      total: number;
      by_stage: CountRow[];
      by_error_code: CountRow[];
      recent: PipelineFailure[];
    };
  };
  system_health: 'healthy' | 'attention' | 'empty';
};

export type BreakdownKey = 'channel_id' | 'story_type' | 'hook_type' | 'duration' | 'music_mood';
export type MetricKey =
  | 'median_watch_percentage'
  | 'weighted_watch_percentage'
  | 'median_watched_full_rate'
  | 'median_retention_2s'
  | 'median_retention_6s'
  | 'median_retention_drop_2s_to_6s'
  | 'shares_per_1000'
  | 'saves_per_1000'
  | 'follows_per_1000';

export const INITIAL_FILTERS: DashboardFilters = {
  start_date: '',
  end_date: '',
  channel_id: '',
  measurement_window: '',
  min_samples: 30,
};

export const BREAKDOWN_LABELS: Record<BreakdownKey, string> = {
  channel_id: 'Kênh',
  story_type: 'Kiểu nội dung',
  hook_type: 'Kiểu hook',
  duration: 'Thời lượng',
  music_mood: 'Mood nhạc',
};

export const METRIC_LABELS: Record<MetricKey, string> = {
  median_watch_percentage: 'Tỷ lệ thời gian xem',
  weighted_watch_percentage: 'Tỷ lệ xem có trọng số view',
  median_watched_full_rate: 'Tỷ lệ xem hết',
  median_retention_2s: 'Giữ chân 2 giây',
  median_retention_6s: 'Giữ chân 6 giây',
  median_retention_drop_2s_to_6s: 'Rơi retention 2s → 6s',
  shares_per_1000: 'Chia sẻ / 1.000 view',
  saves_per_1000: 'Lưu / 1.000 view',
  follows_per_1000: 'Follow / 1.000 view',
};

export const PERCENT_METRICS = new Set<MetricKey>([
  'median_watch_percentage',
  'weighted_watch_percentage',
  'median_watched_full_rate',
  'median_retention_2s',
  'median_retention_6s',
]);

export const LOWER_IS_BETTER_METRICS = new Set<MetricKey>([
  'median_retention_drop_2s_to_6s',
]);

export const integerFormatter = new Intl.NumberFormat('vi-VN');
export const decimalFormatter = new Intl.NumberFormat('vi-VN', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

export function formatInteger(value: number) {
  return integerFormatter.format(Number.isFinite(value) ? value : 0);
}

export function formatMetric(value: number, metric: MetricKey) {
  const suffix =
    metric === 'median_retention_drop_2s_to_6s'
      ? ' điểm'
      : PERCENT_METRICS.has(metric)
        ? '%'
        : '';
  return `${decimalFormatter.format(Number.isFinite(value) ? value : 0)}${suffix}`;
}

export function formatTimestamp(value: string) {
  if (!value) return 'Chưa có';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? value
    : new Intl.DateTimeFormat('vi-VN', {
        dateStyle: 'short',
        timeStyle: 'short',
      }).format(parsed);
}
