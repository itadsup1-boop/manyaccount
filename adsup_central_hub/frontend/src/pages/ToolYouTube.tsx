import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Clock,
  ExternalLink,
  History,
  Layers,
  Play,
  PlaySquare,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Sliders,
  Square,
  Terminal,
  Trash2,
} from 'lucide-react';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import { EDIT_MODES_CATALOG } from '../components/editors/editModesCatalog';
import {
  youtubeApi,
  type YouTubeDistributionMode,
  type YouTubeHistoryItem,
  type YouTubePreviewResponse,
  type YouTubeSourceRecord,
  type YouTubeWorkerStatus,
} from '../api/youtubeApi';
import './ToolYouTube.css';

type YouTubeTab = 'sources' | 'pipeline' | 'history';
type LimitSplitMode = 'total' | 'per_source' | 'source_default';

const LOOKBACK_PRESETS = [
  { days: 0, label: 'Thuần theo số lượng (không giới hạn ngày)' },
  { days: 30, label: '30 ngày' },
  { days: 90, label: '3 tháng' },
  { days: 180, label: '6 tháng' },
  { days: 365, label: '1 năm' },
];

const BATCH_PRESETS = [10, 20, 30, 50];

function formatPerSourceShare(
  totalLimit: number,
  sourceCount: number,
  mode: LimitSplitMode = 'total',
): string {
  if (sourceCount <= 0) return 'Chọn ít nhất 1 nguồn YouTube';
  if (mode === 'source_default') {
    return `${sourceCount} luồng riêng · mỗi nguồn lấy theo số bài trên thẻ`;
  }
  if (mode === 'per_source') {
    return `${sourceCount} luồng riêng · mỗi luồng lấy ${totalLimit} bài (tổng ${totalLimit * sourceCount} bài)`;
  }
  if (sourceCount === 1) return `1 luồng riêng · lấy tiếp ${totalLimit} bài mới`;
  const lo = Math.max(1, Math.floor(totalLimit / sourceCount));
  const hi = Math.max(1, Math.ceil(totalLimit / sourceCount));
  const perText = lo === hi ? `${lo}` : `${lo}–${hi}`;
  return `${sourceCount} luồng song song · chia đều ≈ ${perText} bài/luồng`;
}

export default function ToolYouTube() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = (searchParams.get('tab') as YouTubeTab) || 'sources';
  const [activeTab, setActiveTab] = useState<YouTubeTab>(
    initialTab === 'pipeline' || initialTab === 'history' ? initialTab : 'sources',
  );

  const [sources, setSources] = useState<YouTubeSourceRecord[]>([]);
  const [allChannels, setAllChannels] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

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

  // Worker & History state + Pipeline quick-run controls (shared between Tab 1 multi-bar & Tab 2)
  const [isRunning, setIsRunning] = useState(false);
  const [runningCount, setRunningCount] = useState(0);
  const [workers, setWorkers] = useState<YouTubeWorkerStatus[]>([]);
  const [activeLogSourceId, setActiveLogSourceId] = useState<string>('ALL');
  const [logs, setLogs] = useState<string[]>([]);
  const [intervalMin, setIntervalMin] = useState<number>(60);
  const [quickRunLimit, setQuickRunLimit] = useState<number>(20);
  const [limitMode, setLimitMode] = useState<LimitSplitMode>('total');
  const [quickRunScope, setQuickRunScope] = useState<'source' | 'all' | 'custom'>('source');
  const [quickRunChannels, setQuickRunChannels] = useState<string[]>([]);
  const [history, setHistory] = useState<YouTubeHistoryItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  useEffect(() => {
    const paramTab = searchParams.get('tab') as YouTubeTab | null;
    if (paramTab && (paramTab === 'sources' || paramTab === 'pipeline' || paramTab === 'history')) {
      setActiveTab(paramTab);
    }
  }, [searchParams]);

  const switchTab = (next: YouTubeTab) => {
    setActiveTab(next);
    setSearchParams({ tab: next });
  };

  const fetchSources = useCallback(async () => {
    setLoading(true);
    try {
      const data = await youtubeApi.getSources();
      const list = Array.isArray(data?.sources) ? data.sources : [];
      setSources(list);
      setAllChannels(Array.isArray(data?.all_channels) ? data.all_channels : []);
      setSelectedSourceIds((prev) => {
        const validIds = new Set(list.map((s) => s.id));
        if (!hasInitializedSelectionRef.current && list.length > 0) {
          hasInitializedSelectionRef.current = true;
          const activeIds = list.filter((s) => s.is_active).map((s) => s.id);
          return activeIds.length > 0 ? activeIds : list.map((s) => s.id);
        }
        return prev.filter((id) => validIds.has(id));
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không tải được danh sách nguồn YouTube.' });
    } finally {
      setLoading(false);
    }
  }, []);

  const allSourcesSelected = sources.length > 0 && selectedSourceIds.length === sources.length;
  const someSourcesSelected = selectedSourceIds.length > 0 && selectedSourceIds.length < sources.length;

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate = someSourcesSelected;
    }
  }, [someSourcesSelected]);

  const toggleSelectSource = (sourceId: string) => {
    setSelectedSourceIds((prev) =>
      prev.includes(sourceId) ? prev.filter((id) => id !== sourceId) : [...prev, sourceId],
    );
  };

  const handleToggleSelectAllSources = () => {
    if (allSourcesSelected) {
      setSelectedSourceIds([]);
    } else {
      setSelectedSourceIds(sources.map((s) => s.id));
    }
  };

  const handleSelectActiveSources = () => {
    setSelectedSourceIds(sources.filter((s) => s.is_active).map((s) => s.id));
  };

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
      setWorkers(workerList);
      setRunningCount(liveCount);
      setIsRunning(Boolean(data?.is_running) || liveCount > 0);
      setLogs(Array.isArray(data?.logs) ? data.logs : []);
    } catch {
      // ignore transient poll errors
    }
  }, []);

  const workerBySourceId = new Map(workers.map((w) => [w.source_id, w]));
  const isSourceRunning = (src: YouTubeSourceRecord): boolean => {
    const w = workerBySourceId.get(src.id);
    if (w !== undefined) return Boolean(w.is_running);
    return Boolean(src.is_running);
  };
  const selectedIdleCount = selectedSourceIds.filter((sid) => {
    const w = workerBySourceId.get(sid);
    if (w !== undefined) return !w.is_running;
    const s = sources.find((item) => item.id === sid);
    return s ? !s.is_running : true;
  }).length;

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

  useEffect(() => {
    void fetchSources();
    void fetchStatus();
  }, [fetchSources, fetchStatus]);

  useEffect(() => {
    if (activeTab === 'history') {
      void fetchHistory();
    }
  }, [activeTab, fetchHistory]);

  useEffect(() => {
    if (!isRunning && activeTab !== 'pipeline') return;
    const timer = window.setInterval(() => {
      void fetchStatus();
      if (isRunning) {
        void fetchSources();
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
      await fetchSources();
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
      await fetchSources();
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không cập nhật được kênh phân phối.' });
    }
  };

  const handleSetAllChannelsForSource = async (src: YouTubeSourceRecord) => {
    try {
      await youtubeApi.updateSource(src.id, { target_channels: [] });
      await fetchSources();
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
      await fetchSources();
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Cập nhật nguồn thất bại.' });
    }
  };

  const handleDeleteSource = async (src: YouTubeSourceRecord) => {
    if (!window.confirm(`Xóa nguồn YouTube "${src.name}"?`)) return;
    try {
      await youtubeApi.deleteSource(src.id);
      await fetchSources();
      setNotice({ type: 'ok', text: `Đã xóa nguồn "${src.name}".` });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Xóa nguồn thất bại.' });
    }
  };

  const getSourceLimit = (src: YouTubeSourceRecord) =>
    draftLimits[src.id] ?? src.max_videos_per_run ?? 10;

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
      void fetchSources();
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
      void fetchSources();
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
      await fetchSources();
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

  return (
    <div className="yt-page">
      <ToolPageHeader
        title="Tool YouTube Shorts (Đa Luồng Riêng Biệt)"
        description="Mỗi kênh YouTube bạn chọn sẽ chạy bằng 1 luồng xử lý riêng biệt song song, tự điều phối sang các kênh TikTok rảnh khác nhau (không đụng profile Chrome, không trùng bài cũ)"
        status={
          <span className={`status-pill ${isRunning ? 'status-pill--success' : 'status-pill--info'}`}>
            <PlaySquare size={13} />{' '}
            {runningCount > 1
              ? `Đang chạy ${runningCount} luồng song song`
              : isRunning
                ? 'Đang chạy 1 luồng...'
                : `${sources.length} nguồn YouTube`}
          </span>
        }
      />

      {/* TOP TABS */}
      <div className="yt-tabs-bar" role="tablist" aria-label="Các mục Tool YouTube Shorts">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'sources'}
          className={`yt-tab-btn ${activeTab === 'sources' ? 'active' : ''}`}
          onClick={() => switchTab('sources')}
        >
          <PlaySquare size={15} /> Nguồn Kênh &amp; Phân Kênh ({sources.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'pipeline'}
          className={`yt-tab-btn ${activeTab === 'pipeline' ? 'active' : ''}`}
          onClick={() => switchTab('pipeline')}
        >
          <Terminal size={15} /> Chạy Pipeline &amp; Log {runningCount > 0 ? `(${runningCount} luồng ●)` : isRunning ? '●' : ''}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === 'history'}
          className={`yt-tab-btn ${activeTab === 'history' ? 'active' : ''}`}
          onClick={() => switchTab('history')}
        >
          <History size={15} /> Lịch Sử Đã Dựng
        </button>

        <Link
          to="/edit-studio"
          className="yt-tab-btn"
          style={{ marginLeft: 'auto', textDecoration: 'none', color: '#4f46e5' }}
        >
          <Sliders size={14} /> Mở Studio Dạng Edit
        </Link>
      </div>

      {notice && (
        <div
          role={notice.type === 'err' ? 'alert' : 'status'}
          className={`yt-notice ${notice.type === 'ok' ? 'yt-notice--ok' : 'yt-notice--err'}`}
        >
          {notice.type === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
          <span>{notice.text}</span>
        </div>
      )}

      {/* TAB 1: SOURCES & CHANNEL DISTRIBUTION */}
      {activeTab === 'sources' && (
        <>
          <section className="yt-card" aria-labelledby="yt-add-heading">
            <div className="yt-card__head">
              <div>
                <h2 id="yt-add-heading" className="yt-card__title">
                  <Plus size={17} color="#dc2626" /> Thêm kênh YouTube nguồn (tự vào tab /shorts)
                </h2>
                <p className="yt-card__sub">
                  Dán link kênh bất kỳ (VD <code>https://www.youtube.com/@TenKenh</code>) — mặc định quét <strong>6 tháng gần nhất</strong> và <strong>chia đều cho tất cả {allChannels.length} kênh</strong>. Sau này có nhiều nguồn chỉ cần tick phân chia lại từng kênh.
                </p>
              </div>
            </div>

            <form onSubmit={handleAddSource}>
              <div className="yt-form-grid">
                <div className="yt-field">
                  <label htmlFor="yt-url-input">Link kênh YouTube *</label>
                  <input
                    id="yt-url-input"
                    type="text"
                    className="form-input"
                    required
                    placeholder="https://www.youtube.com/@TenKenh hoặc @TenKenh"
                    value={channelUrl}
                    onChange={(e) => setChannelUrl(e.target.value)}
                  />
                </div>

                <div className="yt-field">
                  <label htmlFor="yt-name-input">Tên gợi nhớ (tùy chọn)</label>
                  <input
                    id="yt-name-input"
                    type="text"
                    className="form-input"
                    placeholder="Tự lấy theo tên kênh YT"
                    value={sourceName}
                    onChange={(e) => setSourceName(e.target.value)}
                  />
                </div>

                <div className="yt-field">
                  <label htmlFor="yt-limit-input">Số video MỚI / lượt</label>
                  <input
                    id="yt-limit-input"
                    type="number"
                    min={1}
                    max={200}
                    className="form-input"
                    value={maxVideosPerRun}
                    onChange={(e) => setMaxVideosPerRun(Math.max(1, Math.min(200, Number(e.target.value) || 10)))}
                  />
                </div>

                <div className="yt-field">
                  <label htmlFor="yt-mode-select">Dạng Edit video</label>
                  <select
                    id="yt-mode-select"
                    className="form-select"
                    value={editMode}
                    onChange={(e) => setEditMode(e.target.value)}
                  >
                    <option value="hook_then_original">Hook + Tiếng gốc (Mặc định YouTube)</option>
                    {EDIT_MODES_CATALOG.filter((m) => m.id !== 'article_news' && m.id !== 'hook_then_original').map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.shortName}
                      </option>
                    ))}
                    <option value="auto">Theo Studio của từng kênh</option>
                  </select>
                </div>
              </div>

              <div className="yt-options-row">
                <div className="yt-pill-group" role="group" aria-label="Phạm vi thời gian quét">
                  <span className="yt-pill-label">
                    <Clock size={13} style={{ verticalAlign: '-2px' }} /> Quét Shorts trong:
                  </span>
                  {LOOKBACK_PRESETS.map((p) => (
                    <button
                      key={p.days}
                      type="button"
                      className={`yt-choice-pill ${lookbackDays === p.days ? 'active' : ''}`}
                      onClick={() => setLookbackDays(p.days)}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>

                <div className="yt-pill-group" role="group" aria-label="Cách chia video cho các kênh">
                  <span className="yt-pill-label">Cách chia:</span>
                  <button
                    type="button"
                    className={`yt-choice-pill ${distributionMode === 'round_robin' ? 'active' : ''}`}
                    onClick={() => setDistributionMode('round_robin')}
                  >
                    Chia đều luân phiên (mỗi kênh video khác nhau)
                  </button>
                  <button
                    type="button"
                    className={`yt-choice-pill ${distributionMode === 'auto_route' ? 'active' : ''}`}
                    onClick={() => setDistributionMode('auto_route')}
                    title="Tự động phân tích nội dung video để đẩy vào đúng kênh chuyên ngành (tin thời sự/tổng hợp vào Adsupnews)"
                  >
                    Tự chia theo đúng chủ đề kênh (tránh lệch chủ đề)
                  </button>
                  <button
                    type="button"
                    className={`yt-choice-pill ${distributionMode === 'broadcast' ? 'active' : ''}`}
                    onClick={() => setDistributionMode('broadcast')}
                  >
                    Up cùng 1 video lên tất cả kênh (riêng Frame/Voice)
                  </button>
                </div>
              </div>

              <div className="yt-options-row" style={{ marginTop: '0.65rem', paddingTop: '0.65rem' }}>
                <div className="yt-pill-group">
                  <span className="yt-pill-label">Kênh đích nhận bài:</span>
                  <button
                    type="button"
                    className={`yt-choice-pill ${targetScope === 'all' ? 'active' : ''}`}
                    onClick={() => setTargetScope('all')}
                  >
                    Tất cả các kênh ({allChannels.length} kênh)
                  </button>
                  <button
                    type="button"
                    className={`yt-choice-pill ${targetScope === 'custom' ? 'active' : ''}`}
                    onClick={() => setTargetScope('custom')}
                  >
                    Chọn riêng từng kênh
                  </button>
                </div>

                <button type="submit" className="btn btn-primary" disabled={submitting}>
                  <Plus size={16} />
                  {submitting ? 'Đang thêm...' : 'Thêm nguồn YouTube Shorts'}
                </button>
              </div>

              {targetScope === 'custom' && (
                <div className="yt-channel-picker" role="group" aria-label="Chọn kênh nhận bài">
                  {allChannels.map((ch) => {
                    const isSel = selectedChannels.includes(ch);
                    return (
                      <button
                        key={ch}
                        type="button"
                        className={`yt-ch-chip ${isSel ? 'selected' : ''}`}
                        onClick={() =>
                          setSelectedChannels((prev) =>
                            prev.includes(ch) ? prev.filter((x) => x !== ch) : [...prev, ch],
                          )
                        }
                      >
                        {isSel && <Check size={12} />} @{ch}
                      </button>
                    );
                  })}
                </div>
              )}
            </form>
          </section>

          {/* SOURCES LIST */}
          <section className="yt-card">
            <div className="yt-card__head">
              <div>
                <h2 className="yt-card__title">
                  <Layers size={17} color="#0f172a" /> Danh sách kênh YouTube Shorts đang cấu hình ({sources.length})
                </h2>
                <p className="yt-card__sub">
                  Mỗi nguồn bạn chọn chạy bằng <strong>1 luồng độc lập riêng biệt</strong> — có thể bật/tắt từng nguồn tự do mà không làm gián đoạn các nguồn khác.
                </p>
              </div>
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                {runningCount > 0 && (
                  <button type="button" className="btn btn-danger" onClick={() => void handleStop()}>
                    <Square size={14} /> Dừng tất cả ({runningCount} luồng)
                  </button>
                )}
                <button type="button" className="btn btn-ghost" onClick={() => void fetchSources()}>
                  <RefreshCw size={15} /> Làm mới
                </button>
              </div>
            </div>

            {/* Multi-source selection & independent multi-thread run toolbar */}
            {sources.length > 0 && (
              <div className={`yt-multi-bar ${selectedSourceIds.length === 0 ? 'yt-multi-bar--empty' : ''}`}>
                <div className="yt-multi-bar__row">
                  <div className="yt-multi-bar__group">
                    <label className="yt-checkbox-label" htmlFor="yt-select-all-sources">
                      <input
                        id="yt-select-all-sources"
                        ref={selectAllRef}
                        type="checkbox"
                        className="yt-checkbox"
                        checked={allSourcesSelected}
                        onChange={handleToggleSelectAllSources}
                      />
                      <span>
                        Chọn nguồn chạy đa luồng ({selectedSourceIds.length}/{sources.length})
                      </span>
                    </label>

                    {sources.map((src) => {
                      const isSel = selectedSourceIds.includes(src.id);
                      const srcRunning = isSourceRunning(src);
                      return (
                        <button
                          key={src.id}
                          type="button"
                          className={`yt-src-chip ${isSel ? 'selected' : ''}`}
                          onClick={() => toggleSelectSource(src.id)}
                        >
                          {srcRunning && <span className="yt-live-dot" title="Luồng nguồn này đang chạy" />}
                          {isSel && <Check size={12} />} {src.name}
                          {!src.is_active ? ' (tạm dừng)' : ''}
                        </button>
                      );
                    })}
                  </div>

                  <div className="yt-multi-bar__group">
                    {sources.some((s) => !s.is_active) && (
                      <button
                        type="button"
                        className="btn btn-ghost"
                        style={{ padding: '0.28rem 0.6rem', fontSize: '0.75rem' }}
                        onClick={handleSelectActiveSources}
                      >
                        Chỉ chọn nguồn đang bật
                      </button>
                    )}
                    {selectedSourceIds.length > 0 && (
                      <button
                        type="button"
                        className="btn btn-ghost"
                        style={{ padding: '0.28rem 0.6rem', fontSize: '0.75rem' }}
                        onClick={() => setSelectedSourceIds([])}
                      >
                        Bỏ chọn
                      </button>
                    )}
                  </div>
                </div>

                <div className="yt-multi-bar__row">
                  <div className="yt-multi-bar__group">
                    <span style={{ fontSize: '0.78rem', fontWeight: 700, color: '#334155' }}>
                      Số bài cho các luồng:
                    </span>
                    <button
                      type="button"
                      className={`yt-choice-pill ${limitMode === 'total' ? 'active' : ''}`}
                      onClick={() => setLimitMode('total')}
                    >
                      Chia đều tổng
                    </button>
                    <button
                      type="button"
                      className={`yt-choice-pill ${limitMode === 'per_source' ? 'active' : ''}`}
                      onClick={() => setLimitMode('per_source')}
                    >
                      Mỗi luồng riêng
                    </button>
                    <button
                      type="button"
                      className={`yt-choice-pill ${limitMode === 'source_default' ? 'active' : ''}`}
                      onClick={() => setLimitMode('source_default')}
                    >
                      Theo từng thẻ
                    </button>

                    {limitMode !== 'source_default' && (
                      <>
                        <input
                          type="number"
                          min={1}
                          max={200}
                          aria-label="Số video mới cho các luồng YouTube đã chọn"
                          className="form-input"
                          style={{ width: '76px', padding: '4px 8px', fontWeight: 800, background: '#ffffff' }}
                          value={quickRunLimit}
                          onChange={(e) => setQuickRunLimit(Math.max(1, Math.min(200, Number(e.target.value) || 1)))}
                        />
                        {BATCH_PRESETS.map((n) => (
                          <button
                            key={n}
                            type="button"
                            className={`yt-choice-pill ${quickRunLimit === n ? 'active' : ''}`}
                            onClick={() => setQuickRunLimit(n)}
                          >
                            {n} bài
                          </button>
                        ))}
                      </>
                    )}
                    <span className="yt-multi-hint">
                      {formatPerSourceShare(quickRunLimit, selectedSourceIds.length, limitMode)}
                    </span>
                  </div>

                  <button
                    type="button"
                    className="btn btn-success"
                    disabled={
                      selectedSourceIds.length === 0 ||
                      selectedIdleCount === 0 ||
                      (quickRunScope === 'custom' && quickRunChannels.length === 0)
                    }
                    onClick={() => void handleRunMultiSelected()}
                  >
                    <Play size={15} />
                    {selectedSourceIds.length === 0
                      ? 'Tick chọn nguồn để chạy'
                      : selectedIdleCount === 0
                        ? `Tất cả ${selectedSourceIds.length} luồng đã chọn đang chạy`
                        : selectedIdleCount === 1
                          ? `Chạy 1 luồng riêng`
                          : `Chạy đa luồng ${selectedIdleCount} nguồn riêng biệt`}
                  </button>
                </div>

                <div className="yt-multi-bar__row">
                  <div className="yt-multi-bar__group">
                    <span style={{ fontSize: '0.76rem', fontWeight: 700, color: '#475569' }}>
                      Kênh TikTok nhận bài:
                    </span>
                    <button
                      type="button"
                      className={`yt-choice-pill ${quickRunScope === 'source' ? 'active' : ''}`}
                      onClick={() => setQuickRunScope('source')}
                    >
                      Theo từng nguồn
                    </button>
                    <button
                      type="button"
                      className={`yt-choice-pill ${quickRunScope === 'all' ? 'active' : ''}`}
                      onClick={() => setQuickRunScope('all')}
                    >
                      Trộn đều tất cả ({allChannels.length} kênh)
                    </button>
                    <button
                      type="button"
                      className={`yt-choice-pill ${quickRunScope === 'custom' ? 'active' : ''}`}
                      onClick={() => setQuickRunScope('custom')}
                    >
                      Chọn riêng kênh
                    </button>

                    {quickRunScope === 'custom' &&
                      allChannels.map((ch) => {
                        const sel = quickRunChannels.includes(ch);
                        return (
                          <button
                            key={ch}
                            type="button"
                            className={`yt-ch-chip ${sel ? 'selected' : ''}`}
                            onClick={() =>
                              setQuickRunChannels((prev) =>
                                prev.includes(ch) ? prev.filter((x) => x !== ch) : [...prev, ch],
                              )
                            }
                          >
                            {sel && <Check size={11} />} @{ch}
                          </button>
                        );
                      })}
                  </div>
                </div>
              </div>
            )}

            {loading ? (
              <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>
                Đang tải danh sách nguồn YouTube...
              </div>
            ) : sources.length === 0 ? (
              <div
                style={{
                  padding: '2rem 1rem',
                  textAlign: 'center',
                  borderRadius: '12px',
                  background: '#f8fafc',
                  border: '1px dashed #cbd5e1',
                  color: '#475569',
                }}
              >
                Chưa có kênh YouTube nào. Hãy dán link kênh YouTube vào ô phía trên để hệ thống vào tab{' '}
                <strong>/shorts</strong> tải video mới và chia đều cho toàn bộ kênh của bạn!
              </div>
            ) : (
              <div className="yt-source-list">
                {sources.map((src) => {
                  const isAllChannels = !src.target_channels || src.target_channels.length === 0;
                  const effectiveTargets = isAllChannels ? allChannels : src.target_channels;
                  const preview = previewsBySource[src.id];
                  const isEditingCh = editingChannelsId === src.id;
                  const isSelected = selectedSourceIds.includes(src.id);
                  const srcRunning = isSourceRunning(src);
                  const srcWorker = workerBySourceId.get(src.id);
                  const srcPid = srcWorker?.pid ?? src.worker_pid ?? null;

                  return (
                    <article
                      key={src.id}
                      className={`yt-source-card ${isSelected ? 'yt-source-card--selected' : ''} ${!src.is_active ? 'yt-source-card--paused' : ''}`}
                    >
                      <div className="yt-source-card__top">
                        <div style={{ display: 'flex', alignItems: 'flex-start', gap: '0.35rem', minWidth: 0 }}>
                          <label
                            className="yt-source-select-label"
                            htmlFor={`yt-src-check-${src.id}`}
                            title={isSelected ? `Bỏ chọn nguồn ${src.name}` : `Chọn nguồn ${src.name} để chạy đa luồng`}
                          >
                            <input
                              id={`yt-src-check-${src.id}`}
                              type="checkbox"
                              className="yt-checkbox yt-source-select-checkbox"
                              checked={isSelected}
                              onChange={() => toggleSelectSource(src.id)}
                              aria-label={`Chọn nguồn ${src.name} chạy đa luồng`}
                            />
                          </label>

                          <div className="yt-source-card__meta">
                            <div className="yt-source-card__name">
                              <PlaySquare size={16} color="#dc2626" />
                              <span>{src.name}</span>
                              {srcRunning && (
                                <span className="yt-badge yt-badge--all">
                                  <span className="yt-live-dot" /> Đang chạy luồng riêng{srcPid ? ` (PID ${srcPid})` : ''}
                                </span>
                              )}
                              {!srcRunning && isSelected && (
                                <span className="yt-badge yt-badge--all">Đã chọn chạy đa luồng</span>
                              )}
                              <span className={`yt-badge ${isAllChannels ? 'yt-badge--all' : 'yt-badge--blue'}`}>
                                {isAllChannels
                                  ? `Tất cả ${allChannels.length} kênh`
                                  : `${src.target_channels.length} kênh riêng`}
                              </span>
                              <span
                                className={`yt-badge ${
                                  src.distribution_mode === 'auto_route' ? 'yt-badge--blue' : 'yt-badge--red'
                                }`}
                              >
                                {src.distribution_mode === 'broadcast'
                                  ? 'Up cùng video lên mọi kênh'
                                  : src.distribution_mode === 'auto_route'
                                    ? 'Tự chia theo đúng chủ đề kênh'
                                    : 'Chia đều luân phiên'}
                              </span>
                            </div>

                            <a
                              href={src.channel_url}
                              target="_blank"
                              rel="noreferrer"
                              className="yt-source-card__url"
                            >
                              {src.channel_url} <ExternalLink size={11} style={{ verticalAlign: '-1px' }} />
                            </a>

                            <div className="yt-badges">
                              <span className="yt-badge">
                                {src.lookback_days > 0
                                  ? `Trong ${src.lookback_days} ngày`
                                  : 'Thuần theo số lượng (không giới hạn ngày)'}
                              </span>
                              <span className="yt-badge">
                                Edit:{' '}
                                {src.edit_mode === 'auto'
                                  ? 'Hook + Tiếng gốc (Theo Studio)'
                                  : EDIT_MODES_CATALOG.find((m) => m.id === src.edit_mode)?.shortName || src.edit_mode}
                              </span>
                              <span className="yt-badge yt-badge--all">
                                Đã lấy: {src.completed_total || 0} bài cũ (tự bỏ qua)
                              </span>
                            </div>
                          </div>
                        </div>

                        <div className="yt-source-card__actions">
                          <button
                            type="button"
                            className="btn btn-ghost"
                            disabled={previewingId === src.id}
                            onClick={() => void handlePreview(src)}
                          >
                            <Search size={14} />
                            {previewingId === src.id ? 'Đang quét YT...' : `Xem trước ${getSourceLimit(src)} bài mới`}
                          </button>

                          {srcRunning ? (
                            <>
                              <button
                                type="button"
                                className="btn btn-ghost"
                                onClick={() => {
                                  setActiveLogSourceId(src.id);
                                  switchTab('pipeline');
                                }}
                              >
                                <Terminal size={14} /> Xem log luồng này
                              </button>
                              <button
                                type="button"
                                className="btn btn-danger"
                                onClick={() => void handleStop(src.id, src.name)}
                              >
                                <Square size={14} /> Dừng luồng này
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              className="btn btn-primary"
                              onClick={() =>
                                void handleRunOnce({
                                  sourceId: src.id,
                                  limit: getSourceLimit(src),
                                  limitMode: 'per_source',
                                  stayOnCurrentTab: runningCount > 0,
                                })
                              }
                            >
                              <Play size={14} /> Lấy tiếp {getSourceLimit(src)} bài mới
                            </button>
                          )}

                          <button
                            type="button"
                            className="btn btn-ghost"
                            aria-expanded={isEditingCh}
                            onClick={() => setEditingChannelsId(isEditingCh ? null : src.id)}
                          >
                            <Settings2 size={14} /> Cài đặt nâng cao
                          </button>

                          <button
                            type="button"
                            className="btn btn-ghost"
                            onClick={() => void handleUpdateSourceField(src, { is_active: !src.is_active })}
                          >
                            {src.is_active ? 'Tạm dừng' : 'Bật lại'}
                          </button>

                          <button
                            type="button"
                            className="btn btn-ghost"
                            style={{ color: '#dc2626' }}
                            aria-label={`Xóa nguồn ${src.name}`}
                            onClick={() => void handleDeleteSource(src)}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </div>

                      {/* Always-visible inline batch count + channel picker (no hidden menus!) */}
                      <div
                        style={{
                          display: 'flex',
                          flexWrap: 'wrap',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: '10px',
                          padding: '10px 12px',
                          borderRadius: '10px',
                          background: '#f8fafc',
                          border: '1px solid #e2e8f0',
                        }}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                          <span style={{ fontSize: '12px', fontWeight: 700, color: '#334155' }}>
                            Số video MỚI cần lấy:
                          </span>
                          <input
                            type="number"
                            min={1}
                            max={200}
                            aria-label={`Số video mới mỗi lượt cho ${src.name}`}
                            className="form-input"
                            style={{ width: '74px', padding: '4px 8px', fontWeight: 800 }}
                            value={getSourceLimit(src)}
                            onChange={(e) => {
                              const v = Math.max(1, Math.min(200, Number(e.target.value) || 1));
                              setDraftLimits((prev) => ({ ...prev, [src.id]: v }));
                            }}
                            onBlur={() => void handleSetSourceLimit(src, getSourceLimit(src))}
                          />
                          {BATCH_PRESETS.map((n) => (
                            <button
                              key={n}
                              type="button"
                              className={`yt-choice-pill ${getSourceLimit(src) === n ? 'active' : ''}`}
                              onClick={() => void handleSetSourceLimit(src, n)}
                            >
                              {n} bài
                            </button>
                          ))}
                        </div>

                        <div style={{ display: 'flex', alignItems: 'center', gap: '5px', flexWrap: 'wrap' }}>
                          <span style={{ fontSize: '12px', fontWeight: 700, color: '#334155' }}>Kênh đăng:</span>
                          <button
                            type="button"
                            className={`yt-choice-pill ${isAllChannels ? 'active' : ''}`}
                            onClick={() => void handleSetAllChannelsForSource(src)}
                          >
                            Trộn đều tất cả ({allChannels.length})
                          </button>
                          {allChannels.map((ch) => {
                            const checked =
                              !isAllChannels &&
                              src.target_channels.some((c) => c.toLowerCase() === ch.toLowerCase());
                            return (
                              <button
                                key={ch}
                                type="button"
                                className={`yt-ch-chip ${checked ? 'selected' : ''}`}
                                onClick={() => void handleToggleTargetChannelForSource(src, ch)}
                              >
                                {checked && <Check size={11} />} @{ch}
                              </button>
                            );
                          })}
                        </div>
                      </div>

                      {/* Balanced per-channel count strip */}
                      <div className="yt-balance-strip">
                        <strong>Phân bổ đã dựng theo kênh:</strong>
                        {effectiveTargets.map((ch) => (
                          <span key={ch} className="yt-balance-chip">
                            @{ch}: {src.completed_by_channel?.[ch.toLowerCase()] || 0}
                          </span>
                        ))}
                      </div>

                      {/* Expandable advanced settings (lookback window + broadcast vs round_robin) */}
                      {isEditingCh && (
                        <div className="yt-channel-picker" style={{ flexDirection: 'column', gap: '0.6rem' }}>
                          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
                            <span style={{ fontSize: '0.78rem', fontWeight: 700, color: '#334155' }}>
                              Chế độ lọc thời gian &amp; phân phối cho &ldquo;{src.name}&rdquo;:
                            </span>
                            <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                              {LOOKBACK_PRESETS.map((p) => (
                                <button
                                  key={p.days}
                                  type="button"
                                  className={`yt-choice-pill ${src.lookback_days === p.days ? 'active' : ''}`}
                                  onClick={() => void handleUpdateSourceField(src, { lookback_days: p.days })}
                                >
                                  {p.days === 0 ? 'Không giới hạn ngày' : p.label}
                                </button>
                              ))}
                              <button
                                type="button"
                                className={`yt-choice-pill ${src.distribution_mode === 'round_robin' ? 'active' : ''}`}
                                onClick={() => void handleUpdateSourceField(src, { distribution_mode: 'round_robin' })}
                              >
                                Trộn đều (không trùng kênh)
                              </button>
                              <button
                                type="button"
                                className={`yt-choice-pill ${src.distribution_mode === 'auto_route' ? 'active' : ''}`}
                                onClick={() => void handleUpdateSourceField(src, { distribution_mode: 'auto_route' })}
                                title="Tự động phân tích tiêu đề video để đẩy vào đúng kênh chuyên ngành"
                              >
                                Tự chia theo đúng chủ đề kênh
                              </button>
                              <button
                                type="button"
                                className={`yt-choice-pill ${src.distribution_mode === 'broadcast' ? 'active' : ''}`}
                                onClick={() => void handleUpdateSourceField(src, { distribution_mode: 'broadcast' })}
                              >
                                Up cùng video lên tất cả
                              </button>
                            </div>
                          </div>
                        </div>
                      )}

                      {/* Live 6-month Shorts Preview */}
                      {preview && (
                        <div className="yt-preview-box">
                          <div className="yt-preview-summary">
                            <span>
                              Kết quả quét <strong>{preview.channel_name}</strong>:{' '}
                              đã bỏ qua <strong>{preview.already_done_count} bài cũ</strong> →{' '}
                              <strong style={{ color: '#047857' }}>{preview.ready_count} bài MỚI tiếp theo sẵn sàng dựng</strong>{' '}
                              (tổng quét {preview.scanned_total} mục)
                            </span>
                            <button
                              type="button"
                              className="btn btn-ghost"
                              style={{ padding: '0.2rem 0.55rem', fontSize: '0.75rem' }}
                              onClick={() =>
                                setPreviewsBySource((prev) => {
                                  const next = { ...prev };
                                  delete next[src.id];
                                  return next;
                                })
                              }
                            >
                              Ẩn xem trước
                            </button>
                          </div>

                          <div className="yt-preview-grid">
                            {preview.items.map((item) => (
                              <div
                                key={item.video_id}
                                className={`yt-preview-item ${item.status === 'already_done' ? 'yt-preview-item--done' : ''}`}
                              >
                                <img
                                  src={item.thumbnail}
                                  alt={item.title}
                                  className="yt-preview-thumb"
                                  loading="lazy"
                                />
                                <div className="yt-preview-info">
                                  <a
                                    href={item.url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="yt-preview-title"
                                    title={item.title}
                                  >
                                    {item.title}
                                  </a>
                                  <div className="yt-preview-meta">
                                    {item.upload_date || 'Gần đây'} · {Math.round(item.duration || 0)}s
                                  </div>
                                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                                    <span
                                      className={`yt-badge ${item.status === 'ready' ? 'yt-badge--all' : ''}`}
                                      style={{ fontSize: '0.67rem', padding: '1px 6px' }}
                                      title={item.route_reason || undefined}
                                    >
                                      {item.status === 'ready'
                                        ? 'Sẵn sàng'
                                        : item.status === 'skip_ad'
                                          ? 'Bỏ qua (QC/PR)'
                                          : 'Đã làm'}
                                    </span>
                                    {item.planned_channels.map((ch) => (
                                      <span
                                        key={ch}
                                        className="yt-badge yt-badge--blue"
                                        style={{ fontSize: '0.67rem', padding: '1px 6px' }}
                                        title={item.route_reason || undefined}
                                      >
                                        → @{ch}
                                      </span>
                                    ))}
                                  </div>
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
          </section>
        </>
      )}

      {/* TAB 2: PIPELINE CONTROLS & LIVE LOGS */}
      {activeTab === 'pipeline' && (
        <section className="yt-card">
          <div className="yt-card__head">
            <div>
              <h2 className="yt-card__title">
                <Terminal size={17} color="#dc2626" /> Điều khiển Đa Luồng YouTube Shorts
              </h2>
              <p className="yt-card__sub">
                Mỗi kênh YouTube chạy bằng 1 tiến trình độc lập song song — bật thêm hoặc dừng riêng từng nguồn bất kỳ lúc nào.
              </p>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
              <button
                type="button"
                className="btn btn-success"
                disabled={
                  selectedSourceIds.length === 0 ||
                  selectedIdleCount === 0 ||
                  (quickRunScope === 'custom' && quickRunChannels.length === 0)
                }
                onClick={() => void handleRunMultiSelected()}
              >
                <Play size={15} />
                {selectedIdleCount === 0
                  ? 'Các nguồn đã chọn đang chạy'
                  : selectedIdleCount > 1
                    ? `Chạy đa luồng ${selectedIdleCount} nguồn riêng biệt`
                    : `Chạy 1 luồng riêng`}
              </button>

              <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.8rem', fontWeight: 700, color: '#334155' }}>
                Lặp mỗi
                <input
                  type="number"
                  min={15}
                  max={720}
                  value={intervalMin}
                  onChange={(e) => setIntervalMin(Math.max(15, Number(e.target.value) || 60))}
                  className="form-input"
                  style={{ width: '74px', padding: '0.3rem 0.5rem' }}
                />
                phút
              </label>

              <button
                type="button"
                className="btn btn-primary"
                disabled={
                  selectedSourceIds.length === 0 ||
                  selectedIdleCount === 0 ||
                  (quickRunScope === 'custom' && quickRunChannels.length === 0)
                }
                onClick={() => void handleRunLoop()}
              >
                <RefreshCw size={15} /> Chạy lặp đa luồng
              </button>

              {isRunning && (
                <button type="button" className="btn btn-danger" onClick={() => void handleStop()}>
                  <Square size={14} /> Dừng tất cả ({runningCount || 1} luồng)
                </button>
              )}
            </div>
          </div>

          {/* Quick source selector, count & channel selector right on the Pipeline tab */}
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: '8px',
              padding: '10px 14px',
              borderRadius: '10px',
              background: '#f8fafc',
              border: '1px solid #e2e8f0',
              marginBottom: '12px',
            }}
          >
            {sources.length > 0 && (
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px' }}>
                <span style={{ fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
                  Nguồn YouTube chạy đa luồng ({selectedSourceIds.length}/{sources.length}):
                </span>
                <button
                  type="button"
                  className={`yt-choice-pill ${allSourcesSelected ? 'active' : ''}`}
                  onClick={handleToggleSelectAllSources}
                >
                  {allSourcesSelected ? 'Bỏ chọn hết' : `Chọn tất cả (${sources.length})`}
                </button>
                {sources.map((src) => {
                  const isSel = selectedSourceIds.includes(src.id);
                  const srcRunning = isSourceRunning(src);
                  return (
                    <button
                      key={src.id}
                      type="button"
                      className={`yt-src-chip ${isSel ? 'selected' : ''}`}
                      onClick={() => toggleSelectSource(src.id)}
                    >
                      {srcRunning && <span className="yt-live-dot" title="Đang chạy" />}
                      {isSel && <Check size={11} />} {src.name}
                    </button>
                  );
                })}
              </div>
            )}

            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px' }}>
              <span style={{ fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
                Cách chia số bài:
              </span>
              <button
                type="button"
                className={`yt-choice-pill ${limitMode === 'total' ? 'active' : ''}`}
                onClick={() => setLimitMode('total')}
              >
                Chia đều tổng
              </button>
              <button
                type="button"
                className={`yt-choice-pill ${limitMode === 'per_source' ? 'active' : ''}`}
                onClick={() => setLimitMode('per_source')}
              >
                Mỗi luồng riêng
              </button>
              <button
                type="button"
                className={`yt-choice-pill ${limitMode === 'source_default' ? 'active' : ''}`}
                onClick={() => setLimitMode('source_default')}
              >
                Theo từng thẻ
              </button>
              {limitMode !== 'source_default' && (
                <>
                  <input
                    type="number"
                    min={1}
                    max={200}
                    value={quickRunLimit}
                    onChange={(e) => setQuickRunLimit(Math.max(1, Math.min(200, Number(e.target.value) || 10)))}
                    className="form-input"
                    style={{ width: '80px', padding: '4px 8px', fontWeight: 800 }}
                  />
                  {BATCH_PRESETS.map((n) => (
                    <button
                      key={n}
                      type="button"
                      className={`yt-choice-pill ${quickRunLimit === n ? 'active' : ''}`}
                      onClick={() => setQuickRunLimit(n)}
                    >
                      {n} bài
                    </button>
                  ))}
                </>
              )}
              <span className="yt-multi-hint">
                {formatPerSourceShare(quickRunLimit, selectedSourceIds.length, limitMode)}
              </span>
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px' }}>
              <span style={{ fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
                Phân phối kênh lượt này:
              </span>
              <button
                type="button"
                className={`yt-choice-pill ${quickRunScope === 'source' ? 'active' : ''}`}
                onClick={() => setQuickRunScope('source')}
              >
                Theo cấu hình từng nguồn
              </button>
              <button
                type="button"
                className={`yt-choice-pill ${quickRunScope === 'all' ? 'active' : ''}`}
                onClick={() => setQuickRunScope('all')}
              >
                Trộn đều tất cả ({allChannels.length} kênh)
              </button>
              <button
                type="button"
                className={`yt-choice-pill ${quickRunScope === 'custom' ? 'active' : ''}`}
                onClick={() => setQuickRunScope('custom')}
              >
                Chọn riêng kênh
              </button>

              {quickRunScope === 'custom' &&
                allChannels.map((ch) => {
                  const sel = quickRunChannels.includes(ch);
                  return (
                    <button
                      key={ch}
                      type="button"
                      className={`yt-ch-chip ${sel ? 'selected' : ''}`}
                      onClick={() =>
                        setQuickRunChannels((prev) =>
                          prev.includes(ch) ? prev.filter((x) => x !== ch) : [...prev, ch],
                        )
                      }
                    >
                      {sel && <Check size={11} />} @{ch}
                    </button>
                  );
                })}
            </div>
          </div>

          {/* Per-stream live monitor tabs (filter logs by individual source worker + stop per source) */}
          {workers.length > 0 && (
            <div className="yt-stream-bar" role="tablist" aria-label="Chọn luồng xem log">
              <button
                type="button"
                role="tab"
                aria-selected={activeLogSourceId === 'ALL'}
                className={`yt-stream-pill ${activeLogSourceId === 'ALL' ? 'active' : ''}`}
                onClick={() => setActiveLogSourceId('ALL')}
              >
                Tất cả luồng gộp ({workers.length})
              </button>

              {workers.map((w) => {
                const isActiveTab = activeLogSourceId === w.source_id;
                return (
                  <div
                    key={w.source_id}
                    className={`yt-stream-pill ${w.is_running ? 'yt-stream-pill--running' : ''} ${isActiveTab ? 'active' : ''}`}
                    role="tab"
                    tabIndex={0}
                    aria-selected={isActiveTab}
                    onClick={() => setActiveLogSourceId(w.source_id)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        setActiveLogSourceId(w.source_id);
                      }
                    }}
                  >
                    {w.is_running ? <span className="yt-live-dot" /> : <CheckCircle2 size={12} />}
                    <span>
                      {w.source_name}
                      {w.limit ? ` (${w.limit} bài)` : ''}
                    </span>
                    {w.is_running && (
                      <button
                        type="button"
                        className="yt-stream-stop-btn"
                        aria-label={`Dừng luồng ${w.source_name}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleStop(w.source_id, w.source_name);
                        }}
                      >
                        <Square size={9} /> Dừng
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          <div className="yt-log-box" role="log" aria-live="polite">
            {(() => {
              const displayedLogs =
                activeLogSourceId === 'ALL'
                  ? logs
                  : workerBySourceId.get(activeLogSourceId)?.logs || [];
              return displayedLogs.length > 0
                ? displayedLogs.join('\n')
                : '[Hệ thống] Chưa có log cho luồng YouTube Shorts này.';
            })()}
          </div>
        </section>
      )}

      {/* TAB 3: HISTORY */}
      {activeTab === 'history' && (
        <section className="yt-card">
          <div className="yt-card__head">
            <div>
              <h2 className="yt-card__title">
                <History size={17} color="#0f172a" /> Lịch sử YouTube Shorts đã tải &amp; dựng ({history.length})
              </h2>
            </div>
            <button type="button" className="btn btn-ghost" onClick={() => void fetchHistory()}>
              <RefreshCw size={15} /> Làm mới
            </button>
          </div>

          {loadingHistory ? (
            <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>Đang tải lịch sử...</div>
          ) : history.length === 0 ? (
            <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>
              Chưa có video YouTube Shorts nào được dựng.
            </div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table className="yt-history-table">
                <thead>
                  <tr>
                    <th>Video YouTube Short</th>
                    <th>Nguồn</th>
                    <th>Ngày đăng YT</th>
                    <th>Kênh đích</th>
                    <th>Trạng thái</th>
                    <th>Google Drive</th>
                  </tr>
                </thead>
                <tbody>
                  {history.map((row, idx) => (
                    <tr key={`${row.video_id}-${row.target_channel}-${idx}`}>
                      <td>
                        <a
                          href={row.url}
                          target="_blank"
                          rel="noreferrer"
                          style={{ fontWeight: 700, color: '#0f172a', textDecoration: 'none' }}
                        >
                          {row.title || row.video_id}
                        </a>
                      </td>
                      <td>{row.source_name}</td>
                      <td>{row.upload_date || '—'}</td>
                      <td>
                        <span className="yt-badge yt-badge--blue">@{row.target_channel}</span>
                      </td>
                      <td>
                        <span
                          className={`yt-badge ${
                            row.status === 'done'
                              ? 'yt-badge--all'
                              : row.status === 'failed'
                                ? 'yt-badge--red'
                                : ''
                          }`}
                        >
                          {row.status}
                        </span>
                      </td>
                      <td>
                        {row.drive_link ? (
                          <a
                            href={row.drive_link}
                            target="_blank"
                            rel="noreferrer"
                            style={{ color: '#2563eb', fontWeight: 700 }}
                          >
                            Mở Drive <ExternalLink size={11} />
                          </a>
                        ) : (
                          '—'
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
