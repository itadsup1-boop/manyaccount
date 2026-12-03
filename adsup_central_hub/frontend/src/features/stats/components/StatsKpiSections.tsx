import type { ReactNode } from 'react';
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Layers,
  Newspaper,
  Users,
  Video,
} from 'lucide-react';
import { fmtNum, fmtPct, type ProductionStatsResponse } from '../types';

function StatsKpiCard({
  title,
  value,
  subtitle,
  accent,
  bg,
  icon,
  highlight = false,
}: {
  title: string;
  value: string;
  subtitle: string;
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
        borderRadius: '14px',
        border: highlight ? '1px solid #0f172a' : '1px solid #e2e8f0',
        padding: '16px 18px',
        display: 'flex',
        flexDirection: 'column',
        gap: '10px',
        boxShadow: '0 1px 3px rgba(15, 23, 42, 0.05)',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <span style={{ fontSize: '13px', fontWeight: 700, color: highlight ? '#cbd5e1' : '#475569' }}>
          {title}
        </span>
        <div
          style={{
            width: 34,
            height: 34,
            borderRadius: '10px',
            background: highlight ? 'rgba(255,255,255,0.12)' : bg,
            color: highlight ? '#34d399' : accent,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          {icon}
        </div>
      </div>
      <div style={{ fontSize: '28px', fontWeight: 900, lineHeight: 1.1, letterSpacing: '-0.02em' }}>
        {value}
      </div>
      <div style={{ fontSize: '12px', color: highlight ? '#94a3b8' : '#64748b' }}>{subtitle}</div>
    </div>
  );
}

export function StatsKpiSections({ data }: { data: ProductionStatsResponse }) {
  return (
    <>
      <div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '10px' }}>
          <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Activity size={17} color="#059669" />
            Sản Lượng Hôm Nay ({data.today_date})
          </h3>
          <span style={{ fontSize: '12px', color: '#64748b' }}>Giờ Việt Nam (UTC+7)</span>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '14px' }}>
          <StatsKpiCard
            title="Tổng Hôm Nay"
            value={fmtNum(data.today.total)}
            subtitle="Tất cả 6 kênh & 3 nguồn"
            accent="#0f172a"
            bg="#f8fafc"
            icon={<Layers size={20} />}
            highlight
          />
          <StatsKpiCard
            title="Nguồn TikTok"
            value={fmtNum(data.today.tiktok)}
            subtitle={`${fmtPct(data.today.tiktok, data.today.total)} hôm nay`}
            accent="#059669"
            bg="#ecfdf5"
            icon={<Video size={20} />}
          />
          <StatsKpiCard
            title="Nguồn Facebook"
            value={fmtNum(data.today.facebook)}
            subtitle={`${fmtNum(data.today.facebook_page)} Page + ${fmtNum(data.today.facebook_group)} Group`}
            accent="#2563eb"
            bg="#eff6ff"
            icon={<Users size={20} />}
          />
          <StatsKpiCard
            title="Nguồn Bài Báo"
            value={fmtNum(data.today.article)}
            subtitle={`${fmtPct(data.today.article, data.today.total)} hôm nay`}
            accent="#4f46e5"
            bg="#eef2ff"
            icon={<Newspaper size={20} />}
          />
        </div>
      </div>

      <div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '10px' }}>
          <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <CheckCircle2 size={17} color="#4f46e5" />
            Tổng Sản Lượng Toàn Hệ Thống (Lũy Kế)
          </h3>
          <span style={{ fontSize: '12px', color: '#64748b' }}>Chỉ tính video/bài đã hoàn thành xuất bản</span>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '14px' }}>
          <StatsKpiCard
            title="Tổng Toàn Hệ Thống"
            value={fmtNum(data.all_time.total)}
            subtitle="100% sản lượng đã xuất bản"
            accent="#7c3aed"
            bg="#f5f3ff"
            icon={<BarChart3 size={20} />}
          />
          <StatsKpiCard
            title="Tổng Bài Báo"
            value={fmtNum(data.all_time.article)}
            subtitle={`${fmtPct(data.all_time.article, data.all_time.total)} tổng sản lượng`}
            accent="#4f46e5"
            bg="#eef2ff"
            icon={<Newspaper size={20} />}
          />
          <StatsKpiCard
            title="Tổng TikTok"
            value={fmtNum(data.all_time.tiktok)}
            subtitle={`${fmtPct(data.all_time.tiktok, data.all_time.total)} tổng sản lượng`}
            accent="#059669"
            bg="#ecfdf5"
            icon={<Video size={20} />}
          />
          <StatsKpiCard
            title="Tổng Facebook"
            value={fmtNum(data.all_time.facebook)}
            subtitle={`${fmtNum(data.all_time.facebook_page)} Page + ${fmtNum(data.all_time.facebook_group)} Group (${fmtPct(data.all_time.facebook, data.all_time.total)})`}
            accent="#2563eb"
            bg="#eff6ff"
            icon={<Users size={20} />}
          />
        </div>
      </div>
    </>
  );
}
