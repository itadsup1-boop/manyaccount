import type { ReactNode } from 'react';
import { Layers, Newspaper, Users, Video } from 'lucide-react';
import { fmtNum, fmtPct, type ProductionStatsResponse } from '../types';

function CompactKpiTile({
  label,
  today,
  total,
  sub,
  accent,
  bg,
  icon,
  highlight = false,
}: {
  label: string;
  today: number;
  total: number;
  sub: string;
  accent: string;
  bg: string;
  icon: ReactNode;
  highlight?: boolean;
}) {
  return (
    <div
      style={{
        background: highlight ? 'linear-gradient(135deg, #0f172a, #1e293b)' : '#ffffff',
        color: highlight ? '#ffffff' : '#0f172a',
        borderRadius: '11px',
        border: highlight ? '1px solid #0f172a' : '1px solid #e2e8f0',
        padding: '10px 13px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: '10px',
      }}
    >
      <div style={{ minWidth: 0 }}>
        <div
          style={{
            fontSize: '11px',
            fontWeight: 700,
            color: highlight ? '#94a3b8' : '#64748b',
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
          }}
        >
          <span>{label}</span>
          <span
            style={{
              padding: '1px 6px',
              borderRadius: '999px',
              fontSize: '10.5px',
              fontWeight: 800,
              background: highlight
                ? 'rgba(52,211,153,0.18)'
                : today > 0
                  ? '#ecfdf5'
                  : '#f1f5f9',
              color: highlight ? '#34d399' : today > 0 ? '#059669' : '#64748b',
            }}
          >
            +{fmtNum(today)} hôm nay
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: '7px', marginTop: '3px', flexWrap: 'wrap' }}>
          <span style={{ fontSize: '20px', fontWeight: 900, lineHeight: 1.1, letterSpacing: '-0.02em' }}>
            {fmtNum(total)}
          </span>
          <span style={{ fontSize: '11px', color: highlight ? '#94a3b8' : '#64748b' }}>{sub}</span>
        </div>
      </div>

      <div
        style={{
          width: 30,
          height: 30,
          borderRadius: '8px',
          background: highlight ? 'rgba(255,255,255,0.12)' : bg,
          color: highlight ? '#34d399' : accent,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          flexShrink: 0,
        }}
      >
        {icon}
      </div>
    </div>
  );
}

export function StatsKpiSections({ data }: { data: ProductionStatsResponse }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(215px, 1fr))', gap: '10px' }}>
      <CompactKpiTile
        label={`Tổng (${data.today_date})`}
        today={data.today.total}
        total={data.all_time.total}
        sub="lũy kế 6 kênh"
        accent="#0f172a"
        bg="#f8fafc"
        icon={<Layers size={15} />}
        highlight
      />
      <CompactKpiTile
        label="TikTok"
        today={data.today.tiktok}
        total={data.all_time.tiktok}
        sub={fmtPct(data.all_time.tiktok, data.all_time.total)}
        accent="#059669"
        bg="#ecfdf5"
        icon={<Video size={15} />}
      />
      <CompactKpiTile
        label="Facebook"
        today={data.today.facebook}
        total={data.all_time.facebook}
        sub={`${fmtNum(data.all_time.facebook_page)}P + ${fmtNum(data.all_time.facebook_group)}G`}
        accent="#2563eb"
        bg="#eff6ff"
        icon={<Users size={15} />}
      />
      <CompactKpiTile
        label="Bài Báo"
        today={data.today.article}
        total={data.all_time.article}
        sub={fmtPct(data.all_time.article, data.all_time.total)}
        accent="#4f46e5"
        bg="#eef2ff"
        icon={<Newspaper size={15} />}
      />
    </div>
  );
}
