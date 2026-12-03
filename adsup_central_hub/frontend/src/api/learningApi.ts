import { apiGet, apiPost } from './http';

export const learningApi = {
  getOverview: <T = any>() => apiGet<T>('/api/learning/overview'),
  syncMetrics: (timeframe = 'month') => apiPost('/api/learning/sync', { timeframe }),
  runAll: () => apiPost('/api/learning/run-all'),
  runChannelCritic: (channelId: string) =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/run-critic`),
  setChannelMode: (channelId: string, mode: 'semi_auto' | 'full_auto') =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/mode`, { mode }),
  toggleChannelEnabled: (channelId: string, enabled: boolean) =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/toggle`, { enabled }),
  approvePending: (channelId: string, promptLessons?: string[]) =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/approve`, {
      prompt_lessons: promptLessons,
    }),
  rejectPending: (channelId: string) =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/reject`),
  rollback: (channelId: string, targetVersion?: number) =>
    apiPost(
      `/api/learning/channel/${encodeURIComponent(channelId)}/rollback`,
      targetVersion !== undefined ? { target_version: targetVersion } : {},
    ),
};
