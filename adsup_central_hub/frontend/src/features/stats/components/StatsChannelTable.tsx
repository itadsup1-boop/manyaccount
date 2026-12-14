import {
  fmtNum,
  fmtPct,
  type ProductionStatsResponse,
  type StatsTableMode,
} from '../types';

function CompactCell({
  today,
  total,
  mode,
  color,
  bold = false,
}: {
  today: number;
  total: number;
  mode: StatsTableMode;
  color: string;
  bold?: boolean;
}) {
  if (mode === 'today') {
    return (
      <span style={{ fontWeight: bold || today > 0 ? 700 : 500, color: today > 0 ? color : '#94a3b8' }}>
        {fmtNum(today)}
      </span>
    );
  }
  if (mode === 'all_time') {
    return (
      <span style={{ fontWeight: bold ? 800 : 600, color: total > 0 ? '#0f172a' : '#94a3b8' }}>
        {fmtNum(total)}
      </span>
    );
  }
  return (
    <span>
      <span style={{ fontWeight: bold ? 800 : 600, color: total > 0 ? '#0f172a' : '#94a3b8' }}>
        {fmtNum(total)}
      </span>
      {today > 0 && (
        <span style={{ fontSize: '10.5px', fontWeight: 700, color, marginInlineStart: '4px' }}>
          +{fmtNum(today)}
        </span>
      )}
    </span>
  );
}

interface StatsChannelTableProps {
  data: ProductionStatsResponse;
  tableMode: StatsTableMode;
  setTableMode: (mode: StatsTableMode) => void;
}

export function StatsChannelTable({
  data,
  tableMode,
  setTableMode,
}: StatsChannelTableProps) {
  const maxChannelTotal = Math.max(
    1,
    ...data.channels.map((c) => (tableMode === 'today' ? c.today.total : c.all_time.total)),
  );

  return (
    <div
      style={{
        background: '#ffffff',
        borderRadius: '11px',
        border: '1px solid #e2e8f0',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          padding: '8px 13px',
          borderBottom: '1px solid #e2e8f0',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '8px',
          background: '#f8fafc',
        }}
      >
        <span style={{ fontSize: '12.5px', fontWeight: 800, color: '#0f172a' }}>
          Sản lượng theo Kênh × Nguồn
        </span>

        <div style={{ display: 'inline-flex', background: '#e2e8f0', padding: '2px', borderRadius: '7px', gap: '2px' }}>
          {(
            [
              { id: 'both', label: 'Tổng (+Nay)' },
              { id: 'today', label: 'Hôm nay' },
              { id: 'all_time', label: 'Lũy kế' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setTableMode(tab.id)}
              style={{
                padding: '3px 8px',
                borderRadius: '5px',
                border: 'none',
                fontSize: '11px',
                fontWeight: 700,
                cursor: 'pointer',
                background: tableMode === tab.id ? '#ffffff' : 'transparent',
                color: tableMode === tab.id ? '#0f172a' : '#475569',
              }}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px' }}>
          <thead>
            <tr style={{ borderBottom: '1px solid #e2e8f0', color: '#64748b', textAlign: 'left', fontSize: '11px' }}>
              <th style={{ padding: '6px 12px', fontWeight: 700 }}>Kênh</th>
              <th style={{ padding: '6px 8px', fontWeight: 700, textAlign: 'right' }}>Báo</th>
              <th style={{ padding: '6px 8px', fontWeight: 700, textAlign: 'right' }}>TikTok</th>
              <th style={{ padding: '6px 8px', fontWeight: 700, textAlign: 'right' }}>FB</th>
              <th style={{ padding: '6px 10px', fontWeight: 700, textAlign: 'right' }}>Tổng</th>
              <th style={{ padding: '6px 12px', fontWeight: 700, width: '105px' }}>Tỷ trọng</th>
            </tr>
          </thead>
          <tbody>
            {data.channels.map((ch) => {
              const rowTotal = tableMode === 'today' ? ch.today.total : ch.all_time.total;
              const barPct = Math.round((rowTotal / maxChannelTotal) * 100);
              return (
                <tr key={ch.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                  <td style={{ padding: '6px 12px', whiteSpace: 'nowrap' }}>
                    <strong style={{ color: '#0f172a' }}>{ch.name}</strong>
                  </td>
                  <td style={{ padding: '6px 8px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                    <CompactCell today={ch.today.article} total={ch.all_time.article} mode={tableMode} color="#4f46e5" />
                  </td>
                  <td style={{ padding: '6px 8px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                    <CompactCell today={ch.today.tiktok} total={ch.all_time.tiktok} mode={tableMode} color="#059669" />
                  </td>
                  <td style={{ padding: '6px 8px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                    <CompactCell today={ch.today.facebook} total={ch.all_time.facebook} mode={tableMode} color="#2563eb" />
                  </td>
                  <td style={{ padding: '6px 10px', textAlign: 'right', whiteSpace: 'nowrap' }}>
                    <CompactCell today={ch.today.total} total={ch.all_time.total} mode={tableMode} color="#059669" bold />
                  </td>
                  <td style={{ padding: '6px 12px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <div style={{ flex: 1, height: '5px', background: '#f1f5f9', borderRadius: '999px', overflow: 'hidden' }}>
                        <div
                          style={{
                            width: `${barPct}%`,
                            height: '100%',
                            background: 'linear-gradient(90deg, #4f46e5, #06b6d4)',
                            borderRadius: '999px',
                          }}
                        />
                      </div>
                      <span style={{ fontSize: '10.5px', fontWeight: 600, color: '#64748b', minWidth: '32px', textAlign: 'right' }}>
                        {fmtPct(rowTotal, tableMode === 'today' ? data.today.total : data.all_time.total)}
                      </span>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
