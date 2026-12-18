import { apiDelete, apiGet, apiPost } from './http';
import type { ChromeProfilesResponse } from '../features/chrome_profiles/types';

export interface SyncCloneResult {
  status: string;
  source_profile: string;
  cloned: string[];
  cloned_count: number;
  skipped_running: string[];
}

export const chromeProfilesApi = {
  list: () => apiGet<ChromeProfilesResponse>('/api/system/chrome-profiles'),
  open: (sourceId: string, profileName: string) =>
    apiPost('/api/system/chrome-profiles/open', {
      source_id: sourceId,
      profile_name: profileName,
    }),
  clone: (sourceId: string, profileName: string, targetChannel: string, overwrite = false) =>
    apiPost('/api/system/chrome-profiles/clone', {
      source_id: sourceId,
      profile_name: profileName,
      target_channel: targetChannel,
      overwrite,
    }),
  syncToTargets: (
    sourceId: string,
    profileName: string,
    targetKeys: string[],
    newChannels: string[] = [],
  ) =>
    apiPost<SyncCloneResult>('/api/system/chrome-profiles/sync', {
      source_id: sourceId,
      profile_name: profileName,
      target_keys: targetKeys,
      new_channels: newChannels,
    }),
  importCookies: (
    sourceId: string,
    profileName: string,
    rawCookies: string,
    targetKeys: string[] = [],
  ) =>
    apiPost<{ status: string; added: number; synced_count: number }>(
      '/api/system/chrome-profiles/import-cookies',
      {
        source_id: sourceId,
        profile_name: profileName,
        raw_cookies: rawCookies,
        target_keys: targetKeys,
      },
    ),
  remove: (sourceId: string, profileName: string, confirmation: string) =>
    apiDelete(
      `/api/system/chrome-profiles/${encodeURIComponent(sourceId)}/${encodeURIComponent(profileName)}`
      + `?confirmation=${encodeURIComponent(confirmation)}`,
    ),
};
