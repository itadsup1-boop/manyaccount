import type { ReactNode } from 'react';
import {
  BarChart3,
  Clock3,
  Eye,
  Save,
  Share2,
  TrendingUp,
  UserPlus,
  Video,
} from 'lucide-react';
import {
  decimalFormatter,
  formatInteger,
  formatTimestamp,
  type DashboardPayload,
} from '../types';

function KpiCard({
  icon,
  label,
  value,
  note,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  note: string;
  tone: string;
}) {
  return (
    <article className={`dashboard-kpi dashboard-kpi--${tone}`}>
      <div className="dashboard-kpi__header">
        <span className="dashboard-kpi__icon" aria-hidden="true">{icon}</span>
        <span className="dashboard-kpi__label">{label}</span>
      </div>
      <strong className="dashboard-kpi__value">{value}</strong>
      <span className="dashboard-kpi__note">{note}</span>
    </article>
  );
}

interface DashboardKpiSectionProps {
  data: DashboardPayload;
  statusText: string;
}

export function DashboardKpiSection({ data, statusText }: DashboardKpiSectionProps) {
  return (
    <>
      <section className="dashboard-summary" aria-label="Chỉ số hiệu suất chính">
        <div className="dashboard-summary__meta">
          <span className={`dashboard-status dashboard-status--${data.status}`}>{statusText}</span>
          <span>{formatInteger(data.overview.sample_size)} video mới nhất</span>
          <span>Cập nhật {formatTimestamp(data.generated_at)}</span>
        </div>
        <div className="dashboard-kpis">
          <KpiCard
            icon={<Video size={19} />}
            label="Video đã đo"
            value={formatInteger(data.overview.sample_size)}
            note={`${formatInteger(data.data_quality.snapshot_count)} snapshot`}
            tone="indigo"
          />
          <KpiCard
            icon={<Eye size={19} />}
            label="View trung vị"
            value={formatInteger(data.overview.median_views)}
            note={`${formatInteger(data.overview.total_views)} tổng view`}
            tone="blue"
          />
          <KpiCard
            icon={<Clock3 size={19} />}
            label="Thời gian xem"
            value={`${decimalFormatter.format(data.overview.median_watch_percentage)}%`}
            note={`${decimalFormatter.format(data.overview.median_average_watch_time)} giây trung vị · ${decimalFormatter.format(data.overview.weighted_watch_percentage)}% theo view`}
            tone="cyan"
          />
          <KpiCard
            icon={<TrendingUp size={19} />}
            label="Xem hết video"
            value={`${decimalFormatter.format(data.overview.median_watched_full_rate)}%`}
            note={`Giữ chân 2s ${decimalFormatter.format(data.overview.median_retention_2s)}% · 6s ${decimalFormatter.format(data.overview.median_retention_6s)}% · rơi ${decimalFormatter.format(data.overview.median_retention_drop_2s_to_6s)} điểm`}
            tone="green"
          />
          <KpiCard
            icon={<Share2 size={19} />}
            label="Chia sẻ / 1.000"
            value={decimalFormatter.format(data.overview.shares_per_1000)}
            note="Theo tổng lượt xem"
            tone="orange"
          />
          <KpiCard
            icon={<Save size={19} />}
            label="Lưu / 1.000"
            value={decimalFormatter.format(data.overview.saves_per_1000)}
            note="Theo tổng lượt xem"
            tone="pink"
          />
          <KpiCard
            icon={<UserPlus size={19} />}
            label="Follow / 1.000"
            value={decimalFormatter.format(data.overview.follows_per_1000)}
            note="Theo tổng lượt xem"
            tone="purple"
          />
        </div>
      </section>

      {data.status === 'empty' && (
        <section className="dashboard-empty">
          <BarChart3 size={28} aria-hidden="true" />
          <div>
            <h3>Chưa có video phù hợp bộ lọc</h3>
            <p>Nhập dữ liệu đo TikTok ở các mốc 2h, 24h, 72h hoặc 168h để dashboard bắt đầu so sánh.</p>
          </div>
        </section>
      )}
    </>
  );
}
