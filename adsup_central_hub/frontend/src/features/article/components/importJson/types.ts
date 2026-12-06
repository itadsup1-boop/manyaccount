export type Issue = { code: string; message: string; field: string; severity: string };

export type ImportResult = {
  ok: boolean;
  evidence_gate?: {
    required: boolean;
    passed: boolean;
    high_risk: boolean;
    reason: string;
    unsupported: string[];
  };
  validation: {
    passed: boolean;
    errors: Issue[];
    warnings: Issue[];
    beat_count: number;
    total_hint_seconds: number;
    target_duration_seconds: number;
    duration_deviation: number | null;
    channel_id: string;
  };
  storyboard: {
    timeline_basis: string;
    beat_count: number;
    total_hint_seconds: number;
    target_duration_seconds: number;
    hook: string;
    script_voice: string;
    title_tiktok: string;
    source_url: string;
    music: { mood: string; energy: number; is_sensitive: boolean };
    beats: {
      beat_number: number;
      start_sec: number;
      end_sec: number;
      duration_hint: number;
      role: string;
      voice_over: string;
      on_screen_text: string;
      visual_query: string;
      asset_search_queries?: string[];
      visual_brief?: string;
      required_country?: string;
      country_strict?: boolean;
      must_show: string[];
      estimated_voice_seconds: number;
    }[];
  };
  job_id: string | null;
  created: boolean;
};

export type JobMeta = {
  job_id: string;
  status: string;
  channel_id: string;
  source_url: string;
  beat_count: number;
  passed: boolean;
  operator_approved?: boolean;
  created_at: string;
};

export type MediaPlanBeat = {
  beat_number: number;
  kind: string;
  visual_query: string;
  search_query: string;
  media_type: string | null;
  candidates_evaluated: number;
  selected: {
    provider_asset_id: string;
    page_url: string;
    relevance_score: number;
    description?: string;
    width?: number;
    height?: number;
    country?: string | null;
    country_verification?: string;
    city?: string | null;
  } | null;
  reason: string;
  asset_id?: string;
};

export type MediaPlan = {
  plan_version: string;
  job_id: string;
  status: string;
  beats: MediaPlanBeat[];
  summary: {
    total_beats: number;
    broll: number;
    data_graphic: number;
    map_graphic: number;
    no_asset_found: number;
    assets_downloaded: number;
  };
};

export type RenderPreviewMeta = {
  mode: string;
  segment_count: number;
  total_planned_seconds: number;
  probe: { width: number; height: number; codec: string; fps: number; duration: number; size_bytes: number };
  warnings: string[];
  preview_url: string;
};

export type RenderFinalMeta = {
  mode: string;
  segment_count: number;
  voice: { hook_duration: number; script_duration: number; total_duration: number };
  bgm: { track_id: string; mood: string; license_status: string } | null;
  subtitle: { engine: string; path: string | null };
  sfx_count: number;
  probe: { width: number; height: number; codec: string; fps: number; duration: number; size_bytes: number };
  video_qa: {
    passed: boolean;
    blocking_errors: string[];
    warnings: string[];
    integrated_lufs: number | null;
    duration: number;
  } | null;
  warnings: string[];
  final_url: string;
};

export const PLAN_STATUS_LABEL: Record<string, string> = {
  ready: 'Đủ tư liệu — sẵn sàng dựng',
  partial: 'Thiếu B-roll — cảnh thiếu sẽ dùng graphic fallback',
  graphics_only: 'Không có B-roll — đã chặn dựng để tránh video toàn chữ',
};

export const REASON_LABEL: Record<string, string> = {
  empty_visual_query: 'Beat thiếu visual_query',
  no_candidates: 'Pexels không trả kết quả cho query',
  below_threshold: 'Không ứng viên nào đủ liên quan (ngưỡng 0.3)',
  below_technical_requirement: 'Ứng viên không đủ phân giải crop 1080×1920',
  usage_cap_reached: 'Asset đã dùng đủ 2 lần trong video',
  download_failed: 'Tải asset thất bại',
  country_unverified: 'Không xác minh được quốc gia theo yêu cầu',
};

export const KIND_STYLE: Record<string, { label: string; color: string }> = {
  broll: { label: 'B-roll', color: 'var(--success)' },
  data_graphic: { label: 'Data graphic', color: '#60a5fa' },
  map_graphic: { label: 'Map graphic', color: '#60a5fa' },
  no_asset_found: { label: 'Không có asset', color: 'var(--danger)' },
};

export const SAMPLE_HINT = `{
  "schema_version": 1,
  "id_tiktok": "Adsupnews",
  "hook": "Con số này khiến cả thị trường bất ngờ.",
  "script_voice": "Nội dung voice chính của video...",
  "beats": [
    {
      "beat_number": 1,
      "role": "hook",
      "duration_hint": 2.0,
      "voice_over": "...",
      "visual_query": "...",
      "on_screen_text": "...",
      "must_show": []
    }
  ]
}`;
