import { apiGet, apiPost } from './http';

export const dashboardApi = {
  getPerformance: async <T = any>(params: URLSearchParams, signal?: AbortSignal): Promise<T> => {
    const response = await fetch(`/api/dashboard/performance?${params.toString()}`, {
      signal,
    });
    if (response.ok) return (await response.json()) as T;
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.detail || `HTTP ${response.status}`);
  },
  getProductionStats: <T = any>(force = false) =>
    apiGet<T>(`/api/stats/production${force ? '?force=true' : ''}`),
  getHermesPromptImpact: <T = any>(params?: {
    mode?: string;
    window?: string;
    channelId?: string;
    overrides?: Record<string, string>;
  }) => {
    const qs = new URLSearchParams();
    if (params?.mode) qs.set('mode', params.mode);
    if (params?.window) qs.set('window', params.window);
    if (params?.channelId) qs.set('channel_id', params.channelId);
    if (params?.overrides) {
      const pairs = Object.entries(params.overrides)
        .filter(([k, v]) => k && v)
        .map(([k, v]) => `${k}=${v}`);
      if (pairs.length > 0) qs.set('overrides', pairs.join(','));
    }
    const query = qs.toString();
    return apiGet<T>(`/api/stats/hermes-prompt-impact${query ? `?${query}` : ''}`);
  },
  syncAnalyticsMetrics: <T = any>(timeframe = 'month') =>
    apiPost<T>('/api/learning/sync', { timeframe }),
  getWorkflowLiveStats: <T = any>() => apiGet<T>('/api/workflow/live-stats'),
};
