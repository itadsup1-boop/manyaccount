import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { newsVideosApi } from '../../api/newsVideosApi';
import {
  DEFAULT_CFG,
  DEFAULT_SOURCES,
  type CategoryOption,
  type HistoryItem,
  type NewsSourceOption,
  type NewsVideosStatus,
  type PreviewItem,
  type VneGoConfig,
} from './types';

export function useNewsVideosController() {
  const location = useLocation();
  const [activeTab, setActiveTab] = useState<'pipeline' | 'config' | 'history'>('pipeline');
  const [config, setConfig] = useState<VneGoConfig>(DEFAULT_CFG);
  const [allSources, setAllSources] = useState<NewsSourceOption[]>(DEFAULT_SOURCES);
  const [allCategories, setAllCategories] = useState<CategoryOption[]>([]);
  const [allChannels, setAllChannels] = useState<string[]>(DEFAULT_CFG.enabled_channels);
  const [status, setStatus] = useState<NewsVideosStatus>({
    is_running: false,
    pid: null,
    logs: [],
  });
  const [previewItems, setPreviewItems] = useState<PreviewItem[]>([]);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [historyItems, setHistoryItems] = useState<HistoryItem[]>([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const tab = new URLSearchParams(location.search).get('tab');
    if (tab === 'config' || tab === 'history' || tab === 'pipeline') {
      setActiveTab(tab);
    }
  }, [location.search]);

  const fetchConfig = async () => {
    try {
      const { data } = await newsVideosApi.getConfig();
      if (data.config) {
        setConfig({
          ...DEFAULT_CFG,
          ...data.config,
          enabled_sources:
            Array.isArray(data.config.enabled_sources) && data.config.enabled_sources.length
              ? data.config.enabled_sources
              : DEFAULT_CFG.enabled_sources,
        });
      }
      if (data.all_sources) setAllSources(data.all_sources);
      if (data.all_categories) setAllCategories(data.all_categories);
      if (data.all_channels) setAllChannels(data.all_channels);
    } catch (err) {
      console.error(err);
    }
  };

  const fetchStatus = async () => {
    try {
      const { data } = await newsVideosApi.getStatus();
      setStatus({
        is_running: Boolean(data.is_running),
        pid: data.pid ?? null,
        logs: Array.isArray(data.logs) ? data.logs : [],
      });
    } catch (err) {
      console.error(err);
    }
  };

  const fetchHistory = async () => {
    try {
      const { data } = await newsVideosApi.getHistory(100);
      setHistoryItems(Array.isArray(data.items) ? data.items : []);
    } catch (err) {
      console.error(err);
    }
  };

  useEffect(() => {
    fetchConfig();
    fetchStatus();
    fetchHistory();
    const timer = setInterval(() => {
      fetchStatus();
    }, 3000);
    return () => clearInterval(timer);
  }, []);

  const handleSaveConfig = async () => {
    setSaving(true);
    try {
      const { ok, data } = await newsVideosApi.saveConfig(config);
      if (ok && data.status === 'success') {
        setConfig(data.config);
        alert('✅ Đã lưu cấu hình Video Của Nhà Báo thành công!');
      } else {
        alert('❌ Lỗi lưu cấu hình: ' + (data.detail || 'Không rõ lỗi'));
      }
    } catch (err) {
      alert('❌ Lỗi kết nối: ' + String(err));
    } finally {
      setSaving(false);
    }
  };

  const handlePreview = async () => {
    setPreviewLoading(true);
    try {
      const { ok, data } = await newsVideosApi.preview();
      if (ok && data.status === 'success') {
        setPreviewItems(data.items || []);
      } else {
        alert('❌ Lỗi quét thử VNE-GO: ' + (data.detail || 'Không rõ lỗi'));
      }
    } catch (err) {
      alert('❌ Lỗi kết nối khi quét thử: ' + String(err));
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleStart = async (loopMode: boolean) => {
    const { data } = await newsVideosApi.start(loopMode);
    if (data.status === 'error') {
      alert(data.message);
    }
    fetchStatus();
  };

  const handleStop = async () => {
    await newsVideosApi.stop();
    fetchStatus();
  };

  const toggleSource = (sourceId: string) => {
    setConfig((prev) => {
      const curr = prev.enabled_sources || [];
      const exists = curr.includes(sourceId);
      const next = exists ? curr.filter((s) => s !== sourceId) : [...curr, sourceId];
      return { ...prev, enabled_sources: next.length ? next : curr };
    });
  };

  const quickToggleSourceAndSave = async (sourceId: string) => {
    const curr = config.enabled_sources || [];
    const exists = curr.includes(sourceId);
    const next = exists ? curr.filter((s) => s !== sourceId) : [...curr, sourceId];
    if (!next.length) return;
    const nextCfg = { ...config, enabled_sources: next };
    setConfig(nextCfg);
    try {
      const { ok, data } = await newsVideosApi.saveConfig(nextCfg);
      if (ok && data.config) setConfig(data.config);
    } catch (err) {
      console.error(err);
    }
  };

  const toggleCategory = (slug: string) => {
    setConfig((prev) => {
      const exists = prev.enabled_categories.includes(slug);
      const next = exists
        ? prev.enabled_categories.filter((s) => s !== slug)
        : [...prev.enabled_categories, slug];
      return { ...prev, enabled_categories: next.length ? next : prev.enabled_categories };
    });
  };

  const toggleChannel = (ch: string) => {
    setConfig((prev) => {
      const exists = prev.enabled_channels.includes(ch);
      const next = exists
        ? prev.enabled_channels.filter((c) => c !== ch)
        : [...prev.enabled_channels, ch];
      return { ...prev, enabled_channels: next.length ? next : prev.enabled_channels };
    });
  };

  return {
    activeTab,
    setActiveTab,
    config,
    setConfig,
    allSources,
    allCategories,
    allChannels,
    status,
    previewItems,
    previewLoading,
    historyItems,
    saving,
    fetchStatus,
    fetchHistory,
    handleSaveConfig,
    handlePreview,
    handleStart,
    handleStop,
    toggleSource,
    quickToggleSourceAndSave,
    toggleCategory,
    toggleChannel,
  };
}
