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

export function formatFileSize(bytes: number) {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}
