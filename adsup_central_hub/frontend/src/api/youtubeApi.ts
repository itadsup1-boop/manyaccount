import { apiDelete, apiGet, apiPost, apiPut, apiRequestJson } from './http';

export type YouTubeDistributionMode = 'round_robin' | 'broadcast' | 'auto_route';

export interface YouTubeSourceRecord {
  id: string;
  name: string;
  channel_url: string;
  distribution_mode: YouTubeDistributionMode;
  target_channels: string[];
  lookback_days: number;
  max_videos_per_run: number;
  min_duration_sec: number;
  max_duration_sec: number;
  edit_mode: string;
  skip_topic_filter: boolean;
  round_robin_cursor: number;
  is_active: boolean;
  owner: string;
  created_at?: string;
  updated_at?: string;
  completed_total?: number;
  completed_by_channel?: Record<string, number>;
  is_running?: boolean;
  worker_pid?: number | null;
}

export interface YouTubeWorkerStatus {
  source_id: string;
  source_name: string;
  is_running: boolean;
  pid: number | null;
  mode: 'once' | 'loop' | string;
  limit?: number | null;
  started_at?: string | null;
  finished_at?: string | null;
  exit_code?: number | null;
  logs: string[];
}

export interface YouTubeLaunchResponse {
  status?: string;
  pid?: number;
  pids?: Record<string, number>;
  started_count?: number;
  already_running_count?: number;
  started?: Array<{ source_id: string; source_name: string; pid: number; limit?: number }>;
  already_running?: Array<{ source_id: string; source_name: string; pid: number }>;
  message?: string;
}

export interface YouTubePreviewItem {
  video_id: string;
  url: string;
  title: string;
  description: string;
  duration: number;
  upload_date: string;
  age_days: number | null;
  view_count: number | null;
  thumbnail: string;
  channel_name: string;
  status: 'ready' | 'already_done' | 'skip_ad';
  planned_channels: string[];
  route_reason?: string;
}

export interface YouTubePreviewResponse {
  status: string;
  source_id: string;
  channel_name: string;
  shorts_url: string;
  lookback_days: number;
  requested_count?: number;
  distribution_mode: string;
  target_channels: string[];
  scanned_total: number;
  found_in_window: number;
  ready_count: number;
  already_done_count: number;
  items: YouTubePreviewItem[];
}

export interface YouTubeHistoryItem {
  source_id: string;
  source_name: string;
  video_id: string;
  url: string;
  title: string;
  upload_date?: string;
  duration?: number;
  thumbnail?: string;
  target_channel: string;
  status: string;
  drive_link?: string;
  sheet_row?: number | string | null;
  note?: string;
  processed_at?: string;
}

export const youtubeApi = {
  getSources: () =>
    apiGet<{ sources: YouTubeSourceRecord[]; all_channels: string[]; total: number }>(
      `/api/youtube/sources?t=${Date.now()}`,
    ),
  addSource: (payload: {
    channel_url: string;
    name?: string;
    distribution_mode: YouTubeDistributionMode;
    target_channels: string[];
    lookback_days: number;
    max_videos_per_run: number;
    edit_mode: string;
    skip_topic_filter?: boolean;
  }) =>
    apiRequestJson<{ status?: string; source?: YouTubeSourceRecord; detail?: string }>(
      '/api/youtube/sources',
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  updateSource: (sourceId: string, patch: Partial<YouTubeSourceRecord>) =>
    apiPut<{ status?: string; source?: YouTubeSourceRecord; detail?: string }>(
      `/api/youtube/sources/${encodeURIComponent(sourceId)}`,
      patch,
    ),
  deleteSource: (sourceId: string) =>
    apiDelete<{ status?: string }>(`/api/youtube/sources/${encodeURIComponent(sourceId)}`),
  previewSource: (sourceId: string, maxItems?: number) =>
    apiRequestJson<YouTubePreviewResponse & { detail?: string }>(
      `/api/youtube/preview/${encodeURIComponent(sourceId)}${maxItems ? `?max_items=${maxItems}` : ''}`,
      { method: 'POST' },
    ),
  getHistory: (limit = 150) =>
    apiGet<{ items: YouTubeHistoryItem[]; total: number }>(`/api/youtube/history?limit=${limit}`),
  getStatus: () =>
    apiGet<{
      is_running: boolean;
      running_count?: number;
      pid: number | null;
      logs: string[];
      workers?: YouTubeWorkerStatus[];
    }>('/api/youtube/status'),
  startOnce: (options?: {
    sourceId?: string;
    sourceIds?: string[];
    limit?: number;
    limitMode?: 'total' | 'per_source' | 'source_default';
    targetChannels?: string[];
    distributionMode?: YouTubeDistributionMode;
  }) =>
    apiPost<YouTubeLaunchResponse>(
      '/api/youtube/start_once',
      {
        ...(options?.sourceId ? { source_id: options.sourceId } : {}),
        ...(options?.sourceIds && options.sourceIds.length > 0 ? { source_ids: options.sourceIds } : {}),
        ...(options?.limit && options.limit > 0 ? { limit: options.limit } : {}),
        ...(options?.limitMode ? { limit_mode: options.limitMode } : {}),
        ...(options?.targetChannels !== undefined ? { target_channels: options.targetChannels } : {}),
        ...(options?.distributionMode ? { distribution_mode: options.distributionMode } : {}),
      },
    ),
  startLoop: (
    intervalMinutes = 60,
    options?: {
      sourceId?: string;
      sourceIds?: string[];
      limit?: number;
      limitMode?: 'total' | 'per_source' | 'source_default';
      targetChannels?: string[];
      distributionMode?: YouTubeDistributionMode;
    },
  ) =>
    apiPost<YouTubeLaunchResponse>('/api/youtube/start', {
      interval_minutes: intervalMinutes,
      ...(options?.sourceId ? { source_id: options.sourceId } : {}),
      ...(options?.sourceIds && options.sourceIds.length > 0 ? { source_ids: options.sourceIds } : {}),
      ...(options?.limit && options.limit > 0 ? { limit: options.limit } : {}),
      ...(options?.limitMode ? { limit_mode: options.limitMode } : {}),
      ...(options?.targetChannels !== undefined ? { target_channels: options.targetChannels } : {}),
      ...(options?.distributionMode ? { distribution_mode: options.distributionMode } : {}),
    }),
  stop: (sourceId?: string) =>
    apiPost<{ status?: string; stopped_ids?: string[]; stopped_count?: number }>(
      '/api/youtube/stop',
      sourceId ? { source_id: sourceId } : {},
    ),
  getCookiesStatus: () =>
    apiGet<{
      has_cookies: boolean;
      cookie_count: number;
      has_auth_cookie: boolean;
      updated_at: string | null;
    }>('/api/youtube/cookies/status'),
  saveCookies: (rawCookies: string) =>
    apiRequestJson<{
      status?: string;
      has_cookies?: boolean;
      cookie_count?: number;
      has_auth_cookie?: boolean;
      source_format?: string;
      updated_at?: string;
      detail?: string;
    }>('/api/youtube/cookies', {
      method: 'POST',
      body: JSON.stringify({ raw_cookies: rawCookies }),
    }),
  deleteCookies: () => apiDelete<{ status?: string; removed?: boolean }>('/api/youtube/cookies'),
};
