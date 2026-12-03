import { apiRequestJson } from './http';
import type { VneGoConfig } from '../features/news_videos/types';

export const newsVideosApi = {
  getConfig: () => apiRequestJson('/api/vnego/config', { method: 'GET' }),
  saveConfig: (config: VneGoConfig) =>
    apiRequestJson('/api/vnego/config', { method: 'POST', body: JSON.stringify(config) }),
  getStatus: () => apiRequestJson('/api/vnego/status', { method: 'GET' }),
  getHistory: (limit = 100) => apiRequestJson(`/api/vnego/history?limit=${limit}`, { method: 'GET' }),
  preview: () => apiRequestJson('/api/vnego/preview', { method: 'POST' }),
  start: (loopMode: boolean) =>
    apiRequestJson(loopMode ? '/api/vnego/start' : '/api/vnego/start_once', { method: 'POST' }),
  stop: () => apiRequestJson('/api/vnego/stop', { method: 'POST' }),
};
