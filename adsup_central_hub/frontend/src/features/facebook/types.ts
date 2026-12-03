import {
  AudioLines,
  BrainCircuit,
  ClipboardCheck,
  Files,
  Target,
  Type,
  UsersRound,
  Workflow,
} from 'lucide-react';

export const FACEBOOK_DEFAULT_CHANNEL_ID = 'Adsupnews';

export const FACEBOOK_PRESET_CHANNELS = [
  FACEBOOK_DEFAULT_CHANNEL_ID,
  'adsup_sport',
  'gbn.car.24h',
  'showbiz124h',
  'taichinh24444h',
  'tintucthammy24h',
];

export type FacebookTab =
  | 'pipeline'
  | 'sources'
  | 'groups'
  | 'group-review'
  | 'content'
  | 'display'
  | 'prompt'
  | 'voice';

export const FACEBOOK_TABS = [
  { id: 'pipeline', label: 'Pipeline', icon: Workflow },
  { id: 'sources', label: 'Nguồn Page', icon: Files },
  { id: 'groups', label: 'Nguồn Group', icon: UsersRound },
  { id: 'group-review', label: 'Chờ duyệt Group', icon: ClipboardCheck },
  { id: 'content', label: 'Chỉ đạo nội dung', icon: Target },
  { id: 'display', label: 'Chữ trên video', icon: Type },
  { id: 'prompt', label: 'Prompt', icon: BrainCircuit },
  { id: 'voice', label: 'Voice', icon: AudioLines },
] as const;

export interface PipelineStatus {
  is_running: boolean;
  logs: string[];
}

export interface FacebookNewSourceForm {
  id_tiktok: string;
  source_name: string;
  source_url: string;
  max_video_age_hours: number;
  delogo: string;
  hide_chrome: boolean;
}

export interface FacebookPageRow {
  source_name: string;
  source_url: string;
}

export const DEFAULT_FACEBOOK_CONTENT_PROFILE: Record<string, string> = {
  channel_name: '',
  topic: '',
  audience: '',
  content_promise: '',
  primary_goal: 'view',
  tone_style: '',
  video_length: '38-42s',
  format_style: '',
  hook_style: '',
  source_preference: '',
  comment_strategy: '',
  avoid: '',
  winning_examples: '',
  custom_instruction: '',
};

export function normalizeFacebookContentProfile(profile?: Record<string, string>) {
  const normalized = { ...DEFAULT_FACEBOOK_CONTENT_PROFILE, ...(profile || {}) };
  if (/38\D+42/.test(String(normalized.video_length || ''))) {
    normalized.video_length = '38-42s';
  }
  return normalized;
}

export function getFacebookChannelId(source?: any) {
  const channelId = String(source?.id_tiktok || '').trim();
  return channelId || FACEBOOK_DEFAULT_CHANNEL_ID;
}
