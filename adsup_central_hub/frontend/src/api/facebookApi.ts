import { apiDelete, apiGet, apiPost, apiRequestJson } from './http';

export const facebookApi = {
  getAiProvider: () => apiGet<{ provider?: string }>('/api/ai/provider'),
  setAiProvider: (provider: string) => apiPost('/api/ai/provider', { provider }),
  openGeminiChrome: () => apiPost('/api/gemini/chrome'),

  getSources: () => apiGet<any>('/api/facebook/sources'),
  addSourcesBatch: (items: any[]) =>
    apiRequestJson<any>('/api/facebook/sources', {
      method: 'POST',
      body: JSON.stringify({ items }),
    }),
  updateSource: (id: number, payload: Record<string, any>) =>
    apiRequestJson<any>(`/api/facebook/sources/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deleteSource: (id: number) => apiDelete(`/api/facebook/sources/${id}`),

  getGroupSources: () => apiGet<any>('/api/facebook/group-sources'),
  getArticleSources: () => apiGet<any>('/api/article/sources'),

  getVoiceConfig: () => apiGet<any>('/api/facebook/voice'),
  saveVoiceConfig: (voiceConfig: Record<string, any>) =>
    apiPost('/api/facebook/voice', voiceConfig),

  getAuthStatus: (channelId?: string) => {
    const query = channelId ? `?channel_id=${encodeURIComponent(channelId)}` : '';
    return apiGet<any>(`/api/facebook/auth/status${query}`);
  },
  openAuthLogin: (channelId?: string) => {
    const query = channelId ? `?channel_id=${encodeURIComponent(channelId)}` : '';
    return apiRequestJson<any>(`/api/facebook/auth/login${query}`, { method: 'POST' });
  },
  importAuthCookies: (channelId: string, cookies: string) =>
    apiRequestJson<any>('/api/facebook/auth/cookies', {
      method: 'POST',
      body: JSON.stringify({ channel_id: channelId, cookies }),
    }),

  getLogs: () => apiGet<any>('/api/facebook/logs'),
  startPipeline: (sourceScope: 'page' | 'group', channels: string[]) => {
    const channelsParam = encodeURIComponent(channels.join(','));
    return apiPost(`/api/facebook/start?source_scope=${sourceScope}&channels=${channelsParam}`);
  },
  startPipelineOnce: (sourceScope: 'page' | 'group', channels: string[]) => {
    const channelsParam = encodeURIComponent(channels.join(','));
    return apiPost(`/api/facebook/start_once?source_scope=${sourceScope}&channels=${channelsParam}`);
  },
  stopPipeline: (sourceScope: 'page' | 'group' | 'all' = 'all') =>
    apiPost(`/api/facebook/stop?source_scope=${sourceScope}`),

  getChannelConfig: (channel: string) =>
    apiGet<any>(`/api/article/config/${encodeURIComponent(channel)}?t=${Date.now()}`),
  saveChannelConfig: (channel: string, config: Record<string, any>) =>
    apiRequestJson<any>(`/api/article/config/${encodeURIComponent(channel)}`, {
      method: 'POST',
      body: JSON.stringify(config),
    }),

  getPrompt: () => apiGet<{ content?: string }>('/api/system/prompts/facebook'),
  savePrompt: (content: string) =>
    apiPost<{ status?: string; error?: string }>('/api/system/prompts/facebook', { content }),
};
