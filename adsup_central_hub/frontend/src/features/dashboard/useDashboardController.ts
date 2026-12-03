import { useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import { dashboardApi } from '../../api/dashboardApi';
import {
  INITIAL_FILTERS,
  LOWER_IS_BETTER_METRICS,
  type BreakdownKey,
  type DashboardFilters,
  type DashboardPayload,
  type MetricKey,
} from './types';

export function useDashboardController() {
  const [draftFilters, setDraftFilters] = useState<DashboardFilters>(INITIAL_FILTERS);
  const [appliedFilters, setAppliedFilters] = useState<DashboardFilters>(INITIAL_FILTERS);
  const [data, setData] = useState<DashboardPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);
  const [breakdownKey, setBreakdownKey] = useState<BreakdownKey>('story_type');
  const [metricKey, setMetricKey] = useState<MetricKey>('median_watch_percentage');

  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams();
    Object.entries(appliedFilters).forEach(([key, value]) => {
      if (value !== '') params.set(key, String(value));
    });

    setLoading(true);
    setError('');
    dashboardApi
      .getPerformance<DashboardPayload>(params, controller.signal)
      .then(setData)
      .catch((requestError: Error) => {
        if (requestError.name !== 'AbortError') {
          setError(`Không tải được dữ liệu: ${requestError.message}`);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [appliedFilters, refreshKey]);

  const comparisonRows = useMemo(() => {
    const rows = data?.breakdowns[breakdownKey] || [];
    const direction = LOWER_IS_BETTER_METRICS.has(metricKey) ? 1 : -1;
    return [...rows]
      .sort((left, right) => direction * (left[metricKey] - right[metricKey]))
      .slice(0, 10);
  }, [breakdownKey, data, metricKey]);

  const comparisonMax = Math.max(
    1,
    ...comparisonRows.map((row) => Number(row[metricKey]) || 0),
  );

  const submitFilters = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setAppliedFilters({ ...draftFilters });
  };

  const resetFilters = () => {
    setDraftFilters({ ...INITIAL_FILTERS });
    setAppliedFilters({ ...INITIAL_FILTERS });
  };

  const triggerRefresh = () => setRefreshKey((value) => value + 1);

  return {
    draftFilters,
    setDraftFilters,
    data,
    loading,
    error,
    breakdownKey,
    setBreakdownKey,
    metricKey,
    setMetricKey,
    comparisonRows,
    comparisonMax,
    submitFilters,
    resetFilters,
    triggerRefresh,
  };
}
