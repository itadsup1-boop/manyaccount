import { useCallback, useEffect, useRef, useState } from 'react';
import { dashboardApi } from '../../api/dashboardApi';
import type {
  HermesImpactMode,
  HermesImpactTab,
  HermesImpactWindow,
  HermesPromptImpactResponse,
} from './types';

export function useHermesImpactController() {
  const [data, setData] = useState<HermesPromptImpactResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [syncingApi, setSyncingApi] = useState<boolean>(false);
  const [syncNotice, setSyncNotice] = useState<string>('');
  const [error, setError] = useState<string>('');
  const [activeTab, setActiveTab] = useState<HermesImpactTab>('daily');
  const [selectedDailyChannel, setSelectedDailyChannel] = useState<string>('');
  const [mode, setModeState] = useState<HermesImpactMode>('last_content_change');
  const [windowRange, setWindowRange] = useState<HermesImpactWindow>('3d');
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const reqIdRef = useRef(0);

  const fetchImpact = useCallback(
    async (
      nextMode: HermesImpactMode,
      nextWindow: HermesImpactWindow,
      nextOverrides: Record<string, string>,
    ) => {
      const reqId = ++reqIdRef.current;
      try {
        setRefreshing(true);
        const json = await dashboardApi.getHermesPromptImpact<HermesPromptImpactResponse>({
          mode: nextMode,
          window: nextWindow,
          overrides: nextOverrides,
        });
        if (reqId !== reqIdRef.current) return;
        setData(json);
        setError('');
      } catch (err) {
        if (reqId !== reqIdRef.current) return;
        setError(
          err instanceof Error
            ? err.message
            : 'Không tải được dữ liệu so sánh trước/sau đổi Prompt Hermes',
        );
      } finally {
        if (reqId === reqIdRef.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [],
  );

  useEffect(() => {
    void fetchImpact(mode, windowRange, overrides);
  }, [fetchImpact, mode, windowRange, overrides]);

  const setMode = useCallback((next: HermesImpactMode) => {
    setOverrides({});
    setModeState(next);
  }, []);

  const setChannelOverride = useCallback((channelId: string, changeId: string) => {
    setOverrides((prev) => ({
      ...prev,
      [channelId]: changeId,
    }));
  }, []);

  const resetOverrides = useCallback(() => {
    setOverrides({});
  }, []);

  const refresh = useCallback(() => {
    void fetchImpact(mode, windowRange, overrides);
  }, [fetchImpact, mode, windowRange, overrides]);

  const syncAnalytics = useCallback(async () => {
    try {
      setSyncingApi(true);
      setSyncNotice('');
      await dashboardApi.syncAnalyticsMetrics('month');
      setSyncNotice('Đã đồng bộ lại dữ liệu View / Like / Cmt / Follow 14 ngày từ Analytics API (:4000).');
      await fetchImpact(mode, windowRange, overrides);
    } catch (err) {
      setError(
        err instanceof Error
          ? `Không đồng bộ được API Analytics (:4000): ${err.message}`
          : 'Không đồng bộ được API Analytics (:4000)',
      );
    } finally {
      setSyncingApi(false);
    }
  }, [fetchImpact, mode, windowRange, overrides]);

  return {
    data,
    loading,
    refreshing,
    syncingApi,
    syncNotice,
    error,
    activeTab,
    setActiveTab,
    selectedDailyChannel,
    setSelectedDailyChannel,
    mode,
    setMode,
    windowRange,
    setWindowRange,
    overrides,
    hasOverrides: Object.keys(overrides).length > 0,
    setChannelOverride,
    resetOverrides,
    refresh,
    syncAnalytics,
  };
}
