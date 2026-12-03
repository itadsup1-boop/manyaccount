import { CHANNEL_BADGE_COLORS, getSourceStyle } from '../types';

export function SourceBadge({ portal, label }: { portal?: string; label?: string }) {
  const st = getSourceStyle(portal);
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        padding: '2px 8px',
        borderRadius: 999,
        fontSize: 11,
        fontWeight: 700,
        background: st.badgeBg,
        color: st.color,
        whiteSpace: 'nowrap',
      }}
    >
      {portal === 'dantri_dt360' || portal === 'tuoitre_video' || !label || label === 'VnExpress VNE-GO'
        ? st.short
        : label}
    </span>
  );
}

export function ChannelBadge({ channel }: { channel: string }) {
  if (!channel) return <span style={{ color: '#94a3b8', fontSize: 12 }}>—</span>;
  const style = CHANNEL_BADGE_COLORS[channel] || { bg: '#e2e8f0', color: '#334155' };
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        padding: '3px 9px',
        borderRadius: 999,
        fontSize: 12,
        fontWeight: 700,
        background: style.bg,
        color: style.color,
      }}
    >
      {channel}
    </span>
  );
}

export function StatusPill({ status }: { status: string }) {
  const map: Record<string, { label: string; bg: string; color: string }> = {
    ready: { label: 'Sẵn sàng làm', bg: '#dcfce7', color: '#15803d' },
    done: { label: 'Hoàn tất', bg: '#dcfce7', color: '#15803d' },
    already_done: { label: 'Đã làm', bg: '#e2e8f0', color: '#475569' },
    duplicate_story: { label: 'Trùng bài báo', bg: '#fef3c7', color: '#b45309' },
    duplicate_video: { label: 'Trùng video', bg: '#fef3c7', color: '#b45309' },
    duplicate: { label: 'Trùng lặp', bg: '#fef3c7', color: '#b45309' },
    skip: { label: 'Bỏ qua', bg: '#f1f5f9', color: '#64748b' },
    skipped: { label: 'Bỏ qua', bg: '#f1f5f9', color: '#64748b' },
    failed: { label: 'Lỗi', bg: '#fee2e2', color: '#b91c1c' },
  };
  const info = map[status] || { label: status, bg: '#f1f5f9', color: '#334155' };
  return (
    <span
      style={{
        display: 'inline-block',
        padding: '2px 8px',
        borderRadius: 999,
        fontSize: 11,
        fontWeight: 700,
        background: info.bg,
        color: info.color,
      }}
    >
      {info.label}
    </span>
  );
}
