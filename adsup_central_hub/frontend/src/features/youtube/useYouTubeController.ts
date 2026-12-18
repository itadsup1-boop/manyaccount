import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  youtubeApi,
  type YouTubeDistributionMode,
  type YouTubeHistoryItem,
  type YouTubePreviewResponse,
  type YouTubeSourceRecord,
  type YouTubeWorkerStatus,
} from '../../api/youtubeApi';
import type {
  LimitSplitMode,
  QuickRunChannelScope,
  YouTubeCookieStatus,
  YouTubeNotice,
  YouTubeTab,
} from './types';

export function useYouTubeController() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = (searchParams.get('tab') as YouTubeTab) || 'sources';
  const [activeTab, setActiveTab] = useState<YouTubeTab>(
    initialTab === 'pipeline' || initialTab === 'history' ? initialTab : 'sources',
  );

  const [sources, setSources] = useState<YouTubeSourceRecord[]>([]);
  const [allChannels, setAllChannels] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<YouTubeNotice | null>(null);

  // Multi-source simultaneous selection state
  const [selectedSourceIds, setSelectedSourceIds] = useState<string[]>([]);
  const hasInitializedSelectionRef = useRef(false);
  const selectAllRef = useRef<HTMLInputElement | null>(null);

  // Add source form state
  const [channelUrl, setChannelUrl] = useState('');
  const [sourceName, setSourceName] = useState('');
  const [targetScope, setTargetScope] = useState<'all' | 'custom'>('all');
  const [selectedChannels, setSelectedChannels] = useState<string[]>([]);
  const [distributionMode, setDistributionMode] = useState<YouTubeDistributionMode>('round_robin');
  const [lookbackDays, setLookbackDays] = useState<number>(0);
  const [maxVideosPerRun, setMaxVideosPerRun] = useState<number>(10);
  const [editMode, setEditMode] = useState<string>('hook_then_original');
  const [submitting, setSubmitting] = useState(false);

  // Per-source quick count overrides, channel editor & preview state
  const [draftLimits, setDraftLimits] = useState<Record<string, number>>({});
  const [editingChannelsId, setEditingChannelsId] = useState<string | null>(null);
  const [previewingId, setPreviewingId] = useState<string | null>(null);
  const [previewsBySource, setPreviewsBySource] = useState<Record<string, YouTubePreviewResponse>>({});

  // Worker & History state + Pipeline quick-run controls
  const [isRunning, setIsRunning] = useState(false);
  const [runningCount, setRunningCount] = useState(0);
  const [workers, setWorkers] = useState<YouTubeWorkerStatus[]>([]);
  const [activeLogSourceId, setActiveLogSourceId] = useState<string>('ALL');
  const [logs, setLogs] = useState<string[]>([]);
  const [intervalMin, setIntervalMin] = useState<number>(60);
  const [quickRunLimit, setQuickRunLimit] = useState<number>(20);
  const [limitMode, setLimitMode] = useState<LimitSplitMode>('total');
  const [quickRunScope, setQuickRunScope] = useState<QuickRunChannelScope>('source');
  const [quickRunChannels, setQuickRunChannels] = useState<string[]>([]);
  const [history, setHistory] = useState<YouTubeHistoryItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  // YouTube Cookies (anti-bot for yt-dlp)
  const [cookieStatus, setCookieStatus] = useState<YouTubeCookieStatus | null>(null);
  const [showCookiePanel, setShowCookiePanel] = useState(false);
  const [rawCookieText, setRawCookieText] = useState('');
  const [savingCookies, setSavingCookies] = useState(false);

  useEffect(() => {
    const paramTab = searchParams.get('tab') as YouTubeTab | null;
    if (paramTab && (paramTab === 'sources' || paramTab === 'pipeline' || paramTab === 'history')) {
      setActiveTab(paramTab);
    }
  }, [searchParams]);

  const switchTab = useCallback(
    (next: YouTubeTab) => {
      setActiveTab(next);
      setSearchParams({ tab: next });
    },
    [setSearchParams],
  );

  const fetchSources = useCallback(async (options?: { silent?: boolean }) => {
    const silent = Boolean(options?.silent);
    if (!silent) {
      setLoading(true);
    }
    try {
      const data = await youtubeApi.getSources();
      const list = Array.isArray(data?.sources) ? data.sources : [];
      const nextChannels = Array.isArray(data?.all_channels) ? data.all_channels : [];
      setSources((prev) => (JSON.stringify(prev) === JSON.stringify(list) ? prev : list));
      setAllChannels((prev) =>
        JSON.stringify(prev) === JSON.stringify(nextChannels) ? prev : nextChannels,
      );
      setSelectedSourceIds((prev) => {
        const validIds = new Set(list.map((s) => s.id));
        if (!hasInitializedSelectionRef.current && list.length > 0) {
          hasInitializedSelectionRef.current = true;
          const activeIds = list.filter((s) => s.is_active).map((s) => s.id);
          return activeIds.length > 0 ? activeIds : list.map((s) => s.id);
        }
        const filtered = prev.filter((id) => validIds.has(id));
        return filtered.length === prev.length ? prev : filtered;
      });
    } catch (err: any) {
      if (!silent) {
        setNotice({ type: 'err', text: err?.message || 'Không tải được danh sách nguồn YouTube.' });
      }
    } finally {
      if (!silent) {
        setLoading(false);
      }
    }
  }, []);

  const allSourcesSelected = sources.length > 0 && selectedSourceIds.length === sources.length;
  const someSourcesSelected = selectedSourceIds.length > 0 && selectedSourceIds.length < sources.length;

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate = someSourcesSelected;
    }
  }, [someSourcesSelected]);

  const toggleSelectSource = useCallback((sourceId: string) => {
    setSelectedSourceIds((prev) =>
      prev.includes(sourceId) ? prev.filter((id) => id !== sourceId) : [...prev, sourceId],
    );
  }, []);

  const handleToggleSelectAllSources = useCallback(() => {
    if (allSourcesSelected) {
      setSelectedSourceIds([]);
    } else {
      setSelectedSourceIds(sources.map((s) => s.id));
    }
  }, [allSourcesSelected, sources]);

  const handleSelectActiveSources = useCallback(() => {
    setSelectedSourceIds(sources.filter((s) => s.is_active).map((s) => s.id));
  }, [sources]);

  const resolveBatchTargetChannels = (): string[] | undefined =>
    quickRunScope === 'all' ? [] : quickRunScope === 'custom' ? quickRunChannels : undefined;

  const fetchStatus = useCallback(async () => {
    try {
      const data = await youtubeApi.getStatus();
      const workerList = Array.isArray(data?.workers) ? data.workers : [];
      const liveCount =
        typeof data?.running_count === 'number'
          ? data.running_count
          : workerList.filter((w) => w.is_running).length;
      const nextLogs = Array.isArray(data?.logs) ? data.logs : [];
      setWorkers((prev) => (JSON.stringify(prev) === JSON.stringify(workerList) ? prev : workerList));
      setRunningCount(liveCount);
      setIsRunning(Boolean(data?.is_running) || liveCount > 0);
      setLogs((prev) =>
        prev.length === nextLogs.length && prev[prev.length - 1] === nextLogs[nextLogs.length - 1]
          ? prev
          : nextLogs,
      );
    } catch {
      // ignore transient poll errors
    }
  }, []);

  const workerBySourceId = useMemo(
    () => new Map(workers.map((w) => [w.source_id, w])),
    [workers],
  );

  const isSourceRunning = useCallback(
    (src: YouTubeSourceRecord): boolean => {
      const w = workerBySourceId.get(src.id);
      if (w !== undefined) return Boolean(w.is_running);
      return Boolean(src.is_running);
    },
    [workerBySourceId],
  );

  const selectedIdleCount = useMemo(
    () =>
      selectedSourceIds.filter((sid) => {
        const w = workerBySourceId.get(sid);
        if (w !== undefined) return !w.is_running;
        const s = sources.find((item) => item.id === sid);
        return s ? !s.is_running : true;
      }).length,
    [selectedSourceIds, workerBySourceId, sources],
  );

  const fetchHistory = useCallback(async () => {
    setLoadingHistory(true);
    try {
      const data = await youtubeApi.getHistory(200);
      setHistory(Array.isArray(data?.items) ? data.items : []);
    } catch {
      // ignore
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  const fetchCookieStatus = useCallback(async () => {
    try {
      const data = await youtubeApi.getCookiesStatus();
      setCookieStatus(data);
    } catch {
      // ignore
    }
  }, []);

  const handleSaveCookies = async () => {
    const trimmed = rawCookieText.trim();
    if (!trimmed) {
      setNotice({
        type: 'err',
        text: 'Hãy dán nội dung Cookie YouTube (JSON từ Cookie-Editor hoặc nội dung file cookies.txt).',
      });
      return;
    }
    setSavingCookies(true);
    setNotice(null);
    try {
      const { ok, status, data } = await youtubeApi.saveCookies(trimmed);
      if (!ok || data?.status !== 'success') {
        throw new Error(data?.detail || `HTTP ${status}`);
      }
      setRawCookieText('');
      await fetchCookieStatus();
      setShowCookiePanel(false);
      setNotice({
        type: 'ok',
        text: `Đã lưu ${data.cookie_count || 0} Cookie YouTube (${data.has_auth_cookie ? 'đã đăng nhập' : 'chưa có cookie đăng nhập'}) — yt-dlp sẽ tự dùng ngay ở lượt tải tới!`,
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không lưu được Cookie YouTube.' });
    } finally {
      setSavingCookies(false);
    }
  };

  const handleDeleteCookies = async () => {
    if (!window.confirm('Xóa Cookie YouTube đã lưu trên máy chủ?')) return;
    try {
      await youtubeApi.deleteCookies();
      await fetchCookieStatus();
      setNotice({ type: 'ok', text: 'Đã xóa Cookie YouTube.' });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không xóa được Cookie YouTube.' });
    }
  };

  useEffect(() => {
    void fetchSources();
    void fetchStatus();
    void fetchCookieStatus();
  }, [fetchSources, fetchStatus, fetchCookieStatus]);

  useEffect(() => {
    if (activeTab === 'history') {
      void fetchHistory();
    }
  }, [activeTab, fetchHistory]);

  useEffect(() => {
    if (!isRunning && activeTab !== 'pipeline') return;
    let tick = 0;
    const timer = window.setInterval(() => {
      tick += 1;
      void fetchStatus();
      if (isRunning && tick % 3 === 0) {
        void fetchSources({ silent: true });
      }
    }, 2500);
    return () => window.clearInterval(timer);
  }, [isRunning, activeTab, fetchStatus, fetchSources]);

  const handleAddSource = async (e: FormEvent) => {
    e.preventDefault();
    const cleanUrl = channelUrl.trim();
    if (!cleanUrl) {
      setNotice({ type: 'err', text: 'Hãy dán link kênh YouTube (VD: https://www.youtube.com/@TenKenh).' });
      return;
    }
    if (targetScope === 'custom' && selectedChannels.length === 0) {
      setNotice({ type: 'err', text: 'Hãy chọn ít nhất 1 kênh đích hoặc chuyển sang "Tất cả kênh".' });
      return;
    }
    setSubmitting(true);
    setNotice(null);
    try {
      const { ok, status, data } = await youtubeApi.addSource({
        channel_url: cleanUrl,
        name: sourceName.trim() || undefined,
        distribution_mode: distributionMode,
        target_channels: targetScope === 'all' ? [] : selectedChannels,
        lookback_days: lookbackDays,
        max_videos_per_run: maxVideosPerRun,
        edit_mode: editMode,
        skip_topic_filter: true,
      });
      if (!ok || data?.status !== 'success') {
        throw new Error(data?.detail || `HTTP ${status}`);
      }
      setChannelUrl('');
      setSourceName('');
      const createdId = data.source?.id;
      await fetchSources({ silent: true });
      if (createdId) {
        setSelectedSourceIds((prev) => (prev.includes(createdId) ? prev : [...prev, createdId]));
      }
      setNotice({
        type: 'ok',
        text: `Đã thêm nguồn YouTube Shorts "${data.source?.name}" (lấy ${maxVideosPerRun} bài mới/lượt${lookbackDays > 0 ? `, trong ${lookbackDays} ngày` : ', không giới hạn ngày'}) và tự chọn vào danh sách chạy đồng thời!`,
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không thêm được nguồn YouTube.' });
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleTargetChannelForSource = async (src: YouTubeSourceRecord, ch: string) => {
    const current = src.target_channels || [];
    const exists = current.some((c) => c.toLowerCase() === ch.toLowerCase());
    const nextTargets = exists
      ? current.filter((c) => c.toLowerCase() !== ch.toLowerCase())
      : [...current, ch];
    try {
      await youtubeApi.updateSource(src.id, { target_channels: nextTargets });
      await fetchSources({ silent: true });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không cập nhật được kênh phân phối.' });
    }
  };

  const handleSetAllChannelsForSource = async (src: YouTubeSourceRecord) => {
    try {
      await youtubeApi.updateSource(src.id, { target_channels: [] });
      await fetchSources({ silent: true });
      setNotice({
        type: 'ok',
        text: `Đã đặt nguồn "${src.name}" phân phối đều cho TẤT CẢ các kênh.`,
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không cập nhật được.' });
    }
  };

  const handleUpdateSourceField = async (src: YouTubeSourceRecord, patch: Partial<YouTubeSourceRecord>) => {
    try {
      await youtubeApi.updateSource(src.id, patch);
      await fetchSources({ silent: true });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Cập nhật nguồn thất bại.' });
    }
  };

  const handleDeleteSource = async (src: YouTubeSourceRecord) => {
    if (!window.confirm(`Xóa nguồn YouTube "${src.name}"?`)) return;
    try {
      await youtubeApi.deleteSource(src.id);
      await fetchSources({ silent: true });
      setNotice({ type: 'ok', text: `Đã xóa nguồn "${src.name}".` });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Xóa nguồn thất bại.' });
    }
  };

  const getSourceLimit = (src: YouTubeSourceRecord) =>
    draftLimits[src.id] ?? src.max_videos_per_run ?? 10;

  const setDraftLimitForSource = (sourceId: string, nextLimit: number) => {
    const clamped = Math.max(1, Math.min(200, Math.round(nextLimit) || 1));
    setDraftLimits((prev) => ({ ...prev, [sourceId]: clamped }));
  };

  const handleSetSourceLimit = async (src: YouTubeSourceRecord, nextLimit: number) => {
    const clamped = Math.max(1, Math.min(200, Math.round(nextLimit) || 10));
    setDraftLimits((prev) => ({ ...prev, [src.id]: clamped }));
    if (clamped !== src.max_videos_per_run) {
      await handleUpdateSourceField(src, { max_videos_per_run: clamped });
    }
  };

  const handlePreview = async (src: YouTubeSourceRecord) => {
    const desired = getSourceLimit(src);
    setPreviewingId(src.id);
    setNotice(null);
    try {
      const { ok, status, data } = await youtubeApi.previewSource(src.id, desired);
      if (!ok || data?.status !== 'success') {
        throw new Error(data?.detail || `HTTP ${status}`);
      }
      setPreviewsBySource((prev) => ({ ...prev, [src.id]: data }));
      setNotice({
        type: 'ok',
        text: `Quét xong "${data.channel_name}": đã bỏ qua ${data.already_done_count} bài cũ → lấy sẵn ${data.ready_count} bài MỚI tiếp theo sẵn sàng dựng.`,
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Quét thử YouTube Shorts thất bại.' });
    } finally {
      setPreviewingId(null);
    }
  };

  const clearPreviewForSource = (sourceId: string) => {
    setPreviewsBySource((prev) => {
      const next = { ...prev };
      delete next[sourceId];
      return next;
    });
  };

  const handleRunOnce = async (options?: {
    sourceId?: string;
    sourceIds?: string[];
    limit?: number;
    limitMode?: LimitSplitMode;
    targetChannels?: string[];
    distributionMode?: YouTubeDistributionMode;
    stayOnCurrentTab?: boolean;
  }) => {
    setNotice(null);
    try {
      const res = await youtubeApi.startOnce({
        sourceId: options?.sourceId,
        sourceIds: options?.sourceIds,
        limit: options?.limit,
        limitMode: options?.limitMode,
        targetChannels: options?.targetChannels,
        distributionMode: options?.distributionMode,
      });
      if (res?.status === 'error') {
        setNotice({ type: 'err', text: res.message || 'Nguồn YouTube đã chọn đang chạy rồi.' });
        return;
      }
      setIsRunning(true);
      if (options?.sourceId && !options?.sourceIds) {
        setActiveLogSourceId(options.sourceId);
      } else {
        setActiveLogSourceId('ALL');
      }
      if (!options?.stayOnCurrentTab) {
        switchTab('pipeline');
      }
      void fetchStatus();
      void fetchSources({ silent: true });
      const startedCount = res?.started_count || (options?.sourceIds?.length || 1);
      const alreadyCount = res?.already_running_count || 0;
      const startedNames = (res?.started || []).map((s) => s.source_name).join(', ');
      setNotice({
        type: 'ok',
        text:
          startedCount > 1
            ? `Đã bật ${startedCount} luồng chạy riêng biệt song song (${startedNames})${alreadyCount > 0 ? ` · ${alreadyCount} nguồn đã chạy trước đó` : ''}.`
            : `Đã khởi động luồng riêng cho ${startedNames || 'nguồn YouTube'}${options?.limit ? ` (mục tiêu ${options.limit} bài mới)` : ''}${alreadyCount > 0 ? ` · ${alreadyCount} nguồn khác đang chạy sẵn` : ''}.`,
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không khởi động được pipeline YouTube.' });
    }
  };

  const handleRunMultiSelected = async () => {
    if (selectedSourceIds.length === 0) {
      setNotice({ type: 'err', text: 'Hãy tick chọn ít nhất 1 kênh YouTube nguồn để chạy.' });
      return;
    }
    if (quickRunScope === 'custom' && quickRunChannels.length === 0) {
      setNotice({ type: 'err', text: 'Hãy chọn ít nhất 1 kênh TikTok đích hoặc đổi sang "Trộn đều tất cả".' });
      return;
    }
    await handleRunOnce({
      sourceIds: selectedSourceIds,
      limit: limitMode === 'source_default' ? undefined : quickRunLimit,
      limitMode,
      targetChannels: resolveBatchTargetChannels(),
    });
  };

  const handleRunLoop = async () => {
    if (selectedSourceIds.length === 0) {
      setNotice({ type: 'err', text: 'Hãy chọn ít nhất 1 kênh YouTube nguồn để chạy lặp.' });
      return;
    }
    if (quickRunScope === 'custom' && quickRunChannels.length === 0) {
      setNotice({ type: 'err', text: 'Hãy chọn ít nhất 1 kênh TikTok đích hoặc đổi sang "Trộn đều tất cả".' });
      return;
    }
    setNotice(null);
    try {
      const res = await youtubeApi.startLoop(intervalMin, {
        sourceIds: selectedSourceIds,
        limit: limitMode === 'source_default' ? undefined : quickRunLimit,
        limitMode,
        targetChannels: resolveBatchTargetChannels(),
      });
      if (res?.status === 'error') {
        setNotice({ type: 'err', text: res.message || 'Các nguồn đã chọn đang chạy rồi.' });
        return;
      }
      setIsRunning(true);
      setActiveLogSourceId('ALL');
      void fetchStatus();
      void fetchSources({ silent: true });
      const startedCount = res?.started_count || selectedSourceIds.length;
      setNotice({
        type: 'ok',
        text: `Đã bật ${startedCount} luồng chạy lặp riêng biệt mỗi ${intervalMin} phút.`,
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không bật được chế độ chạy lặp.' });
    }
  };

  const handleStop = async (sourceId?: string, sourceNameLabel?: string) => {
    setNotice(null);
    try {
      await youtubeApi.stop(sourceId);
      await fetchStatus();
      await fetchSources({ silent: true });
      setNotice({
        type: 'ok',
        text: sourceId
          ? `Đã dừng luồng riêng của nguồn "${sourceNameLabel || sourceId}". Các luồng khác vẫn tiếp tục chạy.`
          : 'Đã dừng toàn bộ các luồng YouTube Shorts đang chạy.',
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không dừng được luồng YouTube.' });
    }
  };

  const openLogForSource = (sourceId: string) => {
    setActiveLogSourceId(sourceId);
    switchTab('pipeline');
  };

  return {
    activeTab,
    switchTab,
    sources,
    allChannels,
    loading,
    notice,
    selectedSourceIds,
    setSelectedSourceIds,
    selectAllRef,
    allSourcesSelected,
    toggleSelectSource,
    handleToggleSelectAllSources,
    handleSelectActiveSources,
    // Add source form
    channelUrl,
    setChannelUrl,
    sourceName,
    setSourceName,
    targetScope,
    setTargetScope,
    selectedChannels,
    setSelectedChannels,
    distributionMode,
    setDistributionMode,
    lookbackDays,
    setLookbackDays,
    maxVideosPerRun,
    setMaxVideosPerRun,
    editMode,
    setEditMode,
    submitting,
    handleAddSource,
    // Source cards
    editingChannelsId,
    setEditingChannelsId,
    previewingId,
    previewsBySource,
    clearPreviewForSource,
    getSourceLimit,
    setDraftLimitForSource,
    handleSetSourceLimit,
    handlePreview,
    handleToggleTargetChannelForSource,
    handleSetAllChannelsForSource,
    handleUpdateSourceField,
    handleDeleteSource,
    fetchSources,
    // Workers & Pipeline
    isRunning,
    runningCount,
    workers,
    workerBySourceId,
    isSourceRunning,
    selectedIdleCount,
    activeLogSourceId,
    setActiveLogSourceId,
    logs,
    intervalMin,
    setIntervalMin,
    quickRunLimit,
    setQuickRunLimit,
    limitMode,
    setLimitMode,
    quickRunScope,
    setQuickRunScope,
    quickRunChannels,
    setQuickRunChannels,
    handleRunOnce,
    handleRunMultiSelected,
    handleRunLoop,
    handleStop,
    openLogForSource,
    // History
    history,
    loadingHistory,
    fetchHistory,
    // Cookies
    cookieStatus,
    showCookiePanel,
    setShowCookiePanel,
    rawCookieText,
    setRawCookieText,
    savingCookies,
    handleSaveCookies,
    handleDeleteCookies,
  };
}

export type YouTubeController = ReturnType<typeof useYouTubeController>;
