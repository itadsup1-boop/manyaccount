import { useEffect, useRef, useState } from 'react';
import { facebookApi } from '../../api/facebookApi';
import { channelsApi } from '../../api/channelsApi';
import {
  DEFAULT_FACEBOOK_CONTENT_PROFILE,
  FACEBOOK_DEFAULT_CHANNEL_ID,
  FACEBOOK_PRESET_CHANNELS,
  getFacebookChannelId,
  normalizeFacebookContentProfile,
  type FacebookNewSourceForm,
  type FacebookPageRow,
  type FacebookTab,
  type PipelineStatus,
} from './types';

export function useFacebookController() {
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
  const [voiceConfig, setVoiceConfig] = useState<Record<string, string>>({
    'Tích cực': '',
    'Trung tính': '',
    'Cảnh báo': '',
    'Đồng cảm': '',
  });
  const [facebookAuth, setFacebookAuth] = useState<any>({
    logged_in: false,
    login_running: false,
    channel_vias: {},
  });
  const [selectedViaChannel, setSelectedViaChannel] = useState<string>('');
  const selectedViaChannelRef = useRef<string>('');
  const [showViaCookieBox, setShowViaCookieBox] = useState<boolean>(false);
  const [viaCookieText, setViaCookieText] = useState<string>('');
  const [editingSourceId, setEditingSourceId] = useState<number | null>(null);
  const [aiProvider, setAiProvider] = useState<string>('chatgpt');

  const [newSource, setNewSource] = useState<FacebookNewSourceForm>({
    id_tiktok: FACEBOOK_DEFAULT_CHANNEL_ID,
    source_name: '',
    source_url: '',
    max_video_age_hours: 48,
    delogo: '',
    hide_chrome: false,
  });
  const [selectedPageChannels, setSelectedPageChannels] = useState<string[]>([
    FACEBOOK_DEFAULT_CHANNEL_ID,
  ]);
  const [runPageChannels, setRunPageChannels] = useState<string[]>([...FACEBOOK_PRESET_CHANNELS]);
  const [runGroupChannels, setRunGroupChannels] = useState<string[]>([...FACEBOOK_PRESET_CHANNELS]);
  const [pageRows, setPageRows] = useState<FacebookPageRow[]>([
    { source_name: '', source_url: '' },
  ]);
  const [pageFilterChannel, setPageFilterChannel] = useState<string>('ALL');
  const [articleChannels, setArticleChannels] = useState<string[]>([]);
  const [selectedChannel, setSelectedChannel] = useState(FACEBOOK_DEFAULT_CHANNEL_ID);
  const [channelConfig, setChannelConfig] = useState<any>({
    content_profile: DEFAULT_FACEBOOK_CONTENT_PROFILE,
  });

  const uniqueChannels = Array.from(
    new Set([
      ...FACEBOOK_PRESET_CHANNELS,
      ...articleChannels.filter(Boolean),
      ...sources.map((source: any) => getFacebookChannelId(source)).filter(Boolean),
      ...groupSources.map((source: any) => getFacebookChannelId(source)).filter(Boolean),
    ]),
  ) as string[];
  const channelProfile = normalizeFacebookContentProfile(channelConfig.content_profile);

  useEffect(() => {
    facebookApi
      .getAiProvider()
      .then((data) => {
        if (data.provider) setAiProvider(data.provider);
      })
      .catch(() => {});
  }, []);

  const handleSetAiProvider = (provider: string) => {
    setAiProvider(provider);
    facebookApi.setAiProvider(provider).catch(() => {});
  };

  const handleOpenGeminiChrome = () => {
    facebookApi.openGeminiChrome().catch(() => {});
  };

  const handleChannelSelect = (channel: string) => {
    setSelectedChannel(channel);
    if (!channel) {
      setChannelConfig({ content_profile: DEFAULT_FACEBOOK_CONTENT_PROFILE });
      return;
    }
    facebookApi
      .getChannelConfig(channel)
      .then((data) =>
        setChannelConfig({
          ...data,
          content_profile: normalizeFacebookContentProfile(data.content_profile),
        }),
      )
      .catch(console.error);
  };

  const fetchSources = () => {
    facebookApi
      .getSources()
      .then((data) => {
        if (!data.error) {
          setSources(data);
          const channels = Array.from(
            new Set([
              FACEBOOK_DEFAULT_CHANNEL_ID,
              ...data.map((source: any) => getFacebookChannelId(source)).filter(Boolean),
            ]),
          ) as string[];
          if (!selectedChannel && channels.length === 1) handleChannelSelect(channels[0]);
        }
      })
      .catch(console.error);
  };

  const fetchGroupSources = () => {
    facebookApi
      .getGroupSources()
      .then((data) => {
        if (!data.error) setGroupSources(data);
      })
      .catch(console.error);
  };

  const fetchVoiceConfig = () => {
    facebookApi
      .getVoiceConfig()
      .then((data) => setVoiceConfig(data))
      .catch(console.error);
  };

  const fetchFacebookAuth = (channelOverride?: string) => {
    const ch = channelOverride !== undefined ? channelOverride : selectedViaChannelRef.current;
    facebookApi
      .getAuthStatus(ch || undefined)
      .then((data) => setFacebookAuth(data))
      .catch(console.error);
  };

  const handleSelectViaChannel = (channelId: string) => {
    setSelectedViaChannel(channelId);
    selectedViaChannelRef.current = channelId;
    fetchFacebookAuth(channelId);
  };

  const handleFacebookLogin = () => {
    const ch = selectedViaChannelRef.current;
    const label = ch ? `kênh [${ch}]` : 'Via Chung (Mặc định)';
    facebookApi
      .openAuthLogin(ch || undefined)
      .then(({ ok, data }) => {
        if (!ok) throw new Error(data.detail || 'Không mở được cửa sổ đăng nhập');
        setFacebookAuth((current: any) => ({ ...current, login_running: true }));
        alert(
          `Đã mở cửa sổ Facebook Via cho ${label}. Bạn có thể đăng nhập trực tiếp hoặc bấm nút "🍪 Dán Cookie Via Facebook" ở góc phải dưới trình duyệt, phiên sẽ tự động lưu.`,
        );
      })
      .catch((error) => alert(`Không mở được Facebook: ${error}`));
  };

  const handleImportFacebookCookies = () => {
    if (!viaCookieText.trim()) {
      alert(
        'Vui lòng dán Cookie Via Facebook (c_user=...; xs=... hoặc UID|PASS|2FA|COOKIE hoặc JSON)!',
      );
      return;
    }
    const ch = selectedViaChannelRef.current;
    const label = ch ? `kênh [${ch}]` : 'Via Chung (Mặc định)';
    facebookApi
      .importAuthCookies(ch, viaCookieText)
      .then(({ ok, data }) => {
        if (!ok) throw new Error(data.detail || data.message || 'Không thể nạp Cookie Via');
        setViaCookieText('');
        setShowViaCookieBox(false);
        fetchFacebookAuth(ch);
        alert(`✅ Đã nạp thành công Cookie Via cho ${label} (UID: ${data.c_user || 'OK'})!`);
      })
      .catch((error: any) => alert(`❌ Lỗi nạp Cookie Via: ${error.message || error}`));
  };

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

    facebookApi
      .getPrompt()
      .then((data) => {
        if (data.content !== undefined) setPromptContent(data.content);
      })
      .catch(console.error);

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
  }, []);

  useEffect(() => {
    handleChannelSelect(FACEBOOK_DEFAULT_CHANNEL_ID);
  }, []);

  useEffect(() => {
    if (pageLogRef.current) {
      pageLogRef.current.scrollTop = pageLogRef.current.scrollHeight;
    }
  }, [pageStatus.logs]);

  useEffect(() => {
    if (groupLogRef.current) {
      groupLogRef.current.scrollTop = groupLogRef.current.scrollHeight;
    }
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
    setPageRows((prev) =>
      prev.map((row, idx) => (idx === index ? { ...row, [field]: value } : row)),
    );
  };

  const addPageRow = () => {
    setPageRows((prev) => [...prev, { source_name: '', source_url: '' }]);
  };

  const removePageRow = (index: number) => {
    setPageRows((prev) =>
      prev.length <= 1 ? [{ source_name: '', source_url: '' }] : prev.filter((_, idx) => idx !== index),
    );
  };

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
            alert(
              `✅ Đã tự động nhận diện và lưu: ${data.page_count} nguồn Page + ${data.group_count} nguồn Group!`,
            );
          } else if (data.group_count > 0 && !data.page_count) {
            alert(
              `✅ Tự động nhận diện link Nhóm (Group): Đã chuyển và lưu ${data.group_count} nguồn vào mục Nguồn Group!`,
            );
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

  const handleProfileUpdate = (key: string, value: string) => {
    setChannelConfig((prev: any) => ({
      ...prev,
      content_profile: {
        ...normalizeFacebookContentProfile(prev.content_profile),
        [key]: value,
      },
    }));
  };

  const handleConfigField = (key: string, value: string | number) => {
    setChannelConfig((prev: any) => ({ ...prev, [key]: value }));
  };

  const handleFacebookTitleEditorChange = (
    updates: Record<string, number | string>,
    mode: 'intro' | 'content',
  ) => {
    setChannelConfig((prev: any) => {
      const next = { ...prev, text_position_mode: 'manual' };

      if (updates.box_y_start !== undefined) {
        const y = Math.max(0, Math.min(0.92, Number(updates.box_y_start)));
        if (mode === 'intro') next.text_y1 = y;
        else next.text_y_content = y;
      }
      if (updates.box_y_end !== undefined && mode === 'intro') {
        next.text_y2 = Math.max(0.06, Math.min(0.98, Number(updates.box_y_end)));
      }
      if (updates.box_width_percentage !== undefined) {
        next.text_w = Math.max(0.25, Math.min(0.98, Number(updates.box_width_percentage)));
      }
      if (updates.box_x_offset !== undefined) {
        // Unified with Bài Báo & TikTok: text_x is horizontal offset from center (0 = centered)
        next.text_x = Math.round(Number(updates.box_x_offset));
      }
      if (updates.font_size !== undefined) {
        next.text_size = Number(updates.font_size);
      }
      if (updates.text_color !== undefined) {
        next.text_color = String(updates.text_color);
      }
      if (updates.stroke_width !== undefined) {
        next.text_stroke = Number(updates.stroke_width);
      }
      if (updates.stroke_color !== undefined) {
        next.text_stroke_color = String(updates.stroke_color);
      }
      if (updates.text_align !== undefined) {
        next.text_align = String(updates.text_align);
      }
      if (updates.font_filename !== undefined) {
        next.text_font = String(updates.font_filename);
      }
      return next;
    });
  };

  const handleVoiceConfigChange = (field: string, value: string) => {
    setVoiceConfig((prev) => ({ ...prev, [field]: value }));
  };

  const handleSaveVoiceConfig = () => {
    facebookApi
      .saveVoiceConfig(voiceConfig)
      .then(() => alert('Đã lưu cấu hình voice thành công!'))
      .catch((err) => alert('❌ Lỗi lưu voice: ' + String(err)));
  };

  const handleSaveChannelProfile = async () => {
    if (!selectedChannel) return;
    try {
      const { ok, status, data } = await facebookApi.saveChannelConfig(
        selectedChannel,
        channelConfig,
      );
      if (ok && data.status === 'success') {
        alert('✅ Đã lưu cấu hình kênh Facebook thành công!');
      } else {
        alert('❌ Lỗi lưu cấu hình: ' + (data.error || `HTTP ${status}`));
      }
    } catch (err) {
      alert('❌ Lỗi kết nối khi lưu cấu hình: ' + String(err));
    }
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
    voiceConfig,
    facebookAuth,
    selectedViaChannel,
    showViaCookieBox,
    setShowViaCookieBox,
    viaCookieText,
    setViaCookieText,
    editingSourceId,
    aiProvider,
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
    selectedChannel,
    channelConfig,
    uniqueChannels,
    channelProfile,
    handleSetAiProvider,
    handleOpenGeminiChrome,
    fetchSources,
    fetchGroupSources,
    handleSelectViaChannel,
    handleFacebookLogin,
    handleImportFacebookCookies,
    handleSavePrompt,
    togglePageTargetChannel,
    updatePageRow,
    addPageRow,
    removePageRow,
    handleAddSource,
    handleEditSource,
    cancelEditSource,
    handleDeleteSource,
    handleChannelSelect,
    handleProfileUpdate,
    handleConfigField,
    handleFacebookTitleEditorChange,
    handleVoiceConfigChange,
    handleSaveVoiceConfig,
    handleSaveChannelProfile,
    toggleRunChannel,
    handleStart,
    handleStop,
    handleStartOnce,
  };
}
