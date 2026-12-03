import { useCallback, useEffect, useState } from 'react';
import { dashboardApi } from '../../api/dashboardApi';
import {
  REFRESH_INTERVAL_SEC,
  type ProductionStatsResponse,
  type StatsTableMode,
} from './types';

export function useStatsController() {
  const [data, setData] = useState<ProductionStatsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string>('');
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);
  const [countdown, setCountdown] = useState<number>(REFRESH_INTERVAL_SEC);
  const [tableMode, setTableMode] = useState<StatsTableMode>('both');

  const fetchStats = useCallback(async (force = false) => {
    try {
      if (force) setRefreshing(true);
      const json = await dashboardApi.getProductionStats<ProductionStatsResponse>(force);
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

  return {
    data,
    loading,
    refreshing,
    error,
    autoRefresh,
    setAutoRefresh,
    countdown,
    tableMode,
    setTableMode,
    fetchStats,
  };
}
