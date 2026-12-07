import { useEffect, useRef, useState } from 'react';
import { articleApi } from '../../api/articleApi';
import { channelsApi } from '../../api/channelsApi';
import { useAuth } from '../../context/AuthContext';
import {
  DEFAULT_ARTICLE_CONFIG,
  normalizeContentProfile,
  type ArticleConfig,
  type ArticleLibrary,
  type ArticleTabId,
} from './types';

export function useArticleController() {
  const { isAdmin, user } = useAuth();
  const [activeTab, setActiveTab] = useState<ArticleTabId>('pipeline');
  const [isRunning, setIsRunning] = useState(false);
  const [logs, setLogs] = useState<string[]>(['[Hệ thống] Sẵn sàng khởi động Tool Tin Tức...']);
  const terminalRef = useRef<HTMLDivElement>(null);

  const [promptContent, setPromptContent] = useState('');
  const [processedLinks, setProcessedLinks] = useState<any[]>([]);
  const [processedCount, setProcessedCount] = useState(0);
  const [processedSearch, setProcessedSearch] = useState('');
  const [processedLoading, setProcessedLoading] = useState(false);
  const [processedDuplicates, setProcessedDuplicates] = useState<any[]>([]);

  const [sources, setSources] = useState<any[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState<boolean>(true);
  const [uniqueChannels, setUniqueChannels] = useState<string[]>([]);
  const [newSource, setNewSource] = useState({ id_tiktok: '-- Chọn kênh --', category_url: '' });

  const [selectedChannel, setSelectedChannel] = useState('-- Chọn kênh --');
  const [config, setConfig] = useState<ArticleConfig>(DEFAULT_ARTICLE_CONFIG);
  const [library, setLibrary] = useState<ArticleLibrary>({ frames: [], logos: [] });
  const [aiProvider, setAiProvider] = useState<string>('chatgpt');

  useEffect(() => {
    if (!isAdmin) return;
    articleApi
      .getAiProvider()
      .then((data) => {
        if (data.provider) setAiProvider(data.provider);
      })
      .catch(() => {});
  }, [isAdmin]);

  const handleSetAiProvider = (provider: string) => {
    if (!isAdmin) return;
    setAiProvider(provider);
    articleApi.setAiProvider(provider).catch(() => {});
  };

  const handleOpenGeminiChrome = () => {
    if (!isAdmin) return;
    articleApi.openGeminiChrome().catch(() => {});
  };

  const fetchSources = (retryCount = 0) => {
    setSourcesLoading(true);
    const ownedIds = (user?.owned_channels || []).filter(Boolean);
    const defaultAdminChannels = isAdmin ? ['Adsupnews'] : [];

    // Fetch article sources directly so channels/sources render immediately without waiting on getRegistered()
    articleApi
      .getSources()
      .then((data) => {
        if (Array.isArray(data)) {
          setSources(data);
          setUniqueChannels((prev) =>
            Array.from(
              new Set([
                ...defaultAdminChannels,
                ...ownedIds,
                ...prev,
                ...data.map((item: any) => String(item.id_tiktok || '').trim()).filter(Boolean),
              ]),
            ),
          );
          setSourcesLoading(false);
        } else if (retryCount < 1) {
          window.setTimeout(() => fetchSources(retryCount + 1), 800);
        } else {
          setUniqueChannels((prev) =>
            Array.from(new Set([...defaultAdminChannels, ...ownedIds, ...prev])),
          );
          setSourcesLoading(false);
        }
      })
      .catch(() => {
        if (retryCount < 1) {
          window.setTimeout(() => fetchSources(retryCount + 1), 800);
        } else {
          setUniqueChannels((prev) =>
            Array.from(new Set([...defaultAdminChannels, ...ownedIds, ...prev])),
          );
          setSourcesLoading(false);
        }
      });

    // Also merge registered channels asynchronously in background
    channelsApi
      .getRegistered()
      .then((regData) => {
        const registeredIds = (regData?.items || [])
          .map((item: any) => String(item.channel_id || '').trim())
          .filter(Boolean);
        if (registeredIds.length > 0 || defaultAdminChannels.length > 0 || ownedIds.length > 0) {
          setUniqueChannels((prev) =>
            Array.from(new Set([...defaultAdminChannels, ...ownedIds, ...prev, ...registeredIds])),
          );
        }
      })
      .catch(() => {});

    articleApi
      .getLibrary()
      .then((data) => {
        if (!data.error) setLibrary({ frames: data.frames || [], logos: data.logos || [] });
      })
      .catch(console.error);
  };

  useEffect(() => {
    fetchSources();
  }, [isAdmin, user?.username]);

  const handleChannelChange = (channel: string) => {
    setSelectedChannel(channel);
    if (channel !== '-- Chọn kênh --') {
      articleApi
        .getConfig(channel)
        .then((data) => {
          setConfig((prev) => ({
            ...prev,
            ...data,
            content_profile: normalizeContentProfile(data.content_profile),
          }));
        })
        .catch(console.error);
    }
  };

  const handleConfigUpdate = (updates: Record<string, any>) => {
    setConfig((prev) => ({ ...prev, ...updates }));
  };

  const handleProfileUpdate = (key: string, value: string) => {
    setConfig((prev) => ({
      ...prev,
      content_profile: {
        ...normalizeContentProfile(prev.content_profile),
        [key]: value,
      },
    }));
  };

  const handleSaveConfig = async () => {
    if (selectedChannel === '-- Chọn kênh --') return;
    try {
      const { ok, status, data: result } = await articleApi.saveConfig(selectedChannel, config);
      if (!ok || result.status !== 'success') {
        throw new Error(result.detail || result.error || `HTTP ${status}`);
      }
      alert(`✅ Đã lưu cấu hình kênh ${selectedChannel} thành công!`);
    } catch (err: any) {
      alert(`❌ Lưu cấu hình thất bại: ${err?.message || 'Lỗi kết nối server'}`);
    }
  };

  const handleOpenChrome = (channel: string) => {
    if (!channel || channel === '-- Chọn kênh để đăng nhập ChatGPT --') return;
    articleApi
      .openChrome(channel)
      .then(({ ok, status, data }) => {
        if (!ok || data.status === 'error') {
          throw new Error(data.error || `Không mở được Chrome (HTTP ${status})`);
        }
        alert(`✅ Đã gửi lệnh mở Chrome Article cho kênh ${channel}.`);
      })
      .catch((error: any) => {
        alert(`❌ ${error.message}`);
      });
  };

  const handleImportArticleCookies = (channel: string, rawCookies: string) => {
    if (!channel || channel === '-- Chọn kênh để đăng nhập ChatGPT --') {
      alert('⚠️ Vui lòng chọn kênh ở ô phía trên trước khi nạp Cookie!');
      return;
    }
    const clean = rawCookies.trim();
    if (!clean) {
      alert('⚠️ Vui lòng dán nội dung Cookie (JSON từ Cookie-Editor / J2Team hoặc chuỗi cookie) vào ô!');
      return;
    }
    articleApi
      .importCookies(channel, clean)
      .then(({ ok, status, data }) => {
        if (!ok || data.status === 'error') {
          throw new Error(data.error || `Không nạp được Cookie (HTTP ${status})`);
        }
        alert(`✅ Đã nạp thành công ${data.added}/${data.total} cookie vào profile ChatGPT của kênh ${channel}!`);
      })
      .catch((error: any) => {
        alert(`❌ ${error.message}`);
      });
  };

  const fetchArticleLogs = () => {
    articleApi
      .getLogs()
      .then((data) => {
        if (data.logs) setLogs(data.logs);
        if (data.is_running !== undefined) setIsRunning(data.is_running);
      })
      .catch(() => {});
  };

  useEffect(() => {
    fetchArticleLogs();
  }, []);

  useEffect(() => {
    if (!isRunning) return;
    const interval = setInterval(fetchArticleLogs, 1000);
    return () => clearInterval(interval);
  }, [isRunning]);

  useEffect(() => {
    if (terminalRef.current) {
      terminalRef.current.scrollTop = terminalRef.current.scrollHeight;
    }
  }, [logs]);

  const handleStart = () => {
    setIsRunning(true);
    articleApi.start().catch(() => {});
  };

  const handleStop = () => {
    setIsRunning(false);
    articleApi.stop().catch(() => {});
  };

  const handleStartOnce = () => {
    setIsRunning(true);
    articleApi.startOnce().catch(() => {});
  };

  const handleAddSource = () => {
    if (newSource.id_tiktok === '-- Chọn kênh --' || !newSource.category_url) return;
    articleApi
      .addSource({
        id_tiktok: newSource.id_tiktok,
        category_url: newSource.category_url,
        video_limit: 3,
        video_style: 'Chữ chạy Full màn hình',
        is_active: true,
      })
      .then(() => {
        setNewSource({ id_tiktok: '-- Chọn kênh --', category_url: '' });
        fetchSources();
      })
      .catch(console.error);
  };

  const handleDeleteSource = (id: number) => {
    articleApi.deleteSource(id).then(() => fetchSources()).catch(console.error);
  };

  const handleToggleSourceActive = (id: number, currentStatus: boolean) => {
    articleApi
      .updateSource(id, { is_active: !currentStatus })
      .then(() => fetchSources())
      .catch(console.error);
  };

  const handleToggleSourceHideChrome = (id: number, currentStatus: boolean) => {
    articleApi
      .updateSource(id, { hide_chrome: !currentStatus })
      .then(() => fetchSources())
      .catch(console.error);
  };

  const fetchProcessedLinks = (query = processedSearch) => {
    setProcessedLoading(true);
    articleApi
      .getProcessedLinks(query, 300)
      .then((data) => {
        if (data.error) {
          console.error(data.error);
          setProcessedLinks([]);
          setProcessedCount(0);
          setProcessedDuplicates([]);
          return;
        }
        setProcessedLinks(data.items || []);
        setProcessedCount(data.count || 0);
        setProcessedDuplicates(data.duplicates || []);
      })
      .catch(console.error)
      .finally(() => setProcessedLoading(false));
  };

  useEffect(() => {
    if (activeTab === 'history') {
      fetchProcessedLinks();
    }
    if (activeTab === 'prompt' && isAdmin) {
      articleApi
        .getPrompt()
        .then((data) => {
          if (data.content !== undefined) setPromptContent(data.content);
        })
        .catch(console.error);
    }
  }, [activeTab, isAdmin]);

  const handleSavePrompt = () => {
    articleApi
      .savePrompt(promptContent)
      .then((data) => {
        if (data.status === 'success') alert('✅ Đã lưu Prompt thành công!');
        else alert('Lỗi: ' + data.error);
      })
      .catch((err) => alert('Lỗi: ' + err));
  };

  const contentProfile = normalizeContentProfile(config.content_profile);

  return {
    activeTab,
    setActiveTab,
    isRunning,
    logs,
    terminalRef,
    promptContent,
    setPromptContent,
    processedLinks,
    processedCount,
    processedSearch,
    setProcessedSearch,
    processedLoading,
    processedDuplicates,
    sources,
    sourcesLoading,
    uniqueChannels,
    newSource,
    setNewSource,
    selectedChannel,
    config,
    contentProfile,
    library,
    aiProvider,
    handleSetAiProvider,
    handleOpenGeminiChrome,
    fetchSources,
    handleChannelChange,
    handleConfigUpdate,
    handleProfileUpdate,
    handleSaveConfig,
    handleOpenChrome,
    handleImportArticleCookies,
    handleStart,
    handleStop,
    handleStartOnce,
    handleAddSource,
    handleDeleteSource,
    handleToggleSourceActive,
    handleToggleSourceHideChrome,
    fetchProcessedLinks,
    handleSavePrompt,
  };
}
