export const FACEBOOK_GROUP_EDIT_MODE_FULL_AI = 'full_ai_voiceover';
export const FACEBOOK_GROUP_EDIT_MODE_HOOK = 'hook_then_original';

export const DEFAULT_CHANNEL = 'Adsupnews';
export const KNOWN_CHANNELS = [
  'Adsupnews',
  'adsup_sport',
  'gbn.car.24h',
  'showbiz124h',
  'taichinh24444h',
  'tintucthammy24h',
];

export type GroupSource = {
  id: number;
  id_tiktok?: string;
  source_name?: string;
  source_url?: string;
  edit_mode?: string;
  max_video_age_hours?: number;
  max_videos_per_scan?: number;
  delogo?: string;
  hide_chrome?: boolean;
  last_video_id?: string;
  last_scan_at?: string;
};

export type GroupRowInput = {
  source_name: string;
  source_url: string;
};

export type GroupSourceForm = {
  id_tiktok: string;
  source_name: string;
  source_url: string;
  edit_mode: string;
  max_video_age_hours: number;
  max_videos_per_scan: number;
  delogo: string;
  hide_chrome: boolean;
};

export function emptyGroupSourceForm(channelId = DEFAULT_CHANNEL): GroupSourceForm {
  return {
    id_tiktok: channelId,
    source_name: '',
    source_url: '',
    edit_mode: FACEBOOK_GROUP_EDIT_MODE_HOOK,
    max_video_age_hours: 48,
    max_videos_per_scan: 5,
    delogo: '',
    hide_chrome: false,
  };
}

export function detectFacebookUrlType(rawUrl: string): 'group' | 'page' | null {
  const url = String(rawUrl || '').trim();
  if (!url) return null;
  if (/\/groups\/[^/?#]+/i.test(url)) return 'group';
  if (/(?:facebook\.com|fb\.com)\/[^/?#]+/i.test(url)) return 'page';
  return null;
}

export function inferGroupNameFromUrl(rawUrl: string, fallbackIndex = 1): string {
  const trimmed = rawUrl.trim();
  const groupMatch = trimmed.match(/(?:facebook\.com|fb\.com)\/groups\/([^/?#]+)/i);
  if (groupMatch && groupMatch[1]) {
    try {
      return decodeURIComponent(groupMatch[1]).replace(/[-_]+/g, ' ').trim();
    } catch {
      return groupMatch[1];
    }
  }
  const pageMatch = trimmed.match(/(?:facebook\.com|fb\.com)\/([^/?#]+)/i);
  if (pageMatch && pageMatch[1]) {
    try {
      return decodeURIComponent(pageMatch[1]).replace(/[-_]+/g, ' ').trim();
    } catch {
      return pageMatch[1];
    }
  }
  return `Nguồn #${fallbackIndex}`;
}

export function parseBulkLines(rawText: string): GroupRowInput[] {
  const lines = rawText
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

  const parsed: GroupRowInput[] = [];
  lines.forEach((line, idx) => {
    if (line.includes('|')) {
      const [left, ...rest] = line.split('|');
      const right = rest.join('|').trim();
      if (/(?:facebook\.com|fb\.com)\//i.test(right)) {
        parsed.push({
          source_name: left.trim() || inferGroupNameFromUrl(right, idx + 1),
          source_url: right,
        });
        return;
      }
      if (/(?:facebook\.com|fb\.com)\//i.test(left)) {
        parsed.push({
          source_name: right || inferGroupNameFromUrl(left.trim(), idx + 1),
          source_url: left.trim(),
        });
        return;
      }
    }
    parsed.push({
      source_name: inferGroupNameFromUrl(line, idx + 1),
      source_url: line,
    });
  });
  return parsed;
}
