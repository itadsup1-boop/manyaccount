import { apiGet } from './http';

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
  getWorkflowLiveStats: <T = any>() => apiGet<T>('/api/workflow/live-stats'),
};
