import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  BarChart3,
  RefreshCw,
  Newspaper,
  Video,
  Users,
  Activity,
  Clock,
  Pause,
  Play,
  ExternalLink,
  Layers,
  CheckCircle2,
  AlertCircle,
} from 'lucide-react';

interface SourceCounts {
  article: number;
  tiktok: number;
  facebook_page: number;
  facebook_group: number;
  facebook: number;
  total: number;
}

interface ChannelRow {
  id: string;
  name: string;
  today: SourceCounts;
  all_time: SourceCounts;
}

interface FacebookPageRow {
  source_name: string;
  today: number;
  all_time: number;
}

interface ProductionStatsResponse {
  updated_at: string;
  today_date: string;
  today: SourceCounts;
  all_time: SourceCounts;
  channels: ChannelRow[];
  facebook_pages: FacebookPageRow[];
  facebook_group_queue: {
    pending: number;
    approved: number;
  };
  last_activity: {
    article: string;
    tiktok: string;
    facebook: string;
  };
  supabase_warning?: string;
}

const REFRESH_INTERVAL_SEC = 15;

function fmtNum(n: number): string {
  return new Intl.NumberFormat('vi-VN').format(n || 0);
}

function fmtPct(part: number, total: number): string {
  if (!total) return '0%';
  return `${((part / total) * 100).toFixed(1)}%`;
}

function fmtTimeShort(iso: string): string {
  if (!iso) return 'Chưa có dữ liệu';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString('vi-VN', {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      day: '2-digit',
      month: '2-digit',
    });
  } catch {
    return iso;
  }
}

export default function ToolStats() {
  const navigate = useNavigate();
  const [data, setData] = useState<ProductionStatsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string>('');
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);
  const [countdown, setCountdown] = useState<number>(REFRESH_INTERVAL_SEC);
  const [tableMode, setTableMode] = useState<'both' | 'today' | 'all_time'>('both');

  const fetchStats = useCallback(async (force = false) => {
    try {
      if (force) setRefreshing(true);
      const res = await fetch(`/api/stats/production${force ? '?force=true' : ''}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const json: ProductionStatsResponse = await res.json();
      setData(json);
      setError('');
      setCountdown(REFRESH_INTERVAL_SEC);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không tải được số liệu thống kê');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    fetchStats(false);
  }, [fetchStats]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          fetchStats(false);
          return REFRESH_INTERVAL_SEC;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [autoRefresh, fetchStats]);

  const maxChannelTotal = data
    ? Math.max(
        1,
        ...data.channels.map((c) => (tableMode === 'today' ? c.today.total : c.all_time.total)),
      )
    : 1;

  return (
    <div style={{ padding: '20px 24px', maxWidth: '1400px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      {/* Header Bar */}
      <div
        style={{
          background: '#ffffff',
          borderRadius: '14px',
          border: '1px solid #e2e8f0',
          padding: '18px 22px',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '14px',
          boxShadow: '0 1px 3px rgba(15, 23, 42, 0.04)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div
            style={{
              width: 44,
              height: 44,
              borderRadius: '12px',
              background: 'linear-gradient(135deg, #4f46e5, #0891b2)',
              color: '#fff',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <BarChart3 size={22} />
          </div>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              <h2 style={{ margin: 0, fontSize: '20px', fontWeight: 800, color: '#0f172a' }}>
                Thống Kê Sản Lượng Realtime
              </h2>
              <span
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  padding: '3px 10px',
                  borderRadius: '999px',
                  fontSize: '12px',
                  fontWeight: 700,
                  background: autoRefresh ? '#ecfdf5' : '#f1f5f9',
                  color: autoRefresh ? '#059669' : '#64748b',
                  border: `1px solid ${autoRefresh ? '#a7f3d0' : '#cbd5e1'}`,
                }}
              >
                <span
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: '50%',
                    background: autoRefresh ? '#10b981' : '#94a3b8',
                    display: 'inline-block',
                  }}
                />
                {autoRefresh ? `LIVE • Cập nhật sau ${countdown}s` : 'Đang tạm dừng tự cập nhật'}
              </span>
            </div>
            <p style={{ margin: '4px 0 0', fontSize: '13px', color: '#64748b' }}>
              Tổng hợp trực tiếp từ Bài Báo, TikTok Matrix, Facebook Page & Facebook Group • Cập nhật lúc:{' '}
              <strong style={{ color: '#334155' }}>{data ? fmtTimeShort(data.updated_at) : '...'}</strong>
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={() => setAutoRefresh((v) => !v)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              padding: '8px 14px',
              borderRadius: '10px',
              border: '1px solid #cbd5e1',
              background: '#ffffff',
              color: '#334155',
              fontSize: '13px',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            {autoRefresh ? <Pause size={14} /> : <Play size={14} />}
            {autoRefresh ? 'Tạm dừng' : 'Bật tự cập nhật'}
          </button>

          <button
            type="button"
            onClick={() => fetchStats(true)}
            disabled={refreshing}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
              padding: '8px 16px',
              borderRadius: '10px',
              border: 'none',
              background: '#4f46e5',
              color: '#ffffff',
              fontSize: '13px',
              fontWeight: 700,
              cursor: refreshing ? 'wait' : 'pointer',
              opacity: refreshing ? 0.75 : 1,
            }}
          >
            <RefreshCw size={14} className={refreshing ? 'spin' : ''} />
            {refreshing ? 'Đang tải...' : 'Cập nhật ngay'}
          </button>
        </div>
      </div>

      {error && (
        <div
          style={{
            background: '#fef2f2',
            border: '1px solid #fecaca',
            color: '#b91c1c',
            borderRadius: '10px',
            padding: '12px 16px',
            fontSize: '13px',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          <AlertCircle size={16} />
          <span>Lỗi tải số liệu: {error}</span>
        </div>
      )}

      {data?.supabase_warning && (
        <div
          style={{
            background: '#fffbeb',
            border: '1px solid #fde68a',
            color: '#92400e',
            borderRadius: '10px',
            padding: '10px 14px',
            fontSize: '12px',
          }}
        >
          Lưu ý kết nối Facebook Supabase: {data.supabase_warning}
        </div>
      )}

      {loading && !data ? (
        <div style={{ background: '#fff', borderRadius: '14px', border: '1px solid #e2e8f0', padding: '48px', textAlign: 'center', color: '#64748b' }}>
          Đang tổng hợp số liệu sản lượng từ toàn bộ hệ thống...
        </div>
      ) : data ? (
        <>
          {/* Section 1: TODAY KPIs */}
          <div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '10px' }}>
              <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Activity size={17} color="#059669" />
                Sản Lượng Hôm Nay ({data.today_date})
              </h3>
              <span style={{ fontSize: '12px', color: '#64748b' }}>Giờ Việt Nam (UTC+7)</span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '14px' }}>
              <KpiCard
                title="Tổng Hôm Nay"
                value={fmtNum(data.today.total)}
                subtitle="Tất cả 6 kênh & 3 nguồn"
                accent="#0f172a"
                bg="#f8fafc"
                icon={<Layers size={20} />}
                highlight
              />
              <KpiCard
                title="Nguồn TikTok"
                value={fmtNum(data.today.tiktok)}
                subtitle={`${fmtPct(data.today.tiktok, data.today.total)} hôm nay`}
                accent="#059669"
                bg="#ecfdf5"
                icon={<Video size={20} />}
              />
              <KpiCard
                title="Nguồn Facebook"
                value={fmtNum(data.today.facebook)}
                subtitle={`${fmtNum(data.today.facebook_page)} Page + ${fmtNum(data.today.facebook_group)} Group`}
                accent="#2563eb"
                bg="#eff6ff"
                icon={<Users size={20} />}
              />
              <KpiCard
                title="Nguồn Bài Báo"
                value={fmtNum(data.today.article)}
                subtitle={`${fmtPct(data.today.article, data.today.total)} hôm nay`}
                accent="#4f46e5"
                bg="#eef2ff"
                icon={<Newspaper size={20} />}
              />
            </div>
          </div>

          {/* Section 2: ALL-TIME KPIs */}
          <div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '10px' }}>
              <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: '8px' }}>
                <CheckCircle2 size={17} color="#4f46e5" />
                Tổng Sản Lượng Toàn Hệ Thống (Lũy Kế)
              </h3>
              <span style={{ fontSize: '12px', color: '#64748b' }}>Chỉ tính video/bài đã hoàn thành xuất bản</span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '14px' }}>
              <KpiCard
                title="Tổng Toàn Hệ Thống"
                value={fmtNum(data.all_time.total)}
                subtitle="100% sản lượng đã xuất bản"
                accent="#7c3aed"
                bg="#f5f3ff"
                icon={<BarChart3 size={20} />}
              />
              <KpiCard
                title="Tổng Bài Báo"
                value={fmtNum(data.all_time.article)}
                subtitle={`${fmtPct(data.all_time.article, data.all_time.total)} tổng sản lượng`}
                accent="#4f46e5"
                bg="#eef2ff"
                icon={<Newspaper size={20} />}
              />
              <KpiCard
                title="Tổng TikTok"
                value={fmtNum(data.all_time.tiktok)}
                subtitle={`${fmtPct(data.all_time.tiktok, data.all_time.total)} tổng sản lượng`}
                accent="#059669"
                bg="#ecfdf5"
                icon={<Video size={20} />}
              />
              <KpiCard
                title="Tổng Facebook"
                value={fmtNum(data.all_time.facebook)}
                subtitle={`${fmtNum(data.all_time.facebook_page)} Page + ${fmtNum(data.all_time.facebook_group)} Group (${fmtPct(data.all_time.facebook, data.all_time.total)})`}
                accent="#2563eb"
                bg="#eff6ff"
                icon={<Users size={20} />}
              />
            </div>
          </div>

          {/* Section 3: Channel Breakdown Table */}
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

              <div
                style={{
                  display: 'inline-flex',
                  background: '#f1f5f9',
                  padding: '3px',
                  borderRadius: '10px',
                  gap: '2px',
                }}
              >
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
                              <span
                                style={{
                                  fontSize: '12px',
                                  fontWeight: 700,
                                  color: ch.today.total > 0 ? '#059669' : '#94a3b8',
                                }}
                              >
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

          {/* Section 4: Bottom Details Grid */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '16px' }}>
            {/* Facebook Pages breakdown */}
            <div style={{ background: '#ffffff', borderRadius: '14px', border: '1px solid #e2e8f0', padding: '18px 20px' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
                <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Users size={16} color="#2563eb" />
                  Chi Tiết Nguồn Facebook Page
                </h3>
                <button
                  type="button"
                  onClick={() => navigate('/facebook?tab=sources')}
                  style={{
                    border: 'none',
                    background: 'transparent',
                    color: '#2563eb',
                    fontSize: '12px',
                    fontWeight: 600,
                    cursor: 'pointer',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '4px',
                  }}
                >
                  Quản lý Page <ExternalLink size={12} />
                </button>
              </div>
              {data.facebook_pages.length === 0 ? (
                <p style={{ margin: 0, fontSize: '13px', color: '#64748b' }}>Chưa có dữ liệu Facebook Page.</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  {data.facebook_pages.map((p) => (
                    <div
                      key={p.source_name}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        padding: '10px 12px',
                        borderRadius: '10px',
                        background: '#f8fafc',
                        border: '1px solid #f1f5f9',
                      }}
                    >
                      <span style={{ fontWeight: 700, fontSize: '13px', color: '#0f172a' }}>{p.source_name}</span>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        <span
                          style={{
                            fontSize: '12px',
                            fontWeight: 700,
                            padding: '2px 8px',
                            borderRadius: '999px',
                            background: p.today > 0 ? '#ecfdf5' : '#f1f5f9',
                            color: p.today > 0 ? '#059669' : '#64748b',
                          }}
                        >
                          +{fmtNum(p.today)} hôm nay
                        </span>
                        <span style={{ fontWeight: 800, fontSize: '14px', color: '#1e293b', minWidth: '48px', textAlign: 'right' }}>
                          {fmtNum(p.all_time)}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Last Activity & FB Group Queue */}
            <div style={{ background: '#ffffff', borderRadius: '14px', border: '1px solid #e2e8f0', padding: '18px 20px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Clock size={16} color="#0891b2" />
                Hoạt Động Gần Nhất & Hàng Chờ Duyệt
              </h3>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                {[
                  { label: 'Luồng TikTok Matrix', ts: data.last_activity.tiktok, color: '#059669', path: '/tiktok' },
                  { label: 'Luồng Facebook Page & Group', ts: data.last_activity.facebook, color: '#2563eb', path: '/facebook' },
                  { label: 'Luồng Bài Báo', ts: data.last_activity.article, color: '#4f46e5', path: '/article' },
                ].map((item) => (
                  <div
                    key={item.label}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '10px 12px',
                      borderRadius: '10px',
                      background: '#f8fafc',
                      border: '1px solid #f1f5f9',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{ width: 8, height: 8, borderRadius: '50%', background: item.color }} />
                      <span style={{ fontSize: '13px', fontWeight: 600, color: '#0f172a' }}>{item.label}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => navigate(item.path)}
                      style={{
                        border: 'none',
                        background: 'transparent',
                        fontSize: '12px',
                        fontWeight: 600,
                        color: '#475569',
                        cursor: 'pointer',
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '4px',
                      }}
                    >
                      {fmtTimeShort(item.ts)} <ExternalLink size={11} />
                    </button>
                  </div>
                ))}
              </div>

              <div
                style={{
                  padding: '12px 14px',
                  borderRadius: '10px',
                  background: '#eff6ff',
                  border: '1px solid #bfdbfe',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '10px',
                }}
              >
                <div style={{ fontSize: '13px', color: '#1e3a8a' }}>
                  <strong>Hàng chờ Facebook Group:</strong>{' '}
                  <span>{data.facebook_group_queue.pending} chờ duyệt</span> •{' '}
                  <span>{data.facebook_group_queue.approved} đã duyệt chờ render</span>
                </div>
                <button
                  type="button"
                  onClick={() => navigate('/facebook?tab=group-review')}
                  style={{
                    padding: '6px 12px',
                    borderRadius: '8px',
                    border: 'none',
                    background: '#2563eb',
                    color: '#ffffff',
                    fontSize: '12px',
                    fontWeight: 700,
                    cursor: 'pointer',
                    whiteSpace: 'nowrap',
                  }}
                >
                  Mở duyệt Group
                </button>
              </div>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

function KpiCard({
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
  icon: React.ReactNode;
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
        <span style={{ fontSize: '13px', fontWeight: 700, color: highlight ? '#cbd5e1' : '#475569' }}>{title}</span>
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
      <div style={{ fontSize: '28px', fontWeight: 900, lineHeight: 1.1, letterSpacing: '-0.02em' }}>{value}</div>
      <div style={{ fontSize: '12px', color: highlight ? '#94a3b8' : '#64748b' }}>{subtitle}</div>
    </div>
  );
}

function CellMetric({
  today,
  total,
  mode,
  color,
  bold = false,
}: {
  today: number;
  total: number;
  mode: 'both' | 'today' | 'all_time';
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
