import { useState } from 'react';
import { Globe, Play, Plus, RefreshCw, Rss, Trash2, Video } from 'lucide-react';
import {
  KNOWLEDGE_SOURCE_TYPE_LABELS,
  type HarvestHistoryItem,
  type KnowledgeSourceItem,
  type KnowledgeSourceType,
} from '../types';

interface KnowledgeHarvesterCardProps {
  channelId: string;
  channelDisplayName: string;
  sources: KnowledgeSourceItem[];
  history: HarvestHistoryItem[];
  busy: string;
  onAddSource: (payload: {
    channel_id: string;
    url: string;
    source_type: string;
    label: string;
    max_items_per_run: number;
  }) => Promise<void>;
  onToggleSource: (sourceId: number, enabled: boolean) => Promise<void>;
  onDeleteSource: (sourceId: number) => Promise<void>;
  onRunSource: (sourceId: number) => Promise<void>;
  onRunChannelHarvest: () => Promise<void>;
  onSeedDefaults: () => Promise<void>;
}

const inputStyle: React.CSSProperties = {
  width: '100%',
  boxSizing: 'border-box',
  padding: '8px 11px',
  borderRadius: 8,
  border: '1px solid #cbd5e1',
  fontSize: 13,
  color: '#0f172a',
  background: '#fff',
};

const SOURCE_BADGE_STYLES: Record<KnowledgeSourceType, { bg: string; fg: string }> = {
  rss: { bg: '#ffedd5', fg: '#9a3412' },
  google_trends: { bg: '#dcfce7', fg: '#166534' },
  youtube: { bg: '#fee2e2', fg: '#991b1b' },
  url: { bg: '#e0f2fe', fg: '#075985' },
};

export function KnowledgeHarvesterCard({
  channelId,
  channelDisplayName,
  sources,
  history,
  busy,
  onAddSource,
  onToggleSource,
  onDeleteSource,
  onRunSource,
  onRunChannelHarvest,
  onSeedDefaults,
}: KnowledgeHarvesterCardProps) {
  const [newScope, setNewScope] = useState<'channel' | '_global'>('channel');
  const [newType, setNewType] = useState<string>('');
  const [newLabel, setNewLabel] = useState('');
  const [newUrl, setNewUrl] = useState('');
  const [newMaxItems, setNewMaxItems] = useState<number>(2);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newUrl.trim()) return;
    await onAddSource({
      channel_id: newScope === '_global' ? '_global' : channelId,
      url: newUrl.trim(),
      source_type: newType,
      label: newLabel.trim(),
      max_items_per_run: newMaxItems,
    });
    setNewLabel('');
    setNewUrl('');
  };

  return (
    <div
      style={{
        background: '#fff',
        borderRadius: 12,
        border: '1px solid #e2e8f0',
        padding: 16,
        display: 'flex',
        flexDirection: 'column',
        gap: 14,
      }}
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 10,
        }}
      >
        <div>
          <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
            <Rss size={17} color="#ea580c" />
            Nguồn Tự Động Thu Hoạch Tri Thức — RSS / Google Trends VN / YouTube ({sources.length} nguồn)
          </h3>
          <p style={{ margin: '3px 0 0', fontSize: 12, color: '#64748b' }}>
            Tự chạy định kỳ mỗi 24h cho kênh <strong>{channelDisplayName}</strong>, tự chống học trùng URL, tự lọc bài lệch ngành và giới hạn tối đa 15 thẻ mới/ngày/kênh.
          </p>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            disabled={!!busy}
            onClick={onSeedDefaults}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 12px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: '#fff',
              color: '#334155',
              fontWeight: 700,
              fontSize: 12,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <RefreshCw size={14} />
            {busy === 'seed-sources' ? 'Đang nạp...' : 'Nạp bộ nguồn chuẩn (6 kênh)'}
          </button>

          <button
            type="button"
            disabled={!!busy}
            onClick={onRunChannelHarvest}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 13px',
              borderRadius: 8,
              border: 'none',
              background: '#ea580c',
              color: '#fff',
              fontWeight: 700,
              fontSize: 12,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <Play size={14} />
            {busy === 'harvest-channel'
              ? 'Đang thu hoạch...'
              : `Thu hoạch ${channelDisplayName} ngay`}
          </button>
        </div>
      </div>

      {/* Add Source Form */}
      <form
        onSubmit={handleSubmit}
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
          gap: 8,
          padding: 12,
          borderRadius: 10,
          background: '#f8fafc',
          border: '1px solid #e2e8f0',
          alignItems: 'center',
        }}
      >
        <input
          type="url"
          required
          value={newUrl}
          onChange={(e) => setNewUrl(e.target.value)}
          placeholder="URL RSS / Google Trends / YouTube / bài web..."
          style={{ ...inputStyle, gridColumn: 'span 2' }}
        />
        <input
          type="text"
          value={newLabel}
          onChange={(e) => setNewLabel(e.target.value)}
          placeholder="Tên gợi nhớ (VD: CafeF BĐS)"
          style={inputStyle}
        />
        <select
          value={newType}
          onChange={(e) => setNewType(e.target.value)}
          style={inputStyle}
        >
          <option value="">Tự nhận diện loại nguồn</option>
          <option value="rss">RSS Báo Chuyên Ngành</option>
          <option value="google_trends">Google Trends VN</option>
          <option value="youtube">YouTube (Phụ Đề)</option>
          <option value="url">Trang Web / Tài Liệu</option>
        </select>
        <select
          value={newScope}
          onChange={(e) => setNewScope(e.target.value as 'channel' | '_global')}
          style={inputStyle}
        >
          <option value="channel">Kênh {channelDisplayName}</option>
          <option value="_global">Toàn hệ thống</option>
        </select>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <input
            type="number"
            min={1}
            max={6}
            value={newMaxItems}
            onChange={(e) => setNewMaxItems(Math.max(1, Math.min(6, Number(e.target.value) || 2)))}
            title="Số bài tối đa học mỗi lượt"
            style={{ ...inputStyle, width: 62 }}
          />
          <button
            type="submit"
            disabled={!!busy}
            style={{
              flex: 1,
              display: 'inline-flex',
              justifyContent: 'center',
              alignItems: 'center',
              gap: 5,
              padding: '8px 12px',
              borderRadius: 8,
              border: 'none',
              background: '#0f172a',
              color: '#fff',
              fontWeight: 700,
              fontSize: 12,
              cursor: busy ? 'wait' : 'pointer',
              whiteSpace: 'nowrap',
            }}
          >
            <Plus size={14} /> Thêm Nguồn
          </button>
        </div>
      </form>

      {/* Source List */}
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
                  <tr
                    key={src.id}
                    style={{
                      borderBottom: '1px solid #f1f5f9',
                      opacity: src.enabled ? 1 : 0.55,
                    }}
                  >
                    <td style={{ padding: '8px 10px' }}>
                      <div style={{ fontWeight: 700, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 5 }}>
                        {src.source_type === 'youtube' ? (
                          <Video size={14} color="#dc2626" />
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

      {/* Recent Harvested URLs */}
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
                <span style={{ color: '#059669', fontWeight: 700, whiteSpace: 'nowrap' }}>
                  +{h.entries_created} thẻ
                </span>
                <span style={{ color: '#94a3b8', fontSize: 11, whiteSpace: 'nowrap' }}>
                  {h.harvested_at.replace('T', ' ').slice(0, 16)}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
