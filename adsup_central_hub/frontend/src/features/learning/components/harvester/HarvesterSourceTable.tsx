import { Globe, Rss, ShieldCheck, ShieldOff, Trash2, Video } from 'lucide-react';
import {
  COMPETITOR_CHANNEL_TYPE_LABELS,
  KNOWLEDGE_SOURCE_TYPE_LABELS,
  type HarvestHistoryItem,
  type KnowledgeSourceItem,
  type KnowledgeSourceType,
} from '../../types';

const SOURCE_BADGE_STYLES: Record<KnowledgeSourceType, { bg: string; fg: string }> = {
  rss: { bg: '#ffedd5', fg: '#9a3412' },
  google_trends: { bg: '#dcfce7', fg: '#166534' },
  youtube: { bg: '#fee2e2', fg: '#991b1b' },
  url: { bg: '#e0f2fe', fg: '#075985' },
  tiktok_channel: { bg: '#fce7f3', fg: '#9d174d' },
  tiktok_video: { bg: '#fae8ff', fg: '#86198f' },
};

export function HarvesterSourceTable({
  sources,
  history,
  busy,
  onUpdateSource,
  onToggleSource,
  onDeleteSource,
  onRunSource,
}: {
  sources: KnowledgeSourceItem[];
  history: HarvestHistoryItem[];
  busy: string;
  onUpdateSource?: (sourceId: number, payload: { list_status?: 'allowed' | 'excluded'; priority?: number }) => Promise<void>;
  onToggleSource: (sourceId: number, enabled: boolean) => Promise<void>;
  onDeleteSource: (sourceId: number) => Promise<void>;
  onRunSource: (sourceId: number) => Promise<void>;
}) {
  return (
    <>
      {sources.length === 0 ? (
        <div style={{ fontSize: 13, color: '#64748b', textAlign: 'center', padding: 14 }}>
          Chưa có nguồn học tự động cho kênh này. Bấm <strong>Nạp bộ nguồn chuẩn (6 kênh)</strong> để cài sẵn RSS uy tín + Google Trends VN.
        </div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
            <thead>
              <tr style={{ background: '#f8fafc', color: '#475569', textAlign: 'left' }}>
                <th style={{ padding: '7px 10px', borderBottom: '1px solid #e2e8f0' }}>Nguồn</th>
                <th style={{ padding: '7px 10px', borderBottom: '1px solid #e2e8f0' }}>Loại</th>
                <th style={{ padding: '7px 10px', borderBottom: '1px solid #e2e8f0' }}>Lượt gần nhất</th>
                <th style={{ padding: '7px 10px', borderBottom: '1px solid #e2e8f0' }}>Đã nạp</th>
                <th style={{ padding: '7px 10px', borderBottom: '1px solid #e2e8f0', textAlign: 'right' }}>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {sources.map((src) => {
                const badge = SOURCE_BADGE_STYLES[src.source_type] || SOURCE_BADGE_STYLES.url;
                return (
                  <tr key={src.id} style={{ borderBottom: '1px solid #f1f5f9', opacity: src.enabled ? 1 : 0.55 }}>
                    <td style={{ padding: '8px 10px' }}>
                      <div style={{ fontWeight: 700, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 5 }}>
                        {src.source_type === 'youtube' || src.source_type === 'tiktok_channel' || src.source_type === 'tiktok_video' ? (
                          <Video size={14} color={src.source_type.startsWith('tiktok') ? '#db2777' : '#dc2626'} />
                        ) : src.source_type === 'rss' ? (
                          <Rss size={14} color="#ea580c" />
                        ) : (
                          <Globe size={14} color="#0284c7" />
                        )}
                        {src.label}
                        {src.channel_id === '_global' && (
                          <span style={{ fontSize: 10, padding: '1px 6px', borderRadius: 99, background: '#e0f2fe', color: '#0369a1' }}>
                            Chung
                          </span>
                        )}
                      </div>
                      <div style={{ fontSize: 11, color: '#64748b', wordBreak: 'break-all' }}>{src.url}</div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 4, fontSize: 10 }}>
                        <span
                          style={{
                            padding: '1px 6px',
                            borderRadius: 4,
                            background: (src.country || 'VN') === 'VN' ? '#ecfdf5' : '#fee2e2',
                            color: (src.country || 'VN') === 'VN' ? '#047857' : '#991b1b',
                            fontWeight: 700,
                          }}
                        >
                          {src.country || 'VN'} · {src.language || 'vi'}
                        </span>
                        {src.topic && (
                          <span style={{ padding: '1px 6px', borderRadius: 4, background: '#f1f5f9', color: '#334155', fontWeight: 600 }}>
                            {src.topic}
                          </span>
                        )}
                        {src.channel_type && (
                          <span style={{ padding: '1px 6px', borderRadius: 4, background: '#eef2ff', color: '#3730a3' }}>
                            {COMPETITOR_CHANNEL_TYPE_LABELS[src.channel_type] || src.channel_type}
                          </span>
                        )}
                        <span style={{ padding: '1px 6px', borderRadius: 4, background: '#fef3c7', color: '#92400e', fontWeight: 700 }}>
                          P{src.priority ?? 3}
                        </span>
                        <span
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 2,
                            padding: '1px 6px',
                            borderRadius: 4,
                            background: src.list_status === 'excluded' ? '#fee2e2' : '#dcfce7',
                            color: src.list_status === 'excluded' ? '#991b1b' : '#166534',
                            fontWeight: 700,
                          }}
                        >
                          {src.list_status === 'excluded' ? <ShieldOff size={10} /> : <ShieldCheck size={10} />}
                          {src.list_status === 'excluded' ? 'Loại trừ' : 'Cho phép'}
                        </span>
                        {(src.allowlist?.length ?? 0) > 0 && (
                          <span style={{ padding: '1px 5px', borderRadius: 4, background: '#e0f2fe', color: '#0369a1' }}>
                            Allow: {src.allowlist!.join(', ')}
                          </span>
                        )}
                        {(src.blocklist?.length ?? 0) > 0 && (
                          <span style={{ padding: '1px 5px', borderRadius: 4, background: '#ffe4e6', color: '#be123c' }}>
                            Block: {src.blocklist!.join(', ')}
                          </span>
                        )}
                      </div>
                      {src.last_error && (
                        <div style={{ fontSize: 11, color: '#b91c1c', marginTop: 2 }}>
                          Lỗi gần nhất: {src.last_error}
                        </div>
                      )}
                    </td>
                    <td style={{ padding: '8px 10px', whiteSpace: 'nowrap' }}>
                      <span
                        style={{
                          fontSize: 11,
                          fontWeight: 700,
                          padding: '2px 7px',
                          borderRadius: 99,
                          background: badge.bg,
                          color: badge.fg,
                        }}
                      >
                        {KNOWLEDGE_SOURCE_TYPE_LABELS[src.source_type] || src.source_type}
                      </span>
                    </td>
                    <td style={{ padding: '8px 10px', whiteSpace: 'nowrap', color: '#475569' }}>
                      {src.last_harvested_at ? (
                        <div>
                          <div>{src.last_harvested_at.replace('T', ' ').slice(0, 16)}</div>
                          <div
                            style={{
                              fontSize: 11,
                              fontWeight: 700,
                              color: src.last_status === 'ok' ? '#059669' : src.last_status === 'error' ? '#dc2626' : '#d97706',
                            }}
                          >
                            {src.last_status || '—'}
                          </div>
                        </div>
                      ) : (
                        'Chưa chạy'
                      )}
                    </td>
                    <td style={{ padding: '8px 10px', whiteSpace: 'nowrap', fontWeight: 700, color: '#7c3aed' }}>
                      +{src.total_entries_created} thẻ
                    </td>
                    <td style={{ padding: '8px 10px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                      <div style={{ display: 'inline-flex', gap: 5 }}>
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => onRunSource(src.id)}
                          title="Thu hoạch nguồn này ngay"
                          style={{
                            padding: '4px 8px',
                            borderRadius: 6,
                            border: '1px solid #fdba74',
                            background: '#fff7ed',
                            color: '#c2410c',
                            fontWeight: 700,
                            fontSize: 11,
                            cursor: 'pointer',
                          }}
                        >
                          {busy === `run-src-${src.id}` ? '...' : 'Chạy ngay'}
                        </button>
                        {onUpdateSource && (
                          <button
                            type="button"
                            disabled={!!busy}
                            onClick={() =>
                              onUpdateSource(src.id, {
                                list_status: src.list_status === 'excluded' ? 'allowed' : 'excluded',
                              })
                            }
                            title={src.list_status === 'excluded' ? 'Chuyển sang danh sách cho phép' : 'Đưa vào danh sách loại trừ'}
                            style={{
                              padding: '4px 8px',
                              borderRadius: 6,
                              border: `1px solid ${src.list_status === 'excluded' ? '#86efac' : '#fca5a5'}`,
                              background: src.list_status === 'excluded' ? '#f0fdf4' : '#fef2f2',
                              color: src.list_status === 'excluded' ? '#166534' : '#991b1b',
                              fontWeight: 700,
                              fontSize: 11,
                              cursor: 'pointer',
                            }}
                          >
                            {src.list_status === 'excluded' ? 'Cho phép' : 'Loại trừ'}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => onToggleSource(src.id, !src.enabled)}
                          style={{
                            padding: '4px 8px',
                            borderRadius: 6,
                            border: '1px solid #cbd5e1',
                            background: '#fff',
                            color: '#334155',
                            fontWeight: 600,
                            fontSize: 11,
                            cursor: 'pointer',
                          }}
                        >
                          {src.enabled ? 'Tắt' : 'Bật'}
                        </button>
                        <button
                          type="button"
                          disabled={!!busy}
                          onClick={() => onDeleteSource(src.id)}
                          title="Xóa nguồn"
                          style={{
                            padding: '4px 6px',
                            borderRadius: 6,
                            border: '1px solid #fecaca',
                            background: '#fff',
                            color: '#b91c1c',
                            cursor: 'pointer',
                          }}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {history.length > 0 && (
        <div style={{ borderTop: '1px solid #e2e8f0', paddingTop: 10 }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: '#475569', marginBottom: 6 }}>
            Lịch sử bài / link đã học gần đây ({history.length})
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 145, overflowY: 'auto' }}>
            {history.slice(0, 12).map((h) => (
              <div
                key={h.url_hash}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: 10,
                  fontSize: 12,
                  padding: '4px 8px',
                  borderRadius: 6,
                  background: '#f8fafc',
                }}
              >
                <a
                  href={h.url}
                  target="_blank"
                  rel="noreferrer"
                  style={{
                    color: '#0369a1',
                    textDecoration: 'none',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                    flex: 1,
                  }}
                >
                  {h.title || h.url}
                </a>
                <span style={{ color: '#059669', fontWeight: 700, whiteSpace: 'nowrap' }}>+{h.entries_created} thẻ</span>
                <span style={{ color: '#94a3b8', fontSize: 11, whiteSpace: 'nowrap' }}>
                  {h.harvested_at.replace('T', ' ').slice(0, 16)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
