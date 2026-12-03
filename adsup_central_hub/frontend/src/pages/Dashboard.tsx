import { AlertTriangle, CheckCircle2, RefreshCw } from 'lucide-react';
import { DashboardAnalysisPanels } from '../features/dashboard/components/DashboardAnalysisPanels';
import { DashboardFilterBar } from '../features/dashboard/components/DashboardFilterBar';
import { DashboardKpiSection } from '../features/dashboard/components/DashboardKpiSection';
import { useDashboardController } from '../features/dashboard/useDashboardController';
import '../features/dashboard/dashboard.css';
import '../features/tiktok/tiktok.css';

export default function Dashboard() {
  const ctrl = useDashboardController();

  const statusText =
    ctrl.data?.status === 'ready'
      ? 'Đủ mẫu để tham khảo'
      : ctrl.data?.status === 'insufficient_sample'
        ? 'Chưa đủ mẫu'
        : 'Chưa có dữ liệu';

  const healthText =
    ctrl.data?.system_health === 'healthy'
      ? 'Pipeline ổn định'
      : ctrl.data?.system_health === 'attention'
        ? 'Có lỗi cần xử lý'
        : 'Chưa có telemetry';

  return (
    <div className="dashboard-page">
      <header className="dashboard-header">
        <div>
          <span className="dashboard-eyebrow">TikTok Performance Intelligence</span>
          <h2 className="page-title dashboard-title">Hiệu suất video</h2>
          <p className="dashboard-subtitle">
            Theo dõi giữ chân, tương tác và lỗi pipeline từ dữ liệu đo thật.
          </p>
        </div>
        <div className="dashboard-header__actions">
          <span className={`dashboard-health dashboard-health--${ctrl.data?.system_health || 'empty'}`}>
            {ctrl.data?.system_health === 'attention' ? (
              <AlertTriangle size={16} aria-hidden="true" />
            ) : (
              <CheckCircle2 size={16} aria-hidden="true" />
            )}
            {healthText}
          </span>
          <button
            className="tiktok-btn tiktok-btn--outline"
            type="button"
            onClick={ctrl.triggerRefresh}
            disabled={ctrl.loading}
            aria-label="Làm mới dữ liệu dashboard"
          >
            <RefreshCw size={17} className={ctrl.loading ? 'dashboard-spin' : ''} aria-hidden="true" />
            Làm mới
          </button>
        </div>
      </header>

      <DashboardFilterBar
        draftFilters={ctrl.draftFilters}
        setDraftFilters={ctrl.setDraftFilters}
        availableFilters={ctrl.data?.available_filters}
        onSubmit={ctrl.submitFilters}
        onReset={ctrl.resetFilters}
      />

      {ctrl.error && (
        <div className="dashboard-state dashboard-state--error" role="alert">
          <AlertTriangle size={20} aria-hidden="true" />
          <span>{ctrl.error}</span>
          <button className="tiktok-btn tiktok-btn--outline" type="button" onClick={ctrl.triggerRefresh}>
            Thử lại
          </button>
        </div>
      )}

      {ctrl.loading && !ctrl.data && (
        <div className="dashboard-loading" role="status" aria-live="polite">
          <RefreshCw size={22} className="dashboard-spin" aria-hidden="true" />
          Đang tổng hợp telemetry…
        </div>
      )}

      {ctrl.data && (
        <>
          <DashboardKpiSection data={ctrl.data} statusText={statusText} />
          <DashboardAnalysisPanels
            data={ctrl.data}
            breakdownKey={ctrl.breakdownKey}
            setBreakdownKey={ctrl.setBreakdownKey}
            metricKey={ctrl.metricKey}
            setMetricKey={ctrl.setMetricKey}
            comparisonRows={ctrl.comparisonRows}
            comparisonMax={ctrl.comparisonMax}
          />
        </>
      )}
    </div>
  );
}
