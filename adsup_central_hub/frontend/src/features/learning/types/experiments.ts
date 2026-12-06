export type PrimaryMetricKey =
  | 'median_watch_percentage'
  | 'median_watched_full_rate'
  | 'median_retention_2s'
  | 'median_retention_6s'
  | 'median_retention_drop_2s_to_6s'
  | 'shares_per_1000'
  | 'saves_per_1000'
  | 'follows_per_1000'
  | 'engagements_per_1000';

export const PRIMARY_METRIC_LABELS: Record<PrimaryMetricKey, string> = {
  median_watch_percentage: 'Tỷ lệ xem TB (% thời lượng)',
  median_watched_full_rate: 'Tỷ lệ xem hết video (Completion %)',
  median_retention_2s: 'Giữ chân tại 2 giây (Retention 2s %)',
  median_retention_6s: 'Giữ chân tại 6 giây (Retention 6s %)',
  median_retention_drop_2s_to_6s: 'Độ rơi giữ chân 2s → 6s (thấp hơn = tốt hơn)',
  shares_per_1000: 'Lượt chia sẻ / 1.000 lượt xem (Shares/1k)',
  saves_per_1000: 'Lượt lưu / 1.000 lượt xem (Saves/1k)',
  follows_per_1000: 'Lượt theo dõi mới / 1.000 lượt xem (Follows/1k)',
  engagements_per_1000: 'Tương tác chất lượng / 1.000 lượt xem',
};

export type ExperimentVariableKey =
  | 'hook_type'
  | 'target_duration_seconds'
  | 'subtitle_style'
  | 'visual_beat_count'
  | 'cta_mode'
  | 'music_energy';

export const EXPERIMENT_VARIABLE_LABELS: Record<ExperimentVariableKey, string> = {
  hook_type: 'Kiểu Hook mở đầu (hook_type)',
  target_duration_seconds: 'Thời lượng mục tiêu (target_duration_seconds)',
  subtitle_style: 'Kiểu phụ đề (subtitle_style)',
  visual_beat_count: 'Số nhịp hình (visual_beat_count)',
  cta_mode: 'Chế độ CTA (cta_mode)',
  music_energy: 'Năng lượng nhạc nền (music_energy)',
};

export const EXPERIMENT_VARIABLE_PRESETS: Record<
  ExperimentVariableKey,
  { control: string; treatment: string; hint: string }
> = {
  hook_type: { control: 'result', treatment: 'conflict', hint: 'result | conflict | impact' },
  target_duration_seconds: { control: '30', treatment: '22', hint: 'Số nguyên từ 10 đến 60 (giây)' },
  subtitle_style: { control: 'normal', treatment: 'keyword_highlight', hint: 'normal | keyword_highlight' },
  visual_beat_count: { control: '5', treatment: '8', hint: 'Số nguyên từ 3 đến 12 (nhịp)' },
  cta_mode: { control: 'none', treatment: 'specific', hint: 'none | specific' },
  music_energy: { control: '1', treatment: '2', hint: 'Số nguyên từ 1 đến 3' },
};

export interface HypothesisProvisionalReport {
  provisional_only?: boolean;
  reason?: string;
  status?: string;
  experiment_id?: string | null;
  tested_variable?: string;
  held_constant?: string[];
  primary_metric?: string;
  lower_is_better?: boolean;
  control_variant?: string;
  treatment_variant?: string;
  control_count?: number;
  treatment_count?: number;
  raw_control_count?: number;
  raw_treatment_count?: number;
  min_sample_per_arm?: number;
  missing_control?: number;
  missing_treatment?: number;
  comparable_story_types?: string[];
  control_value?: number | null;
  treatment_value?: number | null;
  provisional_delta_pct?: number | null;
  metric_available?: boolean;
  views_baseline_scale?: number | null;
  checked_at?: string;
  force_requested?: boolean;
}

export interface LearningHypothesis {
  id: number;
  hypothesis_id?: number;
  knowledge_id?: number | null;
  channel_id: string;
  hypothesis: string;
  target_metric: PrimaryMetricKey | string;
  primary_metric?: PrimaryMetricKey | string;
  baseline_value: number | null;
  observed_value: number | null;
  delta_pct: number | null;
  status: 'collecting_data' | 'active' | 'validated' | 'rejected' | 'archived';
  linked_entry_id: number | null;
  experiment_id?: string;
  tested_variable?: string;
  story_type?: string;
  control_count?: number;
  treatment_count?: number;
  min_sample_per_arm?: number;
  missing_control?: number;
  missing_treatment?: number;
  control_video_ids?: string[];
  treatment_video_ids?: string[];
  secondary_metrics?: Record<
    string,
    {
      median_views?: number | null;
      normalized_views_ratio?: number | null;
      median_watch_percentage?: number | null;
      median_watched_full_rate?: number | null;
      shares_per_1000?: number | null;
      saves_per_1000?: number | null;
      follows_per_1000?: number | null;
    }
  >;
  provisional_report?: HypothesisProvisionalReport;
  linkage_chain?: {
    knowledge_id: number | null;
    hypothesis_id: number;
    experiment_id: string | null;
    control_videos: string[];
    treatment_videos: string[];
    result: string;
  };
  min_wait_hours: number;
  evidence_note: string;
  created_at: string;
  evaluated_at: string;
}

export interface ExperimentValidationResult {
  valid: boolean;
  tested_variable: string;
  changed_variables: string[];
  held_constant: string[];
  warnings: string[];
  errors: string[];
}

