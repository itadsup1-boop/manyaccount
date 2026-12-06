import { Pencil, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { FACEBOOK_GROUP_EDIT_MODE_HOOK, type GroupSource } from '../../facebookUrlUtils';

interface FacebookGroupSourcesListProps {
  sources: GroupSource[];
  allChannels: string[];
  sourcesByChannel: Record<string, GroupSource[]>;
  visibleChannelGroups: (readonly [string, GroupSource[]])[];
  filterChannel: string;
  setFilterChannel: (ch: string) => void;
  onRefresh: () => void;
  onQuickSelectChannel: (channelId: string) => void;
  onEdit: (source: GroupSource) => void;
  onRemove: (id: number) => void;
}

export function FacebookGroupSourcesList({
  sources,
  allChannels,
  sourcesByChannel,
  visibleChannelGroups,
  filterChannel,
  setFilterChannel,
  onRefresh,
  onQuickSelectChannel,
  onEdit,
  onRemove,
}: FacebookGroupSourcesListProps) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
        <h3>Nguồn Group đang theo dõi ({sources.length})</h3>
        <button type="button" className="btn" style={{ background: 'var(--sidebar-bg)' }} onClick={onRefresh}>
          <RefreshCw size={16} /> Làm mới
        </button>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginTop: '0.85rem' }}>
        <button
          type="button"
          className={`btn ${filterChannel === 'ALL' ? 'btn-primary' : ''}`}
          style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
          onClick={() => setFilterChannel('ALL')}
        >
          Tất cả ({sources.length})
        </button>
        {allChannels.map((ch) => (
          <button
            key={ch}
            type="button"
            className={`btn ${filterChannel === ch ? 'btn-primary' : ''}`}
            style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
            onClick={() => setFilterChannel(ch)}
          >
            {ch} ({(sourcesByChannel[ch] || []).length})
          </button>
        ))}
      </div>

      <div style={{ marginTop: '1rem', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
        {visibleChannelGroups.map(([channelId, channelSources]) => (
          <div
            key={channelId}
            style={{ border: '1px solid var(--border)', borderRadius: '10px', padding: '0.75rem', background: 'rgba(255,255,255,0.02)' }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem', flexWrap: 'wrap', gap: '0.5rem' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <strong style={{ color: '#93c5fd', fontSize: '0.92rem' }}>📺 Kênh: {channelId}</strong>
                <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>({channelSources.length} nhóm)</span>
              </div>
              <button
                type="button"
                className="btn"
                style={{ padding: '0.22rem 0.6rem', fontSize: '0.76rem' }}
                onClick={() => onQuickSelectChannel(channelId)}
              >
                <Plus size={13} /> Chọn kênh này để thêm Group
              </button>
            </div>

            {channelSources.length === 0 ? (
              <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', margin: '0.25rem 0' }}>
                Chưa có nguồn Group nào cho kênh <strong>{channelId}</strong>.
              </p>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border)' }}>
                      <th style={{ padding: '0.45rem' }}>Tên Group</th>
                      <th style={{ padding: '0.45rem' }}>Chế độ</th>
                      <th style={{ padding: '0.45rem' }}>URL</th>
                      <th style={{ padding: '0.45rem' }}>Mốc bài gần nhất</th>
                      <th style={{ padding: '0.45rem' }}>Số bài</th>
                      <th style={{ padding: '0.45rem' }}>Max giờ</th>
                      <th style={{ padding: '0.45rem' }}>Ẩn Chrome</th>
                      <th style={{ padding: '0.45rem' }}>Hành động</th>
                    </tr>
                  </thead>
                  <tbody>
                    {channelSources.map((source) => (
                      <tr key={source.id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                        <td style={{ padding: '0.45rem', fontWeight: 600 }}>{source.source_name}</td>
                        <td style={{ padding: '0.45rem' }}>
                          {source.edit_mode === FACEBOOK_GROUP_EDIT_MODE_HOOK ? 'Hook + tiếng gốc' : 'Full AI'}
                        </td>
                        <td style={{ padding: '0.45rem', color: 'var(--info)', maxWidth: '210px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          <a href={source.source_url} target="_blank" rel="noreferrer" style={{ color: 'var(--info)' }}>
                            {source.source_url}
                          </a>
                        </td>
                        <td style={{ padding: '0.45rem', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                          {source.last_video_id ? (
                            <span title={source.last_scan_at ? `Quét lúc: ${new Date(source.last_scan_at).toLocaleString('vi-VN')}` : ''}>
                              📌 <code>{source.last_video_id}</code>
                            </span>
                          ) : (
                            <span>Chưa quét</span>
                          )}
                        </td>
                        <td style={{ padding: '0.45rem' }}>{source.max_videos_per_scan ?? 5}</td>
                        <td style={{ padding: '0.45rem' }}>{source.max_video_age_hours ?? 48}</td>
                        <td style={{ padding: '0.45rem' }}>{source.hide_chrome ? 'Có' : 'Không'}</td>
                        <td style={{ padding: '0.45rem', whiteSpace: 'nowrap' }}>
                          <button type="button" className="btn" style={{ background: 'transparent', color: 'var(--info)', padding: '0.25rem' }} onClick={() => onEdit(source)}>
                            <Pencil size={15} />
                          </button>
                          <button type="button" className="btn" style={{ background: 'transparent', color: 'var(--danger)', padding: '0.25rem' }} onClick={() => onRemove(source.id)}>
                            <Trash2 size={15} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
