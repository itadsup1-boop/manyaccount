import { ExternalLink, RefreshCw, Search } from 'lucide-react';

interface ArticleHistoryTabProps {
  processedLinks: any[];
  processedCount: number;
  processedSearch: string;
  setProcessedSearch: (value: string) => void;
  processedLoading: boolean;
  processedDuplicates: any[];
  onFetchProcessedLinks: () => void;
}

export function ArticleHistoryTab({
  processedLinks,
  processedCount,
  processedSearch,
  setProcessedSearch,
  processedLoading,
  processedDuplicates,
  onFetchProcessedLinks,
}: ArticleHistoryTabProps) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
        <div>
          <h3>🔎 Danh sách bài báo đã làm</h3>
          <p style={{ color: 'var(--text-secondary)', marginTop: '0.35rem', fontSize: '0.85rem' }}>
            Dữ liệu lấy từ bảng processed_links. Pipeline dùng chính bảng này để bỏ qua link đã xử lý.
          </p>
        </div>
        <button className="btn btn-ghost" onClick={onFetchProcessedLinks}>
          <RefreshCw size={16} /> Làm mới
        </button>
      </div>

      <div className="form-row" style={{ marginTop: '1rem' }}>
        <div className="form-group" style={{ flex: 1 }}>
          <label className="form-label">Dán link hoặc nhập từ khóa để kiểm tra trùng:</label>
          <input
            type="text"
            className="form-input"
            placeholder="VD: https://vnexpress.net/..."
            value={processedSearch}
            onChange={(e) => setProcessedSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') onFetchProcessedLinks();
            }}
          />
        </div>
        <div className="form-group">
          <button className="btn btn-primary" onClick={onFetchProcessedLinks}>
            <Search size={18} /> Kiểm tra
          </button>
        </div>
      </div>

      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginTop: '1rem',
          color: 'var(--text-secondary)',
          fontSize: '0.85rem',
        }}
      >
        <span>{processedLoading ? 'Đang tải...' : `Hiển thị ${processedCount} link gần nhất/tìm thấy`}</span>
        {processedSearch.trim() && !processedLoading && (
          <span style={{ color: processedCount > 0 ? 'var(--danger)' : 'var(--success)', fontWeight: 700 }}>
            {processedCount > 0 ? 'Link/từ khóa này đã có trong danh sách' : 'Chưa thấy link trùng'}
          </span>
        )}
      </div>

      {processedDuplicates.length > 0 && (
        <div
          style={{
            marginTop: '1rem',
            padding: '0.75rem',
            border: '1px solid var(--danger)',
            borderRadius: 8,
            color: 'var(--danger)',
          }}
        >
          Có {processedDuplicates.length} link bị lặp trong dữ liệu đang hiển thị.
        </div>
      )}

      <div style={{ marginTop: '1rem', overflowX: 'auto' }}>
        <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ borderBottom: '1px solid var(--border)' }}>
              <th style={{ padding: '0.65rem' }}>Link bài báo</th>
              <th style={{ padding: '0.65rem', width: 180 }}>Thời gian lưu</th>
              <th style={{ padding: '0.65rem', width: 80 }}>Mở</th>
            </tr>
          </thead>
          <tbody>
            {processedLinks.map((item, idx) => (
              <tr key={`${item.url || idx}-${idx}`} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                <td style={{ padding: '0.65rem', wordBreak: 'break-all' }}>{item.url}</td>
                <td style={{ padding: '0.65rem', color: 'var(--text-secondary)' }}>
                  {item.created_at ? new Date(item.created_at).toLocaleString('vi-VN') : '-'}
                </td>
                <td style={{ padding: '0.65rem' }}>
                  {item.url && (
                    <a
                      className="btn btn-ghost"
                      style={{ padding: '0.35rem 0.55rem' }}
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <ExternalLink size={16} />
                    </a>
                  )}
                </td>
              </tr>
            ))}
            {!processedLoading && processedLinks.length === 0 && (
              <tr>
                <td colSpan={3} style={{ padding: '1rem', textAlign: 'center', color: 'var(--text-secondary)' }}>
                  Chưa có link nào hoặc không tìm thấy kết quả.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
