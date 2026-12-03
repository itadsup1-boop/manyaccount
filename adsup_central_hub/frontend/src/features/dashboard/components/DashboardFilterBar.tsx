import type { FormEvent } from 'react';
import { Filter } from 'lucide-react';
import type { DashboardFilters, DashboardPayload } from '../types';

interface DashboardFilterBarProps {
  draftFilters: DashboardFilters;
  setDraftFilters: (next: DashboardFilters) => void;
  availableFilters?: DashboardPayload['available_filters'];
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
  onReset: () => void;
}

export function DashboardFilterBar({
  draftFilters,
  setDraftFilters,
  availableFilters,
  onSubmit,
  onReset,
}: DashboardFilterBarProps) {
  return (
    <form className="dashboard-filters" onSubmit={onSubmit}>
      <div className="dashboard-filters__title">
        <Filter size={18} aria-hidden="true" />
        <span>Bộ lọc dữ liệu</span>
      </div>
      <label className="dashboard-field">
        <span>Từ ngày</span>
        <input
          className="tiktok-input"
          type="date"
          value={draftFilters.start_date}
          max={draftFilters.end_date || undefined}
          onChange={(event) => setDraftFilters({ ...draftFilters, start_date: event.target.value })}
        />
      </label>
      <label className="dashboard-field">
        <span>Đến ngày</span>
        <input
          className="tiktok-input"
          type="date"
          value={draftFilters.end_date}
          min={draftFilters.start_date || undefined}
          onChange={(event) => setDraftFilters({ ...draftFilters, end_date: event.target.value })}
        />
      </label>
      <label className="dashboard-field">
        <span>Kênh</span>
        <select
          className="tiktok-select"
          value={draftFilters.channel_id}
          onChange={(event) => setDraftFilters({ ...draftFilters, channel_id: event.target.value })}
        >
          <option value="">Tất cả kênh</option>
          {(availableFilters?.channels || []).map((channel) => (
            <option value={channel} key={channel}>
              @{channel}
            </option>
          ))}
        </select>
      </label>
      <label className="dashboard-field">
        <span>Mốc đo</span>
        <select
          className="tiktok-select"
          value={draftFilters.measurement_window}
          onChange={(event) => setDraftFilters({ ...draftFilters, measurement_window: event.target.value })}
        >
          <option value="">Snapshot mới nhất</option>
          {(availableFilters?.measurement_windows || []).map((window) => (
            <option value={window} key={window}>
              {window}
            </option>
          ))}
        </select>
      </label>
      <label className="dashboard-field dashboard-field--sample">
        <span>Mẫu tối thiểu</span>
        <input
          className="tiktok-input"
          type="number"
          min="1"
          max="1000"
          value={draftFilters.min_samples}
          onChange={(event) =>
            setDraftFilters({
              ...draftFilters,
              min_samples: Math.min(1000, Math.max(1, Number(event.target.value) || 1)),
            })
          }
        />
      </label>
      <div className="dashboard-filters__actions">
        <button className="tiktok-btn tiktok-btn--primary" type="submit">
          Áp dụng
        </button>
        <button className="tiktok-btn tiktok-btn--outline" type="button" onClick={onReset}>
          Đặt lại
        </button>
      </div>
    </form>
  );
}
