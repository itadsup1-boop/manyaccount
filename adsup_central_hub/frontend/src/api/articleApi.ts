import { apiDelete, apiGet, apiPost, apiPut, apiRequestJson } from './http';

export interface AvailableSourceCandidate {
  key: string;
  name: string;
  url?: string;
  portal_id?: string;
  from_channel?: string;
}

export interface EditModeUsageResponse {
  channel_id: string;
  default_edit_mode: string;
  by_tool: Array<{
    tool_id: string;
    tool_label: string;
    count: number;
    active_modes: string[];
    can_assign?: boolean;
    per_source_assign?: boolean;
    can_add?: boolean;
    available_sources?: AvailableSourceCandidate[];
    available_portals?: Array<{ id: string; label: string; url?: string }>;
    sources: Array<{ source_id?: string; name: string; mode_id: string; active: boolean }>;
  }>;
  by_mode: Record<
    string,
    Array<{ tool_id: string; tool_label: string; count: number; examples: string[] }>
  >;
}

export const articleApi = {
  getAiProvider: () => apiGet<{ provider?: string }>('/api/ai/provider'),
  setAiProvider: (provider: string) => apiPost('/api/ai/provider', { provider }),
  openGeminiChrome: () => apiPost('/api/gemini/chrome'),

  getSources: () => apiGet<any>('/api/article/sources'),
  addSource: (payload: {
    id_tiktok: string;
    category_url: string;
    video_limit: number;
    video_style: string;
    is_active: boolean;
  }) => apiPost('/api/article/sources', payload),
  updateSource: (id: number, payload: Record<string, unknown>) =>
    apiPut(`/api/article/sources/${id}`, payload),
  deleteSource: (id: number) => apiDelete(`/api/article/sources/${id}`),

  getLibrary: () => apiGet<{ frames: string[]; logos: string[]; error?: string }>('/api/article/library'),
  getConfig: (channel: string) =>
    apiGet<any>(`/api/article/config/${encodeURIComponent(channel)}?t=${Date.now()}`),
  saveConfig: (channel: string, config: Record<string, any>) =>
    apiRequestJson<any>(`/api/article/config/${encodeURIComponent(channel)}`, {
      method: 'POST',
      body: JSON.stringify(config),
    }),
  getEditModeUsage: (channel: string) =>
    apiGet<EditModeUsageResponse>(`/api/article/edit-mode-usage/${encodeURIComponent(channel)}?t=${Date.now()}`),
  applyEditMode: (
    channel: string,
    modeId: string,
    targets: Array<{ tool_id: string; source_id?: string }>,
  ) =>
    apiRequestJson<{
      status?: string;
      detail?: string;
      mode_id?: string;
      applied_count?: number;
      tool_edit_modes?: Record<string, string>;
      source_edit_modes?: Record<string, string>;
      usage?: EditModeUsageResponse;
    }>(`/api/article/apply-edit-mode/${encodeURIComponent(channel)}`, {
      method: 'POST',
      body: JSON.stringify({ mode_id: modeId, targets }),
    }),
  quickAddSource: (
    channel: string,
    payload: {
      tool_id: string;
      url?: string;
      name?: string;
      portal_id?: string;
      limit?: number;
      mode_id?: string;
      apply_current_mode?: boolean;
    },
  ) =>
    apiRequestJson<{
      status?: string;
      detail?: string;
      tool_id?: string;
      added_name?: string;
      mode_id?: string;
      tool_edit_modes?: Record<string, string>;
      source_edit_modes?: Record<string, string>;
      usage?: EditModeUsageResponse;
    }>(`/api/article/quick-add-source/${encodeURIComponent(channel)}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  openChrome: (channel: string) =>
    apiRequestJson<any>(`/api/article/chrome/${encodeURIComponent(channel)}`, { method: 'POST' }),
  importCookies: (channel: string, cookies: string) =>
    apiRequestJson<any>(`/api/article/cookies/${encodeURIComponent(channel)}`, {
      method: 'POST',
      body: JSON.stringify({ cookies }),
    }),

  getLogs: () => apiGet<{ logs?: string[]; is_running?: boolean }>('/api/article/logs'),
  start: () => apiPost('/api/article/start'),
  stop: () => apiPost('/api/article/stop'),
  startOnce: () => apiPost('/api/article/start_once'),

  getProcessedLinks: (search?: string, limit = 300) => {
    const params = new URLSearchParams({ limit: String(limit) });
    const clean = (search || '').trim();
    if (clean) params.set('search', clean);
    return apiGet<any>(`/api/article/processed-links?${params.toString()}`);
  },

  getPrompt: () => apiGet<{ content?: string }>('/api/system/prompts/article'),
  savePrompt: (content: string) =>
    apiPost<{ status?: string; error?: string }>('/api/system/prompts/article', { content }),
};
