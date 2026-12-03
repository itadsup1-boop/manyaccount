import { Clock, ExternalLink, Play, RefreshCw, Search, Sparkles, Square } from 'lucide-react';
import type { NewsVideosStatus, PreviewItem, VneGoConfig } from '../types';
import { ChannelBadge, SourceBadge, StatusPill } from './NewsVideosBadges';

interface Props {
  config: VneGoConfig;
  status: NewsVideosStatus;
  previewItems: PreviewItem[];
  previewLoading: boolean;
  onPreview: () => void;
  onStart: (loopMode: boolean) => void;
  onStop: () => void;
  onRefreshStatus: () => void;
}

export default function NewsVideosPipelineTab({
  config,
  status,
  previewItems,
  previewLoading,
  onPreview,
  onStart,
  onStop,
  onRefreshStatus,
}: Props) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      <div className="card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 16 }}>Điều khiển Pipeline Video Nhà Báo</h3>
          <p style={{ margin: '4px 0 0', fontSize: 13, color: 'var(--text-secondary)' }}>
            Đang bật <strong>{(config.enabled_sources || []).length}</strong> nguồn báo · Kiểu dựng:{' '}
            <strong>
              {config.edit_mode === 'intro_frame_body_clean_ai_voice'
                ? 'Intro có Frame + Body video sạch dùng Voice Script AI'
                : config.edit_mode === 'hook_then_original'
                  ? 'Hook AI + Tiếng gốc'
                  : config.edit_mode === 'full_ai_voiceover'
                    ? 'Full Frame + Voice AI'
                    : 'Tự động (Full Frame + Voice AI)'}
            </strong>{' '}
            · Phạm vi: <strong>{config.max_age_days > 0 ? `${config.max_age_days} ngày gần nhất` : 'Chỉ hôm nay'}</strong> · Tối đa{' '}
            <strong>{config.max_videos_per_run}</strong> bài/lượt.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn"
            onClick={onPreview}
            disabled={previewLoading}
            style={{ background: '#f8fafc', border: '1px solid #cbd5e1', color: '#0f172a' }}
          >
            <Search size={16} /> {previewLoading ? 'Đang quét các nguồn báo...' : 'Quét thử & Xem phân kênh'}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onStart(false)}
            disabled={status.is_running}
          >
            <Play size={16} /> Chạy 1 lượt ngay
          </button>
          <button
            type="button"
            className="btn btn-success"
            onClick={() => onStart(true)}
            disabled={status.is_running}
          >
            <Clock size={16} /> Chạy tự động ({config.interval_minutes}p/lần)
          </button>
          {status.is_running && (
            <button
              type="button"
              className="btn"
              onClick={onStop}
              style={{ background: '#fee2e2', color: '#b91c1c', border: '1px solid #fecaca' }}
            >
              <Square size={16} /> Dừng
            </button>
          )}
        </div>
      </div>

      {previewItems.length > 0 && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6 }}>
              <Sparkles size={16} color="#4f46e5" /> Kết quả quét thử trong ngày ({previewItems.length} video)
            </h3>
            <span style={{ fontSize: 12, color: '#64748b' }}>
              Sẵn sàng: <strong>{previewItems.filter((x) => x.status === 'ready').length}</strong> · Trùng/Đã làm:{' '}
              <strong>{previewItems.filter((x) => x.status !== 'ready').length}</strong>
            </span>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #e2e8f0', textAlign: 'left', color: '#64748b' }}>
                  <th style={{ padding: '8px 10px' }}>Nguồn</th>
                  <th style={{ padding: '8px 10px' }}>Tiêu đề video</th>
                  <th style={{ padding: '8px 10px' }}>Mục gốc</th>
                  <th style={{ padding: '8px 10px' }}>Thời gian</th>
                  <th style={{ padding: '8px 10px' }}>Độ dài</th>
                  <th style={{ padding: '8px 10px' }}>Xếp vào kênh</th>
                  <th style={{ padding: '8px 10px' }}>Trạng thái & Lý do phân tích</th>
                </tr>
              </thead>
              <tbody>
                {previewItems.map((item) => (
                  <tr key={`${item.source_portal || 'vnego'}-${item.vid || item.aid}`} style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                      <SourceBadge portal={item.source_portal} label={item.source_label} />
                    </td>
                    <td style={{ padding: '9px 10px', maxWidth: 340 }}>
                      <a
                        href={item.url}
                        target="_blank"
                        rel="noreferrer"
                        style={{ color: '#0f172a', fontWeight: 600, textDecoration: 'none' }}
                      >
                        {item.title} <ExternalLink size={11} style={{ display: 'inline', marginLeft: 3 }} />
                      </a>
                    </td>
                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap', color: '#475569' }}>{item.category}</td>
                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap', color: '#475569' }}>{item.time_post}</td>
                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>{item.duration}s</td>
                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                      <ChannelBadge channel={item.routed_channel} />
                    </td>
                    <td style={{ padding: '9px 10px' }}>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                        <div>
                          <StatusPill status={item.status} />
                        </div>
                        <span style={{ fontSize: 12, color: '#64748b' }}>
                          {item.skip_reason || item.route_reason}
                        </span>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <h3 style={{ margin: 0, fontSize: 15 }}>Nhật ký chạy realtime</h3>
          <button
            type="button"
            onClick={onRefreshStatus}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              padding: '4px 10px',
              borderRadius: 6,
              border: '1px solid #cbd5e1',
              background: '#fff',
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            <RefreshCw size={12} /> Làm mới
          </button>
        </div>
        <pre
          style={{
            background: '#0f172a',
            color: '#e2e8f0',
            padding: 14,
            borderRadius: 10,
            minHeight: 240,
            maxHeight: 420,
            overflowY: 'auto',
            fontSize: 12,
            lineHeight: 1.55,
            margin: 0,
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
          }}
        >
          {status.logs.length
            ? status.logs.join('\n')
            : 'Chưa có log. Bấm "Quét thử & Xem phân kênh" hoặc "Chạy 1 lượt ngay" để bắt đầu.'}
        </pre>
      </div>
    </div>
  );
}
