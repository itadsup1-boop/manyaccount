import { apiDelete, apiGet, apiPost } from './http';
import type { ChromeProfilesResponse } from '../features/chrome_profiles/types';

export const chromeProfilesApi = {
  list: () => apiGet<ChromeProfilesResponse>('/api/system/chrome-profiles'),
  open: (sourceId: string, profileName: string) =>
    apiPost('/api/system/chrome-profiles/open', {
      source_id: sourceId,
      profile_name: profileName,
    }),
  clone: (sourceId: string, profileName: string, targetChannel: string) =>
    apiPost('/api/system/chrome-profiles/clone', {
      source_id: sourceId,
      profile_name: profileName,
      target_channel: targetChannel,
    }),
  remove: (sourceId: string, profileName: string, confirmation: string) =>
    apiDelete(
      `/api/system/chrome-profiles/${encodeURIComponent(sourceId)}/${encodeURIComponent(profileName)}`
      + `?confirmation=${encodeURIComponent(confirmation)}`,
    ),
};

