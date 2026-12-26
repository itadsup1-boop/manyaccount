import { ExternalLink, History, RefreshCw } from 'lucide-react';
import type { YouTubeHistoryItem } from '../../../api/youtubeApi';

interface YouTubeHistoryTabProps {
  history: YouTubeHistoryItem[];
  loadingHistory: boolean;
  onRefresh: () => void;
}

export default function YouTubeHistoryTab({
  history,
  loadingHistory,
  onRefresh,
}: YouTubeHistoryTabProps) {
  return (
    <section className="yt-card">
      <div className="yt-card__head">
        <div>
          <h2 className="yt-card__title">
            <History size={17} color="#0f172a" /> Lịch sử YouTube Shorts đã tải &amp; dựng ({history.length})
          </h2>
        </div>
        <button type="button" className="btn btn-ghost" onClick={onRefresh}>
          <RefreshCw size={15} /> Làm mới
        </button>
      </div>

      {loadingHistory && history.length === 0 ? (
        <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>Đang tải lịch sử...</div>
      ) : history.length === 0 ? (
        <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>
          Chưa có video YouTube Shorts nào được dựng.
        </div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table className="yt-history-table">
            <thead>
              <tr>
                <th>Video YouTube Short</th>
                <th>Nguồn</th>
                <th>Ngày đăng YT</th>
                <th>Kênh đích</th>
                <th>Trạng thái</th>
                <th>Google Drive</th>
              </tr>
            </thead>
            <tbody>
              {history.map((row, idx) => (
                <tr key={`${row.video_id}-${row.target_channel}-${idx}`}>
                  <td>
                    <a
                      href={row.url}
                      target="_blank"
                      rel="noreferrer"
                      style={{ fontWeight: 700, color: '#0f172a', textDecoration: 'none' }}
                    >
                      {row.title || row.video_id}
                    </a>
                  </td>
                  <td>{row.source_name}</td>
                  <td>{row.upload_date || '—'}</td>
                  <td>
                    <span className="yt-badge yt-badge--blue">@{row.target_channel}</span>
                  </td>
                  <td>
                    <span
                      className={`yt-badge ${
                        row.status === 'done'
                          ? 'yt-badge--all'
                          : row.status === 'failed'
                            ? 'yt-badge--red'
                            : ''
                      }`}
                    >
                      {row.status}
                    </span>
                  </td>
                  <td>
                    {row.drive_link ? (
                      <a
                        href={row.drive_link}
                        target="_blank"
                        rel="noreferrer"
                        style={{ color: '#2563eb', fontWeight: 700 }}
                      >
                        Mở Drive <ExternalLink size={11} />
                      </a>
                    ) : (
                      '—'
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
