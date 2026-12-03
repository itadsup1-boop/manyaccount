import { useNavigate } from 'react-router-dom';
import { AlertCircle, BarChart3, Pause, Play, RefreshCw } from 'lucide-react';
import { StatsBottomDetails } from '../features/stats/components/StatsBottomDetails';
import { StatsChannelTable } from '../features/stats/components/StatsChannelTable';
import { StatsKpiSections } from '../features/stats/components/StatsKpiSections';
import { fmtTimeShort } from '../features/stats/types';
import { useStatsController } from '../features/stats/useStatsController';

export default function ToolStats() {
  const navigate = useNavigate();
  const ctrl = useStatsController();

  return (
    <div style={{ padding: '20px 24px', maxWidth: '1400px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '20px' }}>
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
                  background: ctrl.autoRefresh ? '#ecfdf5' : '#f1f5f9',
                  color: ctrl.autoRefresh ? '#059669' : '#64748b',
                  border: `1px solid ${ctrl.autoRefresh ? '#a7f3d0' : '#cbd5e1'}`,
                }}
              >
                <span
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: '50%',
                    background: ctrl.autoRefresh ? '#10b981' : '#94a3b8',
                    display: 'inline-block',
                  }}
                />
                {ctrl.autoRefresh ? `LIVE • Cập nhật sau ${ctrl.countdown}s` : 'Đang tạm dừng tự cập nhật'}
              </span>
            </div>
            <p style={{ margin: '4px 0 0', fontSize: '13px', color: '#64748b' }}>
              Tổng hợp trực tiếp từ Bài Báo, TikTok Matrix, Facebook Page & Facebook Group • Cập nhật lúc:{' '}
              <strong style={{ color: '#334155' }}>{ctrl.data ? fmtTimeShort(ctrl.data.updated_at) : '...'}</strong>
            </p>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={() => ctrl.setAutoRefresh((v) => !v)}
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
            {ctrl.autoRefresh ? <Pause size={14} /> : <Play size={14} />}
            {ctrl.autoRefresh ? 'Tạm dừng' : 'Bật tự cập nhật'}
          </button>

          <button
            type="button"
            onClick={() => ctrl.fetchStats(true)}
            disabled={ctrl.refreshing}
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
              cursor: ctrl.refreshing ? 'wait' : 'pointer',
              opacity: ctrl.refreshing ? 0.75 : 1,
            }}
          >
            <RefreshCw size={14} className={ctrl.refreshing ? 'spin' : ''} />
            {ctrl.refreshing ? 'Đang tải...' : 'Cập nhật ngay'}
          </button>
        </div>
      </div>

      {ctrl.error && (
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
          <span>Lỗi tải số liệu: {ctrl.error}</span>
        </div>
      )}

      {ctrl.data?.supabase_warning && (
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
          Lưu ý kết nối Facebook Supabase: {ctrl.data.supabase_warning}
        </div>
      )}

      {ctrl.loading && !ctrl.data ? (
        <div style={{ background: '#fff', borderRadius: '14px', border: '1px solid #e2e8f0', padding: '48px', textAlign: 'center', color: '#64748b' }}>
          Đang tổng hợp số liệu sản lượng từ toàn bộ hệ thống...
        </div>
      ) : ctrl.data ? (
        <>
          <StatsKpiSections data={ctrl.data} />
          <StatsChannelTable
            data={ctrl.data}
            tableMode={ctrl.tableMode}
            setTableMode={ctrl.setTableMode}
          />
          <StatsBottomDetails data={ctrl.data} onNavigate={navigate} />
        </>
      ) : null}
    </div>
  );
}
