export interface SourceCounts {
  article: number;
  tiktok: number;
  facebook_page: number;
  facebook_group: number;
  facebook: number;
  total: number;
}

export interface ChannelRow {
  id: string;
  name: string;
  today: SourceCounts;
  all_time: SourceCounts;
}

export interface FacebookPageRow {
  source_name: string;
  today: number;
  all_time: number;
}

export interface ProductionStatsResponse {
  updated_at: string;
  today_date: string;
  today: SourceCounts;
  all_time: SourceCounts;
  channels: ChannelRow[];
  facebook_pages: FacebookPageRow[];
  facebook_group_queue: {
    pending: number;
    approved: number;
  };
  last_activity: {
    article: string;
    tiktok: string;
    facebook: string;
  };
  supabase_warning?: string;
}

export type StatsTableMode = 'both' | 'today' | 'all_time';

export const REFRESH_INTERVAL_SEC = 15;

export function fmtNum(n: number): string {
  return new Intl.NumberFormat('vi-VN').format(n || 0);
}

export function fmtPct(part: number, total: number): string {
  if (!total) return '0%';
  return `${((part / total) * 100).toFixed(1)}%`;
}

export function fmtTimeShort(iso: string): string {
  if (!iso) return 'Chưa có dữ liệu';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString('vi-VN', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      day: '2-digit',
      month: '2-digit',
    });
  } catch {
    return iso;
  }
}
