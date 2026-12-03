import { apiRequestJson } from './http';

export const affiliateApi = {
  getFiles: () => apiRequestJson<any>('/api/affiliate/files'),
  getQueueStatus: () => apiRequestJson<any>('/api/affiliate/queue-status'),
  getMotionPrompt: () => apiRequestJson<any>('/api/affiliate/prompt/motion'),
  saveMotionPrompt: (prompt: string) =>
    apiRequestJson<any>('/api/affiliate/prompt/motion', {
      method: 'POST',
      body: JSON.stringify({ prompt }),
    }),
  getOutputs: () => apiRequestJson<any>('/api/affiliate/outputs'),
  openGrokChrome: () => apiRequestJson<any>('/api/affiliate/chrome/grok', { method: 'POST' }),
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
  toggleRenderQueue: (start: boolean) =>
    apiRequestJson<any>(`/api/affiliate/${start ? 'start' : 'stop'}`, { method: 'POST' }),
};
