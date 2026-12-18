import {
  AlertCircle,
  CheckCircle2,
  Clock,
  Download,
  Film,
  Mic,
  Pause,
  Play,
  RefreshCw,
  Trash2,
  X,
} from 'lucide-react';
import {
  formatFileSize,
  type AffiliateMediaFile,
  type OutputVideoItem,
  type RenderQueueItem,
} from '../types';

interface AffiliateQueueTabProps {
  queue: RenderQueueItem[];
  isRendering: boolean;
  onToggleRender: () => void;
  onRefreshQueue: () => void;
  onRemoveItem: (id: string) => void;
  onClearFinished: () => void;
}

export function AffiliateQueueTab({
  queue,
  isRendering,
  onToggleRender,
  onRefreshQueue,
  onRemoveItem,
  onClearFinished,
}: AffiliateQueueTabProps) {
  return (
    <div className="tab-pane-content">
      <div className="queue-action-header" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '14px', flexWrap: 'wrap', gap: '10px' }}>
        <button
          type="button"
          className={`btn-render-toggle ${isRendering ? 'stop' : 'start'}`}
          onClick={onToggleRender}
          style={{
            backgroundColor: isRendering ? '#dc2626' : '#16a34a',
            color: '#ffffff',
            border: 'none',
            padding: '10px 20px',
            borderRadius: '8px',
            fontWeight: 700,
            cursor: 'pointer',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          {isRendering ? (
            <>
              <Pause size={16} /> Tạm Dừng Tiến Trình Render
            </>
          ) : (
            <>
              <Play size={16} /> Bắt Đầu Render Queue
            </>
          )}
        </button>

        <div style={{ display: 'flex', gap: '8px' }}>
          <button
            type="button"
            className="btn-refresh-subtle"
            onClick={onClearFinished}
            style={{ padding: '8px 14px', borderRadius: '6px', border: '1px solid var(--border)', background: '#ffffff', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px' }}
          >
            <Trash2 size={14} /> Dọn Job Đã Xong
          </button>
          <button
            type="button"
            className="btn-refresh-subtle"
            onClick={onRefreshQueue}
            style={{ padding: '8px 14px', borderRadius: '6px', border: '1px solid var(--border)', background: '#ffffff', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px' }}
          >
            <RefreshCw size={14} /> Làm Mới Trạng Thái
          </button>
        </div>
      </div>

      <div className="clean-white-card">
        <div className="table-wrapper">
          <table className="clean-table">
            <thead>
              <tr>
                <th>STT</th>
                <th>Engine</th>
                <th>Ảnh Nhân Vật</th>
                <th>Video Mẫu</th>
                <th>Voice</th>
                <th>Trạng Thái</th>
                <th>Tiến Độ & Ghi Chú</th>
                <th>Thao Tác</th>
              </tr>
            </thead>
            <tbody>
              {queue.length === 0 ? (
                <tr>
                  <td colSpan={8} className="empty-table-row" style={{ textAlign: 'center', padding: '30px', color: 'var(--text-muted)' }}>
                    Hàng chờ hiện đang trống. Chọn Engine (Google Flow hoặc Grok AI) rồi thêm media từ tab "Quản Lý Kho Media".
                  </td>
                </tr>
              ) : (
                queue.map((item, index) => {
                  const isFlowJob = (item.video_engine || 'flow') === 'flow';
                  return (
                    <tr key={item.id}>
                      <td>#{index + 1}</td>
                      <td>
                        <span
                          style={{
                            display: 'inline-block',
                            padding: '3px 9px',
                            borderRadius: '999px',
                            fontSize: '12px',
                            fontWeight: 700,
                            backgroundColor: isFlowJob ? '#ccfbf1' : '#dbeafe',
                            color: isFlowJob ? '#0f766e' : '#1d4ed8',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {isFlowJob ? 'Google Flow' : 'Grok AI'}
                        </span>
                      </td>
                      <td>📸 {item.image_file}</td>
                      <td>🎬 {item.video_file}</td>
                      <td>🎙️ {item.audio_file}</td>
                      <td>
                        <span className={`status-tag status-${item.status}`}>
                          {item.status === 'completed' && <CheckCircle2 size={12} />}
                          {item.status === 'processing' && <RefreshCw size={12} className="animate-spin" />}
                          {item.status === 'pending' && <Clock size={12} />}
                          {item.status === 'failed' && <AlertCircle size={12} />}
                          {item.status}
                        </span>
                      </td>
                      <td>
                        <div style={{ fontSize: '13px' }}>{item.note}</div>
                        {item.status === 'processing' && item.progress > 0 && (
                          <div style={{ marginTop: '4px', height: '5px', width: '100%', backgroundColor: '#e2e8f0', borderRadius: '999px', overflow: 'hidden' }}>
                            <div style={{ height: '100%', width: `${Math.min(100, item.progress)}%`, backgroundColor: '#0f766e', transition: 'width 0.3s ease' }} />
                          </div>
                        )}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn-trash-icon"
                          disabled={item.status === 'processing'}
                          title={item.status === 'processing' ? 'Đang chạy' : 'Xóa khỏi hàng đợi'}
                          onClick={() => onRemoveItem(item.id)}
                          style={{ border: 'none', background: 'transparent', cursor: item.status === 'processing' ? 'not-allowed' : 'pointer', color: '#ef4444', opacity: item.status === 'processing' ? 0.4 : 1 }}
                        >
                          <Trash2 size={15} />
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

interface AffiliateOutputsTabProps {
  outputs: OutputVideoItem[];
  onRefreshOutputs: () => void;
  onDeleteOutput: (filename: string) => void;
}

export function AffiliateOutputsTab({
  outputs,
  onRefreshOutputs,
  onDeleteOutput,
}: AffiliateOutputsTabProps) {
  return (
    <div className="tab-pane-content">
      <div className="clean-white-card">
        <div className="card-section-header" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingBottom: '16px', borderBottom: '1px solid var(--border)' }}>
          <div>
            <h3><Film size={18} /> Kho Video Thành Phẩm (Render Outputs)</h3>
            <p>Danh sách các Video Affiliate đã ghép nối hoàn chỉnh trong thư mục downloads.</p>
          </div>
          <button
            type="button"
            className="btn-refresh-subtle"
            onClick={onRefreshOutputs}
            style={{ padding: '8px 14px', borderRadius: '6px', border: '1px solid var(--border)', background: '#ffffff', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px' }}
          >
            <RefreshCw size={14} /> Tải Lại Danh Sách
          </button>
        </div>

        <div className="card-section-body" style={{ marginTop: '20px' }}>
          {outputs.length === 0 ? (
            <div style={{ textAlign: 'center', padding: '40px 20px', color: 'var(--text-muted)' }}>
              <Film size={36} style={{ marginBottom: '10px', opacity: 0.5 }} />
              <p>Chưa có video thành phẩm nào được tạo. Hãy chạy Render Queue để sinh video mới!</p>
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: '20px' }}>
              {outputs.map((out) => (
                <div
                  key={out.id}
                  style={{
                    backgroundColor: '#ffffff',
                    borderRadius: '12px',
                    border: '1px solid var(--border)',
                    overflow: 'hidden',
                    boxShadow: 'var(--shadow-sm)',
                    display: 'flex',
                    flexDirection: 'column',
                  }}
                >
                  <div style={{ backgroundColor: '#0f172a', aspectRatio: '16/9', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <video controls src={out.url} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
                  </div>
                  <div style={{ padding: '14px', flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
                    <div>
                      <h4 style={{ fontSize: '14px', fontWeight: 700, color: 'var(--text-primary)', wordBreak: 'break-all', marginBottom: '6px' }}>
                        {out.filename}
                      </h4>
                      <div style={{ fontSize: '12px', color: 'var(--text-muted)', display: 'flex', gap: '12px' }}>
                        <span>💾 {formatFileSize(out.size)}</span>
                        <span>🕒 {out.created_at}</span>
                      </div>
                    </div>

                    <div style={{ marginTop: '14px', display: 'flex', gap: '8px' }}>
                      <a
                        href={out.url}
                        download={out.filename}
                        style={{
                          flex: 1,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          gap: '6px',
                          backgroundColor: '#4f46e5',
                          color: '#ffffff',
                          textDecoration: 'none',
                          padding: '8px 12px',
                          borderRadius: '6px',
                          fontWeight: 600,
                          fontSize: '13px',
                        }}
                      >
                        <Download size={14} /> Tải Video MP4
                      </a>
                      <button
                        type="button"
                        title="Xóa video này"
                        onClick={() => onDeleteOutput(out.filename)}
                        style={{
                          padding: '8px 10px',
                          borderRadius: '6px',
                          border: '1px solid #fecaca',
                          backgroundColor: '#fef2f2',
                          color: '#dc2626',
                          cursor: 'pointer',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                        }}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function AffiliatePreviewModal({
  media,
  onClose,
}: {
  media: AffiliateMediaFile;
  onClose: () => void;
}) {
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-content" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Xem Trước Media: {media.name}</h3>
          <button type="button" className="close-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div className="modal-body">
          {media.type === 'image' && <img src={media.url} alt={media.name} className="modal-preview-img" />}
          {media.type === 'video' && <video controls autoPlay src={media.url} className="modal-preview-video" />}
          {media.type === 'audio' && (
            <div className="audio-player-modal">
              <Mic size={36} className="audio-icon-large" />
              <audio controls autoPlay src={media.url} className="modal-preview-audio" />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
