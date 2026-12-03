import { RefreshCw } from 'lucide-react';
import type { HistoryItem } from '../types';
import { ChannelBadge, SourceBadge, StatusPill } from './NewsVideosBadges';

interface Props {
  historyItems: HistoryItem[];
  onRefresh: () => void;
}

export default function NewsVideosHistoryTab({ historyItems, onRefresh }: Props) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <h3 style={{ margin: 0, fontSize: 15 }}>Lịch sử video nhà báo đã xử lý</h3>
        <button
          type="button"
          onClick={onRefresh}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 4,
            padding: '5px 10px',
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
      {historyItems.length === 0 ? (
        <p style={{ color: '#64748b', fontSize: 13 }}>Chưa có video nào được xử lý.</p>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #e2e8f0', textAlign: 'left', color: '#64748b' }}>
                <th style={{ padding: '8px 10px' }}>Nguồn</th>
                <th style={{ padding: '8px 10px' }}>Tiêu đề</th>
                <th style={{ padding: '8px 10px' }}>Mục gốc</th>
                <th style={{ padding: '8px 10px' }}>Kênh đích</th>
                <th style={{ padding: '8px 10px' }}>Trạng thái</th>
                <th style={{ padding: '8px 10px' }}>Drive / Sheet</th>
                <th style={{ padding: '8px 10px' }}>Lý do phân kênh</th>
              </tr>
            </thead>
            <tbody>
              {historyItems.map((row, idx) => (
                <tr key={`${row.source_portal || 'vnego'}-${row.vid || row.aid}-${idx}`} style={{ borderBottom: '1px solid #f1f5f9' }}>
                  <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                    <SourceBadge portal={row.source_portal} label={row.source_label} />
                  </td>
                  <td style={{ padding: '9px 10px', maxWidth: 320 }}>
                    <a href={row.url} target="_blank" rel="noreferrer" style={{ color: '#0f172a', fontWeight: 600, textDecoration: 'none' }}>
                      {row.title}
                    </a>
                  </td>
                  <td style={{ padding: '9px 10px', whiteSpace: 'nowrap', color: '#475569' }}>{row.category}</td>
                  <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                    <ChannelBadge channel={row.routed_channel} />
                  </td>
                  <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                    <StatusPill status={row.status} />
                  </td>
                  <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                    {row.drive_link ? (
                      <a href={row.drive_link} target="_blank" rel="noreferrer" style={{ color: '#2563eb', fontWeight: 600 }}>
                        Drive {row.sheet_row ? `(Sheet #${row.sheet_row})` : ''}
                      </a>
                    ) : (
                      <span style={{ color: '#94a3b8' }}>—</span>
                    )}
                  </td>
                  <td style={{ padding: '9px 10px', fontSize: 12, color: '#64748b' }}>{row.route_reason || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
