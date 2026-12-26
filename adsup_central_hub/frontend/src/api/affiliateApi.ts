import { apiRequestJson } from './http';

export const affiliateApi = {
  getSettings: () => apiRequestJson<any>('/api/affiliate/settings'),
  saveSettings: (settings: Record<string, any>) =>
    apiRequestJson<any>('/api/affiliate/settings', {
      method: 'POST',
      body: JSON.stringify(settings),
    }),
  getFiles: () => apiRequestJson<any>('/api/affiliate/files'),
  deleteMediaFile: (category: 'images' | 'videos' | 'audios', filename: string) =>
    apiRequestJson<any>(`/api/affiliate/file/${category}/${encodeURIComponent(filename)}`, {
      method: 'DELETE',
    }),
  getQueueStatus: () => apiRequestJson<any>('/api/affiliate/queue-status'),
  getMotionPrompt: () => apiRequestJson<any>('/api/affiliate/prompt/motion'),
  saveMotionPrompt: (prompt: string) =>
    apiRequestJson<any>('/api/affiliate/prompt/motion', {
      method: 'POST',
      body: JSON.stringify({ prompt }),
    }),
  getOutputs: () => apiRequestJson<any>('/api/affiliate/outputs'),
  deleteOutputFile: (filename: string) =>
    apiRequestJson<any>(`/api/affiliate/output-file/${encodeURIComponent(filename)}`, {
      method: 'DELETE',
    }),
  openGrokChrome: () => apiRequestJson<any>('/api/affiliate/chrome/grok', { method: 'POST' }),
  openFlowChrome: (flowUrl?: string) =>
    apiRequestJson<any>('/api/affiliate/chrome/flow', {
      method: 'POST',
      body: JSON.stringify({ flow_url: flowUrl || '' }),
    }),
  getChromeProfiles: () => apiRequestJson<any>('/api/affiliate/chrome/profiles'),
  openChromeProfile: (profileId: string, url?: string) =>
    apiRequestJson<any>(`/api/affiliate/chrome/profiles/${encodeURIComponent(profileId)}/open`, {
      method: 'POST',
      body: JSON.stringify({ url: url || '' }),
    }),
  importChromeCookies: (profileId: string, cookiesJson: string) =>
    apiRequestJson<any>(
      `/api/affiliate/chrome/profiles/${encodeURIComponent(profileId)}/import-cookies`,
      {
        method: 'POST',
        body: JSON.stringify({ cookies_json: cookiesJson }),
      },
    ),
  resetChromeProfile: (profileId: string) =>
    apiRequestJson<any>(`/api/affiliate/chrome/profiles/${encodeURIComponent(profileId)}/reset`, {
      method: 'POST',
    }),
  openNanoChrome: () => apiRequestJson<any>('/api/affiliate/chrome/nano', { method: 'POST' }),
  uploadMedia: (formData: FormData) =>
    apiRequestJson<any>('/api/affiliate/upload', { method: 'POST', body: formData }),
  analyzeMotion: (videoFile: string) =>
    apiRequestJson<any>('/api/affiliate/analyze-motion', {
      method: 'POST',
      body: JSON.stringify({ video_file: videoFile }),
    }),
  enqueueRender: (item: Record<string, any>) =>
    apiRequestJson<any>('/api/affiliate/start-render', {
      method: 'POST',
      body: JSON.stringify(item),
    }),
  removeQueueItem: (id: string) =>
    apiRequestJson<any>(`/api/affiliate/queue/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),
  clearFinishedQueue: () =>
    apiRequestJson<any>('/api/affiliate/queue/clear', { method: 'POST' }),
  toggleRenderQueue: (start: boolean) =>
    apiRequestJson<any>(`/api/affiliate/${start ? 'start' : 'stop'}`, { method: 'POST' }),
};
