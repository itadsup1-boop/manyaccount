import { useCallback, useEffect, useRef, useState } from 'react';
import { channelsApi } from '../../api/channelsApi';
import { facebookApi } from '../../api/facebookApi';
import { useAuth } from '../../context/AuthContext';
import {
  FACEBOOK_DEFAULT_CHANNEL_ID,
  FACEBOOK_PRESET_CHANNELS,
  getFacebookChannelId,
  type FacebookNewSourceForm,
  type FacebookPageRow,
  type FacebookTab,
  type PipelineStatus,
} from './types';
import { useFacebookChannelConfig } from './useFacebookChannelConfig';
import { useFacebookViaAuth } from './useFacebookViaAuth';

export function useFacebookController() {
  const { isAdmin, user } = useAuth();
  const [activeTab, setActiveTab] = useState<FacebookTab>('pipeline');
  const pageLogRef = useRef<HTMLDivElement>(null);
  const groupLogRef = useRef<HTMLDivElement>(null);

  const [pageStatus, setPageStatus] = useState<PipelineStatus>({
    is_running: false,
    logs: ['[Hệ thống] Sẵn sàng khởi động Tool Facebook Page...'],
  });
  const [groupStatus, setGroupStatus] = useState<PipelineStatus>({
    is_running: false,
    logs: ['[Hệ thống] Sẵn sàng khởi động Tool Facebook Group...'],
  });

  const [sources, setSources] = useState<any[]>([]);
  const [groupSources, setGroupSources] = useState<any[]>([]);
  const [promptContent, setPromptContent] = useState('');
  const [editingSourceId, setEditingSourceId] = useState<number | null>(null);
  const [newSource, setNewSource] = useState<FacebookNewSourceForm>({
    id_tiktok: isAdmin ? FACEBOOK_DEFAULT_CHANNEL_ID : (user?.owned_channels?.[0] || ''),
    source_name: '',
    source_url: '',
    max_video_age_hours: 48,
    delogo: '',
    hide_chrome: false,
  });
  const [selectedPageChannels, setSelectedPageChannels] = useState<string[]>(
    isAdmin ? [FACEBOOK_DEFAULT_CHANNEL_ID] : (user?.owned_channels?.[0] ? [user.owned_channels[0]] : []),
  );
  const [runPageChannels, setRunPageChannels] = useState<string[]>(
    isAdmin ? [...FACEBOOK_PRESET_CHANNELS] : [...(user?.owned_channels || [])],
  );
  const [runGroupChannels, setRunGroupChannels] = useState<string[]>(
    isAdmin ? [...FACEBOOK_PRESET_CHANNELS] : [...(user?.owned_channels || [])],
  );
  const [pageRows, setPageRows] = useState<FacebookPageRow[]>([{ source_name: '', source_url: '' }]);
  const [pageFilterChannel, setPageFilterChannel] = useState<string>('ALL');
  const [articleChannels, setArticleChannels] = useState<string[]>([]);

  const viaAuth = useFacebookViaAuth();
  const chanCfg = useFacebookChannelConfig();
  const { fetchFacebookAuth } = viaAuth;
  const { fetchVoiceConfig, handleChannelSelect, selectedChannel } = chanCfg;

  const uniqueChannels = Array.from(
    new Set([
      ...(isAdmin ? FACEBOOK_PRESET_CHANNELS : []),
      ...(user?.owned_channels || []).filter(Boolean),
      ...articleChannels.filter(Boolean),
      ...sources.map((source: any) => getFacebookChannelId(source)).filter(Boolean),
      ...groupSources.map((source: any) => getFacebookChannelId(source)).filter(Boolean),
    ]),
  ) as string[];

  const fetchSources = useCallback(() => {
    facebookApi
      .getSources()
      .then((data) => {
        if (!data.error) {
          setSources(data);
          const channels = Array.from(
            new Set([
              ...(isAdmin ? [FACEBOOK_DEFAULT_CHANNEL_ID] : []),
              ...(user?.owned_channels || []).filter(Boolean),
              ...data.map((source: any) => getFacebookChannelId(source)).filter(Boolean),
            ]),
          ) as string[];
          if (!selectedChannel && channels.length === 1) {
            handleChannelSelect(channels[0]);
          }
        }
      })
      .catch(console.error);
  }, [handleChannelSelect, isAdmin, selectedChannel, user?.owned_channels]);

  const fetchGroupSources = useCallback(() => {
    facebookApi
      .getGroupSources()
      .then((data) => {
        if (!data.error) setGroupSources(data);
      })
      .catch(console.error);
  }, []);

  useEffect(() => {
    fetchSources();
    fetchGroupSources();
    fetchVoiceConfig();
    fetchFacebookAuth();

    Promise.all([
      facebookApi.getArticleSources().catch(() => []),
      channelsApi.getRegistered().catch(() => ({ items: [] })),
    ])
      .then(([data, regData]) => {
        const fromArticle = Array.isArray(data)
          ? data.map((item: any) => String(item.id_tiktok || '').trim()).filter(Boolean)
          : [];
        const fromRegistered = (regData?.items || [])
          .map((item: any) => String(item.channel_id || '').trim())
          .filter(Boolean);
        setArticleChannels(Array.from(new Set([...fromRegistered, ...fromArticle])) as string[]);
      })
      .catch(() => {});

    if (isAdmin) {
      facebookApi
        .getPrompt()
        .then((data) => {
          if (data.content !== undefined) setPromptContent(data.content);
        })
        .catch(() => {});
    }

    const interval = setInterval(() => {
      facebookApi
        .getLogs()
        .then((data) => {
          if (data.page) {
            setPageStatus({
              is_running: !!data.page.is_running,
              logs: data.page.logs || ['[Hệ thống] Sẵn sàng khởi động Tool Facebook Page...'],
            });
          }
          if (data.group) {
            setGroupStatus({
              is_running: !!data.group.is_running,
              logs: data.group.logs || ['[Hệ thống] Sẵn sàng khởi động Tool Facebook Group...'],
            });
          }
        })
        .catch(() => {});
      fetchFacebookAuth();
    }, 1000);
    return () => clearInterval(interval);
  }, [fetchFacebookAuth, fetchGroupSources, fetchSources, fetchVoiceConfig, isAdmin]);

  useEffect(() => {
    if (pageLogRef.current) pageLogRef.current.scrollTop = pageLogRef.current.scrollHeight;
  }, [pageStatus.logs]);

  useEffect(() => {
    if (groupLogRef.current) groupLogRef.current.scrollTop = groupLogRef.current.scrollHeight;
  }, [groupStatus.logs]);

  const handleSavePrompt = () => {
    facebookApi
      .savePrompt(promptContent)
      .then((data) => {
        if (data.status === 'success') alert('Đã lưu cấu hình Prompt thành công!');
        else alert('Lỗi: ' + data.error);
      })
      .catch((err) => alert('Lỗi: ' + err));
  };

  const togglePageTargetChannel = (channelId: string) => {
    setSelectedPageChannels((prev) =>
      prev.includes(channelId) ? prev.filter((c) => c !== channelId) : [...prev, channelId],
    );
  };

  const updatePageRow = (index: number, field: 'source_name' | 'source_url', value: string) => {
    setPageRows((prev) => prev.map((row, idx) => (idx === index ? { ...row, [field]: value } : row)));
  };

  const addPageRow = () => setPageRows((prev) => [...prev, { source_name: '', source_url: '' }]);
  const removePageRow = (index: number) =>
    setPageRows((prev) => (prev.length <= 1 ? [{ source_name: '', source_url: '' }] : prev.filter((_, idx) => idx !== index)));

  const cancelEditSource = () => {
    setEditingSourceId(null);
    setPageRows([{ source_name: '', source_url: '' }]);
    setNewSource({
      id_tiktok: FACEBOOK_DEFAULT_CHANNEL_ID,
      source_name: '',
      source_url: '',
      max_video_age_hours: 48,
      delogo: '',
      hide_chrome: false,
    });
  };

  const handleEditSource = (source: any) => {
    setEditingSourceId(source.id);
    setNewSource({
      id_tiktok: getFacebookChannelId(source),
      source_name: source.source_name || '',
      source_url: source.source_url || '',
      max_video_age_hours: source.max_video_age_hours ?? 48,
      delogo: source.delogo || '',
      hide_chrome: !!source.hide_chrome,
    });
  };

  const handleAddSource = () => {
    if (editingSourceId) {
      const payload = {
        ...newSource,
        id_tiktok: String(newSource.id_tiktok || '').trim() || FACEBOOK_DEFAULT_CHANNEL_ID,
      };
      if (!payload.id_tiktok || !payload.source_name || !payload.source_url) return;
      facebookApi
        .updateSource(editingSourceId, payload)
        .then(({ ok, data }) => {
          if (!ok) throw new Error(data.detail || 'Dữ liệu nguồn không hợp lệ');
          if (data.status === 'success') {
            cancelEditSource();
            fetchSources();
          } else {
            alert('Lỗi: ' + data.error);
          }
        })
        .catch((error: any) => alert('Lỗi: ' + error.message));
      return;
    }

    const targetChannels = selectedPageChannels.map((c) => c.trim()).filter(Boolean);
    if (targetChannels.length === 0) {
      alert('Hãy chọn ít nhất 1 kênh đích!');
      return;
    }
    const validRows = pageRows
      .map((row, idx) => {
        const url = row.source_url.trim();
        let name = row.source_name.trim();
        if (!name && url) {
          const groupMatch = url.match(/(?:facebook\.com|fb\.com)\/groups\/([^/?#]+)/i);
          const pageMatch = url.match(/(?:facebook\.com|fb\.com)\/([^/?#]+)/i);
          name = (groupMatch && groupMatch[1]) || (pageMatch && pageMatch[1]) || `Nguồn #${idx + 1}`;
        }
        return { source_name: name, source_url: url };
      })
      .filter((row) => row.source_url.length > 0);

    if (validRows.length === 0) {
      alert('Hãy nhập ít nhất 1 URL Facebook Page hoặc Group!');
      return;
    }

    const itemsPayload = targetChannels.flatMap((ch) =>
      validRows.map((row) => ({
        id_tiktok: ch,
        source_name: row.source_name,
        source_url: row.source_url,
        max_video_age_hours: newSource.max_video_age_hours,
        delogo: newSource.delogo,
        hide_chrome: newSource.hide_chrome,
      })),
    );

    facebookApi
      .addSourcesBatch(itemsPayload)
      .then(({ ok, data }) => {
        if (!ok) throw new Error(data.detail || 'Dữ liệu nguồn không hợp lệ');
        if (data.status === 'success') {
          cancelEditSource();
          fetchSources();
          fetchGroupSources();
          if (data.group_count > 0 && data.page_count > 0) {
            alert(`✅ Đã tự động nhận diện và lưu: ${data.page_count} nguồn Page + ${data.group_count} nguồn Group!`);
          } else if (data.group_count > 0 && !data.page_count) {
            alert(`✅ Tự động nhận diện link Nhóm (Group): Đã chuyển và lưu ${data.group_count} nguồn vào mục Nguồn Group!`);
          }
        } else {
          alert('Lỗi: ' + data.error);
        }
      })
      .catch((error: any) => alert('Lỗi: ' + error.message));
  };

  const handleDeleteSource = (id: number) => {
    facebookApi.deleteSource(id).then(() => fetchSources()).catch(console.error);
  };

  const toggleRunChannel = (scope: 'page' | 'group', channelId: string) => {
    if (scope === 'page') {
      setRunPageChannels((prev) =>
        prev.includes(channelId) ? prev.filter((c) => c !== channelId) : [...prev, channelId],
      );
    } else {
      setRunGroupChannels((prev) =>
        prev.includes(channelId) ? prev.filter((c) => c !== channelId) : [...prev, channelId],
      );
    }
  };

  const handleStart = (sourceScope: 'page' | 'group') => {
    const selected = sourceScope === 'page' ? runPageChannels : runGroupChannels;
    if (selected.length === 0) {
      alert('⚠️ Vui lòng tích chọn ít nhất 1 kênh để cào dữ liệu trước khi ấn chạy!');
      return;
    }
    if (sourceScope === 'page') setPageStatus((prev) => ({ ...prev, is_running: true }));
    else setGroupStatus((prev) => ({ ...prev, is_running: true }));
    facebookApi.startPipeline(sourceScope, selected).catch(() => {});
  };

  const handleStop = (sourceScope: 'page' | 'group' | 'all' = 'all') => {
    if (sourceScope === 'page') setPageStatus((prev) => ({ ...prev, is_running: false }));
    else if (sourceScope === 'group') setGroupStatus((prev) => ({ ...prev, is_running: false }));
    else {
      setPageStatus((prev) => ({ ...prev, is_running: false }));
      setGroupStatus((prev) => ({ ...prev, is_running: false }));
    }
    facebookApi.stopPipeline(sourceScope).catch(() => {});
  };

  const handleStartOnce = (sourceScope: 'page' | 'group') => {
    const selected = sourceScope === 'page' ? runPageChannels : runGroupChannels;
    if (selected.length === 0) {
      alert('⚠️ Vui lòng tích chọn ít nhất 1 kênh để cào dữ liệu trước khi ấn chạy!');
      return;
    }
    if (sourceScope === 'page') setPageStatus((prev) => ({ ...prev, is_running: true }));
    else setGroupStatus((prev) => ({ ...prev, is_running: true }));
    facebookApi.startPipelineOnce(sourceScope, selected).catch(() => {});
  };

  return {
    activeTab,
    setActiveTab,
    pageLogRef,
    groupLogRef,
    pageStatus,
    groupStatus,
    sources,
    groupSources,
    promptContent,
    setPromptContent,
    editingSourceId,
    newSource,
    setNewSource,
    selectedPageChannels,
    runPageChannels,
    setRunPageChannels,
    runGroupChannels,
    setRunGroupChannels,
    pageRows,
    pageFilterChannel,
    setPageFilterChannel,
    uniqueChannels,
    fetchSources,
    fetchGroupSources,
    handleSavePrompt,
    togglePageTargetChannel,
    updatePageRow,
    addPageRow,
    removePageRow,
    handleAddSource,
    handleEditSource,
    cancelEditSource,
    handleDeleteSource,
    toggleRunChannel,
    handleStart,
    handleStop,
    handleStartOnce,
    ...viaAuth,
    ...chanCfg,
  };
}
