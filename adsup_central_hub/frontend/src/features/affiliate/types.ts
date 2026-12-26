export type AffiliateVideoEngine = 'flow' | 'grok';
export type AffiliateFlowMode = 'custom_project' | 'frames_to_video' | 'ingredients_to_video';
export type AffiliateAspectRatio = '9:16' | '16:9';

export interface AffiliateSettings {
  video_engine: AffiliateVideoEngine;
  flow_url: string;
  flow_mode: AffiliateFlowMode;
  flow_aspect_ratio: AffiliateAspectRatio;
  use_nano_banana: boolean;
  upload_drive: boolean;
}

export interface AffiliateMediaFile {
  id: string;
  name: string;
  type: 'image' | 'video' | 'audio';
  size: number;
  url: string;
}

export interface RenderQueueItem {
  id: string;
  row_index: number;
  image_file: string;
  video_file: string;
  audio_file: string;
  video_engine?: AffiliateVideoEngine;
  flow_url?: string;
  flow_mode?: AffiliateFlowMode;
  flow_aspect_ratio?: AffiliateAspectRatio;
  use_nano_banana?: boolean;
  output_file?: string;
  prompt: string;
  outfit: string;
  status: 'pending' | 'processing' | 'completed' | 'failed';
  note: string;
  progress: number;
}

export interface OutputVideoItem {
  id: string;
  filename: string;
  size: number;
  created_at: string;
  url: string;
}

export interface AffiliateChromeProfile {
  id: string;
  label: string;
  subtitle: string;
  path: string;
  login_url: string;
  in_use: boolean;
  has_session: boolean;
  status: 'ready' | 'in_use' | 'not_logged_in';
  size_mb: number;
  last_used: string;
}

export function formatFileSize(bytes: number) {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}
