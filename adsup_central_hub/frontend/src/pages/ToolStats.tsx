import { useNavigate } from 'react-router-dom';
import { AlertCircle, BarChart3, Pause, Play, RefreshCw } from 'lucide-react';
import { StatsBottomDetails } from '../features/stats/components/StatsBottomDetails';
import { StatsChannelTable } from '../features/stats/components/StatsChannelTable';
import { StatsHermesPromptComparison } from '../features/stats/components/StatsHermesPromptComparison';
import { StatsKpiSections } from '../features/stats/components/StatsKpiSections';
import { fmtTimeShort } from '../features/stats/types';
import { useHermesImpactController } from '../features/stats/useHermesImpactController';
import { useStatsController } from '../features/stats/useStatsController';

export default function ToolStats() {
  const navigate = useNavigate();
  const ctrl = useStatsController();
  const hermes = useHermesImpactController();

  return (
    <div style={{ padding: '14px 20px', maxWidth: '1400px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '12px' }}>
      {/* Slim Header */}
      <div
        style={{
          background: '#ffffff',
          borderRadius: '11px',
          border: '1px solid #e2e8f0',
          padding: '10px 16px',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '10px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
          <div
            style={{
              width: 32,
              height: 32,
              borderRadius: '9px',
              background: 'linear-gradient(135deg, #4f46e5, #0891b2)',
              color: '#fff',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <BarChart3 size={17} />
          </div>
          <h2 style={{ margin: 0, fontSize: '16px', fontWeight: 800, color: '#0f172a' }}>
            Thống Kê Sản Lượng &amp; Hiệu Quả Hermes
          </h2>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '5px',
              padding: '2px 9px',
              borderRadius: '999px',
              fontSize: '11px',
              fontWeight: 700,
              background: ctrl.autoRefresh ? '#ecfdf5' : '#f1f5f9',
              color: ctrl.autoRefresh ? '#059669' : '#64748b',
              border: `1px solid ${ctrl.autoRefresh ? '#a7f3d0' : '#cbd5e1'}`,
            }}
          >
            <span
              style={{
                width: 6,
                height: 6,
                borderRadius: '50%',
                background: ctrl.autoRefresh ? '#10b981' : '#94a3b8',
              }}
            />
            {ctrl.autoRefresh ? `LIVE • ${ctrl.countdown}s` : 'Tạm dừng'}
          </span>
          <span style={{ fontSize: '11.5px', color: '#64748b' }}>
            Cập nhật: <strong style={{ color: '#334155' }}>{ctrl.data ? fmtTimeShort(ctrl.data.updated_at) : '...'}</strong>
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <button
            type="button"
            onClick={() => ctrl.setAutoRefresh((v) => !v)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '5px',
              padding: '6px 11px',
              borderRadius: '8px',
              border: '1px solid #cbd5e1',
              background: '#ffffff',
              color: '#334155',
              fontSize: '12px',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            {ctrl.autoRefresh ? <Pause size={13} /> : <Play size={13} />}
            {ctrl.autoRefresh ? 'Tạm dừng' : 'Tự cập nhật'}
          </button>

          <button
            type="button"
            onClick={() => {
              ctrl.fetchStats(true);
              hermes.refresh();
            }}
            disabled={ctrl.refreshing}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '5px',
              padding: '6px 12px',
              borderRadius: '8px',
              border: 'none',
              background: '#4f46e5',
              color: '#ffffff',
              fontSize: '12px',
              fontWeight: 700,
              cursor: ctrl.refreshing ? 'wait' : 'pointer',
              opacity: ctrl.refreshing ? 0.75 : 1,
            }}
          >
            <RefreshCw size={13} className={ctrl.refreshing ? 'spin' : ''} />
            {ctrl.refreshing ? 'Đang tải...' : 'Cập nhật'}
          </button>
        </div>
      </div>

      {ctrl.error && (
        <div
          style={{
            background: '#fef2f2',
            border: '1px solid #fecaca',
            color: '#b91c1c',
            borderRadius: '9px',
            padding: '8px 12px',
            fontSize: '12px',
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
          }}
        >
          <AlertCircle size={14} />
          <span>Lỗi tải số liệu: {ctrl.error}</span>
        </div>
      )}

      {ctrl.data?.supabase_warning && (
        <div
          style={{
            background: '#fffbeb',
            border: '1px solid #fde68a',
            color: '#92400e',
            borderRadius: '9px',
            padding: '7px 12px',
            fontSize: '11.5px',
          }}
        >
          Lưu ý kết nối Facebook Supabase: {ctrl.data.supabase_warning}
        </div>
      )}

      {ctrl.loading && !ctrl.data ? (
        <div style={{ background: '#fff', borderRadius: '11px', border: '1px solid #e2e8f0', padding: '32px', textAlign: 'center', color: '#64748b', fontSize: '13px' }}>
          Đang tổng hợp số liệu sản lượng từ toàn bộ hệ thống...
        </div>
      ) : ctrl.data ? (
        <>
          {/* Compact 1-row Production KPI strip */}
          <StatsKpiSections data={ctrl.data} />

          {/* Main Focus: Hermes Prompt Before/After & 14-day Growth Chart */}
          <StatsHermesPromptComparison
            data={hermes.data}
            loading={hermes.loading}
            refreshing={hermes.refreshing}
            syncingApi={hermes.syncingApi}
            syncNotice={hermes.syncNotice}
            error={hermes.error}
            selectedChannel={hermes.selectedDailyChannel}
            setSelectedChannel={hermes.setSelectedDailyChannel}
            windowRange={hermes.windowRange}
            setWindowRange={hermes.setWindowRange}
            onSelectChannelMilestone={hermes.setChannelOverride}
            onSyncAnalytics={hermes.syncAnalytics}
            onNavigate={navigate}
          />

          {/* Compact Bottom Strip: Channel × Source table alongside FB Page & Activity */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '12px', alignItems: 'start' }}>
            <StatsChannelTable
              data={ctrl.data}
              tableMode={ctrl.tableMode}
              setTableMode={ctrl.setTableMode}
            />
            <StatsBottomDetails data={ctrl.data} onNavigate={navigate} />
          </div>
        </>
      ) : null}
    </div>
  );
}
