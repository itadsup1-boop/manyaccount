export interface NewsSourceOption {
  id: string;
  label: string;
  url: string;
}

export interface CategoryOption {
  slug: string;
  label: string;
  url: string;
}

export interface VneGoConfig {
  enabled_sources: string[];
  enabled_categories: string[];
  enabled_channels: string[];
  edit_mode: 'auto' | 'full_ai_voiceover' | 'hook_then_original' | 'intro_frame_body_clean_ai_voice';
  only_today: boolean;
  max_age_days: number;
  min_duration_sec: number;
  max_duration_sec: number;
  max_scrolls_per_feed: number;
  max_videos_per_run: number;
  interval_minutes: number;
  use_ai_router: boolean;
}

export interface PreviewItem {
  source_portal?: string;
  source_label?: string;
  vid: string;
  aid: string;
  title: string;
  category: string;
  duration: number;
  time_post: string;
  url: string;
  status: string;
  skip_reason?: string;
  routed_channel: string;
  route_confidence: number;
  route_method: string;
  route_reason: string;
  hd_m3u8?: string;
}

export interface HistoryItem {
  source_portal?: string;
  source_label?: string;
  vid: string;
  aid: string;
  title: string;
  category: string;
  time_post: string;
  duration: number;
  url: string;
  status: string;
  routed_channel: string;
  route_reason?: string;
  drive_link?: string;
  sheet_row?: number;
  processed_at?: string;
}

export interface NewsVideosStatus {
  is_running: boolean;
  pid?: number | null;
  logs: string[];
}

export const CHANNEL_BADGE_COLORS: Record<string, { bg: string; color: string }> = {
  Adsupnews: { bg: '#dbeafe', color: '#1d4ed8' },
  adsup_sport: { bg: '#dcfce7', color: '#15803d' },
  'gbn.car.24h': { bg: '#fef3c7', color: '#b45309' },
  showbiz124h: { bg: '#fce7f3', color: '#be185d' },
  taichinh24444h: { bg: '#ede9fe', color: '#6d28d9' },
  tintucthammy24h: { bg: '#ffe4e6', color: '#be123c' },
};

export const DEFAULT_SOURCES: NewsSourceOption[] = [
  { id: 'vnego', label: 'VnExpress VNE-GO', url: 'https://vnexpress.net/vne-go' },
  { id: 'dantri_dt360', label: 'Dân Trí DT360', url: 'https://dantri.com.vn/dt360.htm' },
  { id: 'tuoitre_video', label: 'Tuổi Trẻ Video', url: 'https://tuoitre.vn/video.htm' },
];

export const DEFAULT_CFG: VneGoConfig = {
  enabled_sources: ['vnego', 'dantri_dt360', 'tuoitre_video'],
  enabled_categories: ['discover', 'trong-nuoc', 'quoc-te', 'giai-thich', 'cong-nghe', 'doi-song', 'the-thao', 'giai-tri'],
  enabled_channels: ['Adsupnews', 'adsup_sport', 'gbn.car.24h', 'showbiz124h', 'taichinh24444h', 'tintucthammy24h'],
  edit_mode: 'intro_frame_body_clean_ai_voice',
  only_today: true,
  max_age_days: 0,
  min_duration_sec: 12,
  max_duration_sec: 240,
  max_scrolls_per_feed: 8,
  max_videos_per_run: 5,
  interval_minutes: 45,
  use_ai_router: true,
};

export function getSourceStyle(portal?: string) {
  if (portal === 'dantri_dt360') {
    return { bg: '#f0fdfa', badgeBg: '#ccfbf1', color: '#0f766e', border: '#99f6e4', strongBorder: '#0d9488', short: 'DT360' };
  }
  if (portal === 'tuoitre_video') {
    return { bg: '#eff6ff', badgeBg: '#dbeafe', color: '#1d4ed8', border: '#bfdbfe', strongBorder: '#2563eb', short: 'Tuổi Trẻ' };
  }
  return { bg: '#fef2f2', badgeBg: '#fee2e2', color: '#b91c1c', border: '#fecaca', strongBorder: '#dc2626', short: 'VNE-GO' };
}
