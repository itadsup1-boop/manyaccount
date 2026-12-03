import {
  fmtNum,
  fmtPct,
  type ProductionStatsResponse,
  type StatsTableMode,
} from '../types';

function CellMetric({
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
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end' }}>
      <span style={{ fontSize: '11px', fontWeight: 700, color: today > 0 ? color : '#cbd5e1' }}>
        +{fmtNum(today)}
      </span>
      <span style={{ fontWeight: bold ? 800 : 600, color: total > 0 ? '#0f172a' : '#94a3b8' }}>
        {fmtNum(total)}
      </span>
    </div>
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
        borderRadius: '14px',
        border: '1px solid #e2e8f0',
        overflow: 'hidden',
        boxShadow: '0 1px 3px rgba(15, 23, 42, 0.04)',
      }}
    >
      <div
        style={{
          padding: '16px 20px',
          borderBottom: '1px solid #e2e8f0',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
        }}
      >
        <div>
          <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 800, color: '#0f172a' }}>
            Chi Tiết Theo Từng Kênh × Từng Nguồn
          </h3>
          <p style={{ margin: '2px 0 0', fontSize: '12px', color: '#64748b' }}>
            Theo dõi trực tiếp số bài/video của từng kênh từ Bài Báo, TikTok và Facebook
          </p>
        </div>

        <div style={{ display: 'inline-flex', background: '#f1f5f9', padding: '3px', borderRadius: '10px', gap: '2px' }}>
          {(
            [
              { id: 'both', label: 'Hôm nay & Tổng' },
              { id: 'today', label: 'Chỉ Hôm nay' },
              { id: 'all_time', label: 'Chỉ Toàn thời gian' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setTableMode(tab.id)}
              style={{
                padding: '6px 12px',
                borderRadius: '8px',
                border: 'none',
                fontSize: '12px',
                fontWeight: 700,
                cursor: 'pointer',
                background: tableMode === tab.id ? '#ffffff' : 'transparent',
                color: tableMode === tab.id ? '#0f172a' : '#64748b',
                boxShadow: tableMode === tab.id ? '0 1px 2px rgba(0,0,0,0.08)' : 'none',
              }}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px' }}>
          <thead>
            <tr style={{ background: '#f8fafc', borderBottom: '1px solid #e2e8f0', color: '#475569', textAlign: 'left' }}>
              <th style={{ padding: '12px 18px', fontWeight: 700 }}>Kênh</th>
              <th style={{ padding: '12px 14px', fontWeight: 700, textAlign: 'right' }}>Bài Báo</th>
              <th style={{ padding: '12px 14px', fontWeight: 700, textAlign: 'right' }}>TikTok</th>
              <th style={{ padding: '12px 14px', fontWeight: 700, textAlign: 'right' }}>Facebook (Page + Group)</th>
              <th style={{ padding: '12px 18px', fontWeight: 700, textAlign: 'right' }}>
                {tableMode === 'today' ? 'Tổng hôm nay' : tableMode === 'all_time' ? 'Tổng kênh' : 'Hôm nay / Tổng'}
              </th>
              <th style={{ padding: '12px 18px', fontWeight: 700, width: '180px' }}>Tỷ trọng</th>
            </tr>
          </thead>
          <tbody>
            {data.channels.map((ch) => {
              const rowTotal = tableMode === 'today' ? ch.today.total : ch.all_time.total;
              const barPct = Math.round((rowTotal / maxChannelTotal) * 100);
              return (
                <tr key={ch.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                  <td style={{ padding: '13px 18px' }}>
                    <div style={{ fontWeight: 700, color: '#0f172a' }}>{ch.name}</div>
                    <div style={{ fontSize: '11px', color: '#64748b' }}>@{ch.id}</div>
                  </td>
                  <td style={{ padding: '13px 14px', textAlign: 'right' }}>
                    <CellMetric today={ch.today.article} total={ch.all_time.article} mode={tableMode} color="#4f46e5" />
                  </td>
                  <td style={{ padding: '13px 14px', textAlign: 'right' }}>
                    <CellMetric today={ch.today.tiktok} total={ch.all_time.tiktok} mode={tableMode} color="#059669" />
                  </td>
                  <td style={{ padding: '13px 14px', textAlign: 'right' }}>
                    <CellMetric today={ch.today.facebook} total={ch.all_time.facebook} mode={tableMode} color="#2563eb" />
                    {ch.all_time.facebook > 0 && (
                      <div style={{ fontSize: '11px', color: '#64748b', marginTop: '2px' }}>
                        {tableMode === 'today'
                          ? `${ch.today.facebook_page}P + ${ch.today.facebook_group}G`
                          : `${fmtNum(ch.all_time.facebook_page)}P + ${fmtNum(ch.all_time.facebook_group)}G`}
                      </div>
                    )}
                  </td>
                  <td style={{ padding: '13px 18px', textAlign: 'right' }}>
                    {tableMode === 'today' ? (
                      <span style={{ fontWeight: 800, fontSize: '15px', color: ch.today.total > 0 ? '#059669' : '#94a3b8' }}>
                        {fmtNum(ch.today.total)}
                      </span>
                    ) : tableMode === 'all_time' ? (
                      <span style={{ fontWeight: 800, fontSize: '15px', color: '#0f172a' }}>
                        {fmtNum(ch.all_time.total)}
                      </span>
                    ) : (
                      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end' }}>
                        <span style={{ fontSize: '12px', fontWeight: 700, color: ch.today.total > 0 ? '#059669' : '#94a3b8' }}>
                          +{fmtNum(ch.today.total)} hôm nay
                        </span>
                        <span style={{ fontWeight: 800, fontSize: '15px', color: '#0f172a' }}>
                          {fmtNum(ch.all_time.total)}
                        </span>
                      </div>
                    )}
                  </td>
                  <td style={{ padding: '13px 18px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <div style={{ flex: 1, height: '8px', background: '#f1f5f9', borderRadius: '999px', overflow: 'hidden' }}>
                        <div
                          style={{
                            width: `${barPct}%`,
                            height: '100%',
                            background: 'linear-gradient(90deg, #4f46e5, #06b6d4)',
                            borderRadius: '999px',
                            transition: 'width 0.35s ease',
                          }}
                        />
                      </div>
                      <span style={{ fontSize: '11px', fontWeight: 600, color: '#64748b', minWidth: '38px', textAlign: 'right' }}>
                        {fmtPct(rowTotal, tableMode === 'today' ? data.today.total : data.all_time.total)}
                      </span>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr style={{ background: '#f8fafc', borderTop: '2px solid #e2e8f0', fontWeight: 800 }}>
              <td style={{ padding: '14px 18px', color: '#0f172a' }}>TỔNG CỘNG (6 KÊNH)</td>
              <td style={{ padding: '14px 14px', textAlign: 'right' }}>
                <CellMetric today={data.today.article} total={data.all_time.article} mode={tableMode} color="#4f46e5" bold />
              </td>
              <td style={{ padding: '14px 14px', textAlign: 'right' }}>
                <CellMetric today={data.today.tiktok} total={data.all_time.tiktok} mode={tableMode} color="#059669" bold />
              </td>
              <td style={{ padding: '14px 14px', textAlign: 'right' }}>
                <CellMetric today={data.today.facebook} total={data.all_time.facebook} mode={tableMode} color="#2563eb" bold />
              </td>
              <td style={{ padding: '14px 18px', textAlign: 'right', color: '#0f172a', fontSize: '16px' }}>
                {tableMode === 'today'
                  ? fmtNum(data.today.total)
                  : tableMode === 'all_time'
                    ? fmtNum(data.all_time.total)
                    : `+${fmtNum(data.today.total)} / ${fmtNum(data.all_time.total)}`}
              </td>
              <td style={{ padding: '14px 18px', fontSize: '12px', color: '#475569' }}>100%</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  );
}
