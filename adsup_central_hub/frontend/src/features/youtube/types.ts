export type YouTubeTab = 'sources' | 'pipeline' | 'history';
export type LimitSplitMode = 'total' | 'per_source' | 'source_default';
export type QuickRunChannelScope = 'source' | 'all' | 'custom';

export interface YouTubeNotice {
  type: 'ok' | 'err';
  text: string;
}

export interface YouTubeCookieStatus {
  has_cookies: boolean;
  cookie_count: number;
  has_auth_cookie: boolean;
  updated_at: string | null;
}

export const LOOKBACK_PRESETS = [
  { days: 0, label: 'Thuần theo số lượng (không giới hạn ngày)' },
  { days: 30, label: '30 ngày' },
  { days: 90, label: '3 tháng' },
  { days: 180, label: '6 tháng' },
  { days: 365, label: '1 năm' },
] as const;

export const BATCH_PRESETS = [10, 20, 30, 50] as const;

export function formatPerSourceShare(
  totalLimit: number,
  sourceCount: number,
  mode: LimitSplitMode = 'total',
): string {
  if (sourceCount <= 0) return 'Chọn ít nhất 1 nguồn YouTube';
  if (mode === 'source_default') {
    return `${sourceCount} luồng riêng · mỗi nguồn lấy theo số bài trên thẻ`;
  }
  if (mode === 'per_source') {
    return `${sourceCount} luồng riêng · mỗi luồng lấy ${totalLimit} bài (tổng ${totalLimit * sourceCount} bài)`;
  }
  if (sourceCount === 1) return `1 luồng riêng · lấy tiếp ${totalLimit} bài mới`;
  const lo = Math.max(1, Math.floor(totalLimit / sourceCount));
  const hi = Math.max(1, Math.ceil(totalLimit / sourceCount));
  const perText = lo === hi ? `${lo}` : `${lo}–${hi}`;
  return `${sourceCount} luồng song song · chia đều ≈ ${perText} bài/luồng`;
}
