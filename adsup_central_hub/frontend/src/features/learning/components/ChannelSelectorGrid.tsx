import type { ChannelLearningItem } from '../types';

interface ChannelSelectorGridProps {
  channels: ChannelLearningItem[];
  selectedChannelId?: string;
  onSelect: (channelId: string) => void;
}

export function ChannelSelectorGrid({
  channels,
  selectedChannelId,
  onSelect,
}: ChannelSelectorGridProps) {
  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))',
        gap: 12,
        marginBottom: 20,
      }}
    >
      {channels.map((ch) => {
        const isSelected = selectedChannelId === ch.channel_id;
        const hasPending = !!ch.pending_playbook;
        return (
          <button
            key={ch.channel_id}
            type="button"
            onClick={() => onSelect(ch.channel_id)}
            style={{
              textAlign: 'left',
              padding: 14,
              borderRadius: 10,
              border: isSelected ? '2px solid #7c3aed' : '1px solid #e2e8f0',
              background: isSelected ? '#f5f3ff' : '#fff',
              cursor: 'pointer',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
              <strong style={{ fontSize: 14, color: '#0f172a' }}>{ch.display_name}</strong>
              {hasPending ? (
                <span style={{ fontSize: 11, padding: '2px 7px', borderRadius: 99, background: '#fef3c7', color: '#92400e', fontWeight: 600 }}>
                  Chờ duyệt
                </span>
              ) : ch.active_version > 0 ? (
                <span style={{ fontSize: 11, padding: '2px 7px', borderRadius: 99, background: '#dcfce7', color: '#166534', fontWeight: 600 }}>
                  v{ch.active_version}
                </span>
              ) : (
                <span style={{ fontSize: 11, padding: '2px 7px', borderRadius: 99, background: '#f1f5f9', color: '#64748b' }}>
                  Mới
                </span>
              )}
            </div>
            <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>@{ch.username}</div>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 10, fontSize: 12, color: '#334155' }}>
              <span>Video: <strong>{ch.total_videos}</strong></span>
              <span>Median: <strong>{Math.round(ch.median_views).toLocaleString()}</strong></span>
            </div>
            <div style={{ marginTop: 6, fontSize: 11, color: ch.mode === 'full_auto' ? '#059669' : '#4f46e5' }}>
              {ch.mode === 'full_auto' ? '⚡ Tự động hoàn toàn' : '🛡️ Bán tự động'}
            </div>
          </button>
        );
      })}
    </div>
  );
}
