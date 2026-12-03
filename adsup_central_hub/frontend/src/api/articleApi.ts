import { apiDelete, apiGet, apiPost, apiPut, apiRequestJson } from './http';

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
