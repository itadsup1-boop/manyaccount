import { useState, useEffect, useRef } from 'react';
import {
  AudioLines,
  BrainCircuit,
  ClipboardCheck,
  Files,
  LogIn,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  Save,
  Square,
  Target,
  Trash2,
  Type,
  UsersRound,
  Workflow,
  X,
  ShieldAlert,
} from 'lucide-react';
import FacebookGroupSourcesPanel, { detectFacebookUrlType } from '../components/facebook/FacebookGroupSourcesPanel';
import FacebookGroupReviewPanel from '../components/facebook/FacebookGroupReviewPanel';
import TitlePositionEditor from '../components/TitlePositionEditor';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import ToolTabs from '../components/ui/ToolTabs';
import { useAuth } from '../context/AuthContext';
import '../features/facebook/facebook.css';
import '../features/tiktok/tiktok.css';

const FACEBOOK_DEFAULT_CHANNEL_ID = 'Adsupnews';

type FacebookTab = 'pipeline' | 'sources' | 'groups' | 'group-review' | 'content' | 'display' | 'prompt' | 'voice';

const FACEBOOK_TABS = [
  { id: 'pipeline', label: 'Pipeline', icon: Workflow },
  { id: 'sources', label: 'Nguồn Page', icon: Files },
  { id: 'groups', label: 'Nguồn Group', icon: UsersRound },
  { id: 'group-review', label: 'Chờ duyệt Group', icon: ClipboardCheck },
  { id: 'content', label: 'Chỉ đạo nội dung', icon: Target },
  { id: 'display', label: 'Chữ trên video', icon: Type },
  { id: 'prompt', label: 'Prompt', icon: BrainCircuit },
  { id: 'voice', label: 'Voice', icon: AudioLines },
] as const;

const defaultContentProfile: Record<string, string> = {
  channel_name: '',
  topic: '',
  audience: '',
  content_promise: '',
  primary_goal: 'view',
  tone_style: '',
  video_length: '38-42s',
  format_style: '',
  hook_style: '',
  source_preference: '',
  comment_strategy: '',
  avoid: '',
  winning_examples: '',
  custom_instruction: ''
};

function normalizeContentProfile(profile?: Record<string, string>) {
  const normalized = { ...defaultContentProfile, ...(profile || {}) };
  if (/38\D+42/.test(String(normalized.video_length || ''))) {
    normalized.video_length = '38-42s';
  }
  return normalized;
}

function getFacebookChannelId(source?: any) {
  const channelId = String(source?.id_tiktok || '').trim();
  return channelId || FACEBOOK_DEFAULT_CHANNEL_ID;
}

export default function ToolFacebook() {
  const { isAdmin } = useAuth();
  const [activeTab, setActiveTab] = useState<FacebookTab>('pipeline');
  const pageLogRef = useRef<HTMLDivElement>(null);
  const groupLogRef = useRef<HTMLDivElement>(null);

  const [pageStatus, setPageStatus] = useState<{ is_running: boolean; logs: string[] }>({
    is_running: false,
    logs: ['[Hệ thống] Sẵn sàng khởi động Tool Facebook Page...']
  });
  const [groupStatus, setGroupStatus] = useState<{ is_running: boolean; logs: string[] }>({
    is_running: false,
    logs: ['[Hệ thống] Sẵn sàng khởi động Tool Facebook Group...']
  });
  const [sources, setSources] = useState<any[]>([]);
  const [groupSources, setGroupSources] = useState<any[]>([]);
  const [promptContent, setPromptContent] = useState('');
  const [voiceConfig, setVoiceConfig] = useState<any>({
    "Tích cực": "", "Trung tính": "", "Cảnh báo": "", "Đồng cảm": ""
  });
  const [facebookAuth, setFacebookAuth] = useState<any>({ logged_in: false, login_running: false, channel_vias: {} });
  const [selectedViaChannel, setSelectedViaChannel] = useState<string>('');
  const selectedViaChannelRef = useRef<string>('');
  const [showViaCookieBox, setShowViaCookieBox] = useState<boolean>(false);
  const [viaCookieText, setViaCookieText] = useState<string>('');
  const [editingSourceId, setEditingSourceId] = useState<number | null>(null);
  const [aiProvider, setAiProvider] = useState<string>('chatgpt');

  useEffect(() => {
    fetch('/api/ai/provider')
      .then(res => res.json())
      .then(data => { if (data.provider) setAiProvider(data.provider); })
      .catch(() => {});
  }, []);

  const handleSetAiProvider = (provider: string) => {
    setAiProvider(provider);
    fetch('/api/ai/provider', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ provider }),
    });
  };

  const handleOpenGeminiChrome = () => {
    fetch('/api/gemini/chrome', { method: 'POST' });
  };

  const [newSource, setNewSource] = useState({
    id_tiktok: FACEBOOK_DEFAULT_CHANNEL_ID,
    source_name: '',
    source_url: '',
    max_video_age_hours: 48,
    delogo: '',
    hide_chrome: false
  });
  const [selectedPageChannels, setSelectedPageChannels] = useState<string[]>([FACEBOOK_DEFAULT_CHANNEL_ID]);
  const [runPageChannels, setRunPageChannels] = useState<string[]>([
    FACEBOOK_DEFAULT_CHANNEL_ID,
    'adsup_sport',
    'gbn.car.24h',
    'showbiz124h',
    'taichinh24444h',
    'tintucthammy24h',
  ]);
  const [runGroupChannels, setRunGroupChannels] = useState<string[]>([
    FACEBOOK_DEFAULT_CHANNEL_ID,
    'adsup_sport',
    'gbn.car.24h',
    'showbiz124h',
    'taichinh24444h',
    'tintucthammy24h',
  ]);
  const [pageRows, setPageRows] = useState<Array<{ source_name: string; source_url: string }>>([
    { source_name: '', source_url: '' }
  ]);
  const [pageFilterChannel, setPageFilterChannel] = useState<string>('ALL');
  const [articleChannels, setArticleChannels] = useState<string[]>([]);
  const [selectedChannel, setSelectedChannel] = useState(FACEBOOK_DEFAULT_CHANNEL_ID);
  const [channelConfig, setChannelConfig] = useState<any>({ content_profile: defaultContentProfile });

  const uniqueChannels = Array.from(new Set([
    FACEBOOK_DEFAULT_CHANNEL_ID,
    'adsup_sport',
    'gbn.car.24h',
    'showbiz124h',
    'taichinh24444h',
    'tintucthammy24h',
    ...articleChannels.filter(Boolean),
    ...sources.map((source: any) => getFacebookChannelId(source)).filter(Boolean),
    ...groupSources.map((source: any) => getFacebookChannelId(source)).filter(Boolean)
  ])) as string[];
  const channelProfile = normalizeContentProfile(channelConfig.content_profile);

  const fetchSources = () => {
    fetch(`/api/facebook/sources`)
      .then(res => res.json())
      .then(data => {
        if (!data.error) {
          setSources(data);
          const channels = Array.from(new Set([FACEBOOK_DEFAULT_CHANNEL_ID, ...data.map((source: any) => getFacebookChannelId(source)).filter(Boolean)])) as string[];
          if (!selectedChannel && channels.length === 1) handleChannelSelect(channels[0]);
        }
      })
      .catch(console.error);
  };

  const fetchGroupSources = () => {
    fetch(`/api/facebook/group-sources`)
      .then(res => res.json())
      .then(data => {
        if (!data.error) setGroupSources(data);
      })
      .catch(console.error);
  };

  const fetchVoiceConfig = () => {
    fetch(`/api/facebook/voice`)
      .then(res => res.json())
      .then(data => setVoiceConfig(data))
      .catch(console.error);
  };

  const fetchFacebookAuth = (channelOverride?: string) => {
    const ch = channelOverride !== undefined ? channelOverride : selectedViaChannelRef.current;
    const query = ch ? `?channel_id=${encodeURIComponent(ch)}` : '';
    fetch(`/api/facebook/auth/status${query}`)
      .then(res => res.json())
      .then(data => setFacebookAuth(data))
      .catch(console.error);
  };

  const handleSelectViaChannel = (channelId: string) => {
    setSelectedViaChannel(channelId);
    selectedViaChannelRef.current = channelId;
    fetchFacebookAuth(channelId);
  };

  const handleFacebookLogin = () => {
    const ch = selectedViaChannelRef.current;
    const query = ch ? `?channel_id=${encodeURIComponent(ch)}` : '';
    const label = ch ? `kênh [${ch}]` : 'Via Chung (Mặc định)';
    fetch(`/api/facebook/auth/login${query}`, { method: 'POST' })
      .then(async res => {
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Không mở được cửa sổ đăng nhập');
        return data;
      })
      .then(() => {
        setFacebookAuth((current: any) => ({ ...current, login_running: true }));
        alert(`Đã mở cửa sổ Facebook Via cho ${label}. Bạn có thể đăng nhập trực tiếp hoặc bấm nút "🍪 Dán Cookie Via Facebook" ở góc phải dưới trình duyệt, phiên sẽ tự động lưu.`);
      })
      .catch(error => alert(`Không mở được Facebook: ${error}`));
  };

  const handleImportFacebookCookies = () => {
    if (!viaCookieText.trim()) {
      alert('Vui lòng dán Cookie Via Facebook (c_user=...; xs=... hoặc UID|PASS|2FA|COOKIE hoặc JSON)!');
      return;
    }
    const ch = selectedViaChannelRef.current;
    const label = ch ? `kênh [${ch}]` : 'Via Chung (Mặc định)';
    fetch(`/api/facebook/auth/cookies`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ channel_id: ch, cookies: viaCookieText })
    })
      .then(async res => {
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || data.message || 'Không thể nạp Cookie Via');
        return data;
      })
      .then(data => {
        setViaCookieText('');
        setShowViaCookieBox(false);
        fetchFacebookAuth(ch);
        alert(`✅ Đã nạp thành công Cookie Via cho ${label} (UID: ${data.c_user || 'OK'})!`);
      })
      .catch(error => alert(`❌ Lỗi nạp Cookie Via: ${error.message || error}`));
  };

  useEffect(() => {
    fetchSources();
    fetchGroupSources();
    fetchVoiceConfig();
    fetchFacebookAuth();

    fetch(`/api/article/sources`)
      .then(res => res.json())
      .then(data => {
        if (Array.isArray(data)) {
          const chs = Array.from(new Set(data.map((item: any) => String(item.id_tiktok || '').trim()).filter(Boolean))) as string[];
          setArticleChannels(chs);
        }
      })
      .catch(() => {});

    fetch(`/api/system/prompts/facebook`)
      .then(res => res.json())
      .then(data => {
        if (data.content !== undefined) setPromptContent(data.content);
      })
      .catch(console.error);

    const interval = setInterval(() => {
      fetch(`/api/facebook/logs`)
        .then(res => res.json())
        .then(data => {
          if (data.page) {
            setPageStatus({
              is_running: !!data.page.is_running,
              logs: data.page.logs || ['[Hệ thống] Sẵn sàng khởi động Tool Facebook Page...']
            });
          }
          if (data.group) {
            setGroupStatus({
              is_running: !!data.group.is_running,
              logs: data.group.logs || ['[Hệ thống] Sẵn sàng khởi động Tool Facebook Group...']
            });
          }
        })
        .catch(() => {});
      fetchFacebookAuth();
    }, 1000);
    return () => clearInterval(interval);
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
    fetch(`/api/system/prompts/facebook`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: promptContent })
    }).then(res => res.json()).then(data => {
      if (data.status === 'success') alert('Đã lưu cấu hình Prompt thành công!');
      else alert('Lỗi: ' + data.error);
    });
  };

  const togglePageTargetChannel = (channelId: string) => {
    setSelectedPageChannels((prev) =>
      prev.includes(channelId) ? prev.filter((c) => c !== channelId) : [...prev, channelId]
    );
  };

  const updatePageRow = (index: number, field: 'source_name' | 'source_url', value: string) => {
    setPageRows((prev) => prev.map((row, idx) => (idx === index ? { ...row, [field]: value } : row)));
  };

  const addPageRow = () => {
    setPageRows((prev) => [...prev, { source_name: '', source_url: '' }]);
  };

  const removePageRow = (index: number) => {
    setPageRows((prev) =>
      prev.length <= 1 ? [{ source_name: '', source_url: '' }] : prev.filter((_, idx) => idx !== index)
    );
  };

  const handleAddSource = () => {
    if (editingSourceId) {
      const payload = {
        ...newSource,
        id_tiktok: String(newSource.id_tiktok || '').trim() || FACEBOOK_DEFAULT_CHANNEL_ID
      };
      if (!payload.id_tiktok || !payload.source_name || !payload.source_url) return;
      fetch(`/api/facebook/sources/${editingSourceId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
        .then(async res => {
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Dữ liệu nguồn không hợp lệ');
          return data;
        })
        .then(data => {
          if (data.status === 'success') {
            cancelEditSource();
            fetchSources();
          } else {
            alert('Lỗi: ' + data.error);
          }
        })
        .catch(error => alert('Lỗi: ' + error.message));
      return;
    }

    const targetChannels = selectedPageChannels.map(c => c.trim()).filter(Boolean);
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
      .filter(row => row.source_url.length > 0);

    if (validRows.length === 0) {
      alert('Hãy nhập ít nhất 1 URL Facebook Page hoặc Group!');
      return;
    }

    const itemsPayload = targetChannels.flatMap(ch =>
      validRows.map(row => ({
        id_tiktok: ch,
        source_name: row.source_name,
        source_url: row.source_url,
        max_video_age_hours: newSource.max_video_age_hours,
        delogo: newSource.delogo,
        hide_chrome: newSource.hide_chrome
      }))
    );

    fetch(`/api/facebook/sources`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items: itemsPayload })
    }).then(async res => {
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Dữ liệu nguồn không hợp lệ');
      return data;
    }).then(data => {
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
    }).catch(error => alert('Lỗi: ' + error.message));
  };

  const handleEditSource = (source: any) => {
    setEditingSourceId(source.id);
    setNewSource({
      id_tiktok: getFacebookChannelId(source),
      source_name: source.source_name || '',
      source_url: source.source_url || '',
      max_video_age_hours: source.max_video_age_hours ?? 48,
      delogo: source.delogo || '',
      hide_chrome: !!source.hide_chrome
    });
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
      hide_chrome: false
    });
  };

  const handleDeleteSource = (id: number) => {
    fetch(`/api/facebook/sources/${id}`, { method: 'DELETE' })
      .then(() => fetchSources());
  };

  const handleChannelSelect = (channel: string) => {
    setSelectedChannel(channel);
    if (!channel) {
      setChannelConfig({ content_profile: defaultContentProfile });
      return;
    }
    fetch(`/api/article/config/${encodeURIComponent(channel)}?t=${Date.now()}`, { cache: 'no-store' })
      .then(res => res.json())
      .then(data => setChannelConfig({ ...data, content_profile: normalizeContentProfile(data.content_profile) }))
      .catch(console.error);
  };

  useEffect(() => {
    handleChannelSelect(FACEBOOK_DEFAULT_CHANNEL_ID);
  }, []);

  const handleProfileUpdate = (key: string, value: string) => {
    setChannelConfig((prev: any) => ({
      ...prev,
      content_profile: {
        ...normalizeContentProfile(prev.content_profile),
        [key]: value
      }
    }));
  };

  const handleConfigField = (key: string, value: string | number) => {
    setChannelConfig((prev: any) => ({ ...prev, [key]: value }));
  };

  const handleFacebookTitleEditorChange = (
    updates: Record<string, number | string>,
    mode: 'intro' | 'content'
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
    setVoiceConfig((prev: any) => ({ ...prev, [field]: value }));
  };

  const handleSaveVoiceConfig = () => {
    fetch(`/api/facebook/voice`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(voiceConfig)
    }).then(() => alert('Đã lưu cấu hình voice thành công!'));
  };

  const handleSaveChannelProfile = async () => {
    if (!selectedChannel) return;
    try {
      const res = await fetch(`/api/article/config/${encodeURIComponent(selectedChannel)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(channelConfig)
      });
      const data = await res.json();
      if (res.ok && data.status === 'success') {
        alert('✅ Đã lưu cấu hình kênh Facebook thành công!');
      } else {
        alert('❌ Lỗi lưu cấu hình: ' + (data.error || res.statusText));
      }
    } catch (err) {
      alert('❌ Lỗi kết nối khi lưu cấu hình: ' + String(err));
    }
  };

  const toggleRunChannel = (scope: 'page' | 'group', channelId: string) => {
    if (scope === 'page') {
      setRunPageChannels((prev) =>
        prev.includes(channelId) ? prev.filter((c) => c !== channelId) : [...prev, channelId]
      );
    } else {
      setRunGroupChannels((prev) =>
        prev.includes(channelId) ? prev.filter((c) => c !== channelId) : [...prev, channelId]
      );
    }
  };

  const handleStart = (sourceScope: 'page' | 'group') => {
    const selected = sourceScope === 'page' ? runPageChannels : runGroupChannels;
    if (selected.length === 0) {
      alert('⚠️ Vui lòng tích chọn ít nhất 1 kênh để cào dữ liệu trước khi ấn chạy!');
      return;
    }
    if (sourceScope === 'page') setPageStatus(prev => ({ ...prev, is_running: true }));
    else setGroupStatus(prev => ({ ...prev, is_running: true }));
    const channelsParam = encodeURIComponent(selected.join(','));
    fetch(`/api/facebook/start?source_scope=${sourceScope}&channels=${channelsParam}`, { method: 'POST' });
  };

  const handleStop = (sourceScope: 'page' | 'group' | 'all' = 'all') => {
    if (sourceScope === 'page') setPageStatus(prev => ({ ...prev, is_running: false }));
    else if (sourceScope === 'group') setGroupStatus(prev => ({ ...prev, is_running: false }));
    else {
      setPageStatus(prev => ({ ...prev, is_running: false }));
      setGroupStatus(prev => ({ ...prev, is_running: false }));
    }
    fetch(`/api/facebook/stop?source_scope=${sourceScope}`, { method: 'POST' });
  };

  const handleStartOnce = (sourceScope: 'page' | 'group') => {
    const selected = sourceScope === 'page' ? runPageChannels : runGroupChannels;
    if (selected.length === 0) {
      alert('⚠️ Vui lòng tích chọn ít nhất 1 kênh để cào dữ liệu trước khi ấn chạy!');
      return;
    }
    if (sourceScope === 'page') setPageStatus(prev => ({ ...prev, is_running: true }));
    else setGroupStatus(prev => ({ ...prev, is_running: true }));
    const channelsParam = encodeURIComponent(selected.join(','));
    fetch(`/api/facebook/start_once?source_scope=${sourceScope}&channels=${channelsParam}`, { method: 'POST' });
  };

  const rawTitleWidth = Number(channelConfig.text_w ?? 0.75);
  const facebookTitleWidth = Number.isFinite(rawTitleWidth)
    ? Math.max(0.25, Math.min(0.98, rawTitleWidth))
    : 0.75;
  const rawIntroY = Number(channelConfig.text_y1 ?? 0.73);
  const facebookIntroY = Number.isFinite(rawIntroY)
    ? Math.max(0, Math.min(0.92, rawIntroY))
    : 0.73;
  const rawContentY = Number(channelConfig.text_y_content ?? 0);
  const facebookContentY = Number.isFinite(rawContentY) && rawContentY > 0
    ? Math.max(0, Math.min(0.92, rawContentY))
    : Math.min(0.92, facebookIntroY + 220 / 1920);
  const rawTitleX = Number(channelConfig.text_x ?? 0);
  const facebookTitleXOffset = Number.isFinite(rawTitleX) ? rawTitleX : 0;
  const rawTitleSize = Number(channelConfig.text_size ?? 50);
  const facebookTitleSize = Number.isFinite(rawTitleSize) ? rawTitleSize : 50;

  return (
    <div className="facebook-page">
      <ToolPageHeader
        title="Tool Facebook"
        description="Tự động cào tin bài Facebook Page và Group độc lập"
        status={(
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', background: 'rgba(255,255,255,0.06)', borderRadius: '8px', padding: '4px 8px' }}>
              <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-secondary)' }}>🤖 AI Engine:</span>
              <button
                type="button"
                className={`tiktok-btn ${aiProvider === 'chatgpt' ? 'tiktok-btn--primary' : 'tiktok-btn--outline'}`}
                style={{ padding: '3px 10px', fontSize: '12px', borderRadius: '6px' }}
                onClick={() => handleSetAiProvider('chatgpt')}
              >
                ChatGPT
              </button>
              <button
                type="button"
                className={`tiktok-btn ${aiProvider === 'gemini' ? 'tiktok-btn--primary' : 'tiktok-btn--outline'}`}
                style={{ padding: '3px 10px', fontSize: '12px', borderRadius: '6px' }}
                onClick={() => handleSetAiProvider('gemini')}
              >
                Gemini (Web)
              </button>
            </div>
            <button className="tiktok-btn tiktok-btn--outline" onClick={handleOpenGeminiChrome} title="Đăng nhập Gemini Web">
              🌐 Gemini Web
            </button>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', background: 'rgba(255,255,255,0.06)', borderRadius: '8px', padding: '4px 8px' }}>
              <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-secondary)' }}>👤 Via Kênh:</span>
              <select
                className="tiktok-select"
                style={{ padding: '3px 8px', fontSize: '12px', borderRadius: '6px', minWidth: '175px', height: '28px' }}
                value={selectedViaChannel}
                onChange={(e) => handleSelectViaChannel(e.target.value)}
              >
                <option value="">
                  {facebookAuth.channel_vias?.['']?.logged_in ? '🟢' : '⚪'} Via Chung (Mặc định)
                </option>
                {uniqueChannels.map((ch) => {
                  const hasOwnVia = facebookAuth.channel_vias?.[ch]?.logged_in;
                  const uid = facebookAuth.channel_vias?.[ch]?.c_user;
                  return (
                    <option key={ch} value={ch}>
                      {hasOwnVia ? `🟢 ${ch}${uid ? ` (${uid})` : ''}` : `⚪ ${ch} (Dùng Via chung)`}
                    </option>
                  );
                })}
              </select>
              <span className={`facebook-auth-badge ${facebookAuth.logged_in ? 'is-logged-in' : 'is-logged-out'}`}>
                {facebookAuth.logged_in
                  ? (selectedViaChannel && !facebookAuth.has_own_via
                      ? `Dùng Via Chung${facebookAuth.c_user ? ` (${facebookAuth.c_user})` : ''}`
                      : `Đã login Via${facebookAuth.c_user ? ` (${facebookAuth.c_user})` : ''}`)
                  : 'Chưa đăng nhập Facebook'}
              </span>
              <button className="tiktok-btn tiktok-btn--outline" style={{ padding: '4px 10px', fontSize: '12px' }} onClick={handleFacebookLogin}>
                <LogIn size={14} aria-hidden="true" /> Mở Via
              </button>
              <button
                className="tiktok-btn tiktok-btn--outline"
                style={{ padding: '4px 10px', fontSize: '12px' }}
                onClick={() => setShowViaCookieBox((prev) => !prev)}
              >
                🍪 Dán Cookie Via
              </button>
            </div>
          </div>
        )}
      />

      {showViaCookieBox && (
        <div
          className="tiktok-card"
          style={{
            marginBottom: '1rem',
            padding: '1rem',
            border: '1px solid rgba(24, 119, 242, 0.45)',
            background: 'rgba(24, 119, 242, 0.08)'
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem', flexWrap: 'wrap', gap: '8px' }}>
            <div>
              <strong style={{ color: '#60a5fa', fontSize: '0.95rem' }}>
                🍪 Nạp Cookie Via Facebook cho: {selectedViaChannel ? `Kênh [${selectedViaChannel}]` : 'Via Chung (Mặc định)'}
              </strong>
              <p style={{ margin: '2px 0 0', fontSize: '0.8rem', color: 'var(--tiktok-subtle)' }}>
                Hỗ trợ chuỗi <code>c_user=...; xs=...</code>, định dạng mua Via <code>UID|PASS|2FA|c_user=...; xs=...</code>, JSON (J2Team/Cookie-Editor) hoặc Netscape. Mỗi kênh có thể gắn 1 Via riêng để tham gia các Group đúng chủ đề của kênh đó.
              </p>
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button className="tiktok-btn tiktok-btn--primary" onClick={handleImportFacebookCookies}>
                💾 Lưu Cookie Via
              </button>
              <button className="tiktok-btn tiktok-btn--outline" onClick={() => setShowViaCookieBox(false)}>
                Đóng
              </button>
            </div>
          </div>
          <textarea
            className="tiktok-textarea"
            rows={3}
            placeholder="Dán Cookie Via vào đây (VD: c_user=1000...; xs=...; datr=... hoặc UID|PASS|2FA|c_user=...; xs=...)"
            value={viaCookieText}
            onChange={(e) => setViaCookieText(e.target.value)}
            style={{ fontFamily: 'monospace', fontSize: '0.82rem' }}
          />
        </div>
      )}

      {!isAdmin && (
        <div style={{ background: 'rgba(59, 130, 246, 0.1)', border: '1px solid rgba(59, 130, 246, 0.3)', margin: '1rem 0', padding: '0.75rem 1rem', borderRadius: '10px', color: '#93c5fd', fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <ShieldAlert size={18} />
          <span>Bạn đang ở chế độ <strong>Người dùng (User Role)</strong>. Các thao tác điều khiển bot, đổi AI Engine hoặc sửa cấu hình chỉ dành cho Admin.</span>
        </div>
      )}

      <ToolTabs
        activeTab={activeTab}
        ariaLabel="Các mục Tool Facebook"
        tabs={FACEBOOK_TABS}
        onChange={(tab) => setActiveTab(tab)}
      />

      {activeTab === 'pipeline' && (
        <div className="tiktok-grid" style={{ gridTemplateColumns: '1fr 1fr', gap: '1.25rem' }}>
          {/* PIPELINE PAGE CARD */}
          <article className="tiktok-card">
            <div className="tiktok-card__header" style={{ justifyContent: 'space-between' }}>
              <div>
                <h3>📄 Pipeline Facebook Page</h3>
                <p style={{ color: 'var(--tiktok-subtle)', fontSize: '0.82rem', margin: '0.2rem 0 0' }}>
                  Cào và xử lý các trang Facebook Fanpage
                </p>
              </div>
              <span className={`article-status ${pageStatus.is_running ? 'is-running' : ''}`}>
                <span aria-hidden="true" />
                {pageStatus.is_running ? 'Đang chạy' : 'Đang dừng'}
              </span>
            </div>

            <fieldset
              style={{
                border: '1px solid var(--border)',
                borderRadius: '10px',
                padding: '0.75rem',
                marginTop: '0.85rem',
                background: 'rgba(255,255,255,0.02)',
              }}
            >
              <legend style={{ padding: '0 0.45rem', fontSize: '0.82rem', fontWeight: 600, color: '#93c5fd' }}>
                🎯 Chọn kênh cào Page ({runPageChannels.length}/{uniqueChannels.length} kênh)
              </legend>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.55rem' }}>
                {uniqueChannels.map((ch) => {
                  const checked = runPageChannels.includes(ch);
                  const count = sources.filter((s) => getFacebookChannelId(s) === ch).length;
                  return (
                    <label
                      key={ch}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '0.35rem',
                        padding: '0.3rem 0.6rem',
                        borderRadius: '7px',
                        cursor: 'pointer',
                        fontSize: '0.8rem',
                        fontWeight: checked ? 600 : 400,
                        background: checked ? 'rgba(99, 102, 241, 0.22)' : 'rgba(255,255,255,0.05)',
                        border: checked ? '1px solid #6366f1' : '1px solid rgba(255,255,255,0.1)',
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleRunChannel('page', ch)}
                      />
                      <span>{ch}</span>
                      <span style={{ fontSize: '0.72rem', opacity: 0.7 }}>({count})</span>
                    </label>
                  );
                })}
              </div>
              <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="tiktok-btn tiktok-btn--outline"
                  style={{ padding: '2px 8px', fontSize: '0.75rem' }}
                  onClick={() => setRunPageChannels(uniqueChannels)}
                >
                  Chọn tất cả
                </button>
                <button
                  type="button"
                  className="tiktok-btn tiktok-btn--outline"
                  style={{ padding: '2px 8px', fontSize: '0.75rem' }}
                  onClick={() => {
                    const activeChs = uniqueChannels.filter(
                      (ch) => sources.filter((s) => getFacebookChannelId(s) === ch).length > 0
                    );
                    setRunPageChannels(activeChs.length > 0 ? activeChs : [FACEBOOK_DEFAULT_CHANNEL_ID]);
                  }}
                >
                  Chỉ kênh có nguồn Page
                </button>
                <button
                  type="button"
                  className="tiktok-btn tiktok-btn--outline"
                  style={{ padding: '2px 8px', fontSize: '0.75rem' }}
                  onClick={() => setRunPageChannels([])}
                >
                  Bỏ chọn hết
                </button>
              </div>
            </fieldset>

            <div style={{ display: 'flex', gap: '0.5rem', margin: '1rem 0' }}>
              {pageStatus.is_running ? (
                <button type="button" className="tiktok-btn tiktok-btn--danger" onClick={() => handleStop('page')}>
                  <Square size={16}/> Dừng Pipeline Page
                </button>
              ) : (
                <>
                  <button type="button" className="tiktok-btn tiktok-btn--primary" onClick={() => handleStart('page')}>
                    <Play size={16}/> Chạy liên tục Page ({runPageChannels.length} kênh)
                  </button>
                  <button type="button" className="tiktok-btn tiktok-btn--outline" onClick={() => handleStartOnce('page')}>
                    <Play size={16}/> Page 1 lần ({runPageChannels.length} kênh)
                  </button>
                </>
              )}
            </div>

            <div ref={pageLogRef} className="tiktok-log" style={{ height: '320px', overflowY: 'auto' }}>
              {pageStatus.logs.map((log, idx) => (
                <p key={idx}>{log}</p>
              ))}
              {pageStatus.is_running && <p className="animate-pulse">_</p>}
            </div>
          </article>

          {/* PIPELINE GROUP CARD */}
          <article className="tiktok-card">
            <div className="tiktok-card__header" style={{ justifyContent: 'space-between' }}>
              <div>
                <h3>👥 Pipeline Facebook Group</h3>
                <p style={{ color: 'var(--tiktok-subtle)', fontSize: '0.82rem', margin: '0.2rem 0 0' }}>
                  Cào và xử lý bài viết trong Facebook Group
                </p>
              </div>
              <span className={`article-status ${groupStatus.is_running ? 'is-running' : ''}`}>
                <span aria-hidden="true" />
                {groupStatus.is_running ? 'Đang chạy' : 'Đang dừng'}
              </span>
            </div>

            <fieldset
              style={{
                border: '1px solid var(--border)',
                borderRadius: '10px',
                padding: '0.75rem',
                marginTop: '0.85rem',
                background: 'rgba(255,255,255,0.02)',
              }}
            >
              <legend style={{ padding: '0 0.45rem', fontSize: '0.82rem', fontWeight: 600, color: '#93c5fd' }}>
                🎯 Chọn kênh cào Group ({runGroupChannels.length}/{uniqueChannels.length} kênh)
              </legend>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.55rem' }}>
                {uniqueChannels.map((ch) => {
                  const checked = runGroupChannels.includes(ch);
                  const count = groupSources.filter((s) => getFacebookChannelId(s) === ch).length;
                  return (
                    <label
                      key={ch}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '0.35rem',
                        padding: '0.3rem 0.6rem',
                        borderRadius: '7px',
                        cursor: 'pointer',
                        fontSize: '0.8rem',
                        fontWeight: checked ? 600 : 400,
                        background: checked ? 'rgba(99, 102, 241, 0.22)' : 'rgba(255,255,255,0.05)',
                        border: checked ? '1px solid #6366f1' : '1px solid rgba(255,255,255,0.1)',
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleRunChannel('group', ch)}
                      />
                      <span>{ch}</span>
                      <span style={{ fontSize: '0.72rem', opacity: 0.7 }}>({count})</span>
                    </label>
                  );
                })}
              </div>
              <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="tiktok-btn tiktok-btn--outline"
                  style={{ padding: '2px 8px', fontSize: '0.75rem' }}
                  onClick={() => setRunGroupChannels(uniqueChannels)}
                >
                  Chọn tất cả
                </button>
                <button
                  type="button"
                  className="tiktok-btn tiktok-btn--outline"
                  style={{ padding: '2px 8px', fontSize: '0.75rem' }}
                  onClick={() => {
                    const activeChs = uniqueChannels.filter(
                      (ch) => groupSources.filter((s) => getFacebookChannelId(s) === ch).length > 0
                    );
                    setRunGroupChannels(activeChs.length > 0 ? activeChs : [FACEBOOK_DEFAULT_CHANNEL_ID]);
                  }}
                >
                  Chỉ kênh có nguồn Group
                </button>
                <button
                  type="button"
                  className="tiktok-btn tiktok-btn--outline"
                  style={{ padding: '2px 8px', fontSize: '0.75rem' }}
                  onClick={() => setRunGroupChannels([])}
                >
                  Bỏ chọn hết
                </button>
              </div>
            </fieldset>

            <div style={{ display: 'flex', gap: '0.5rem', margin: '1rem 0' }}>
              {groupStatus.is_running ? (
                <button type="button" className="tiktok-btn tiktok-btn--danger" onClick={() => handleStop('group')}>
                  <Square size={16}/> Dừng Pipeline Group
                </button>
              ) : (
                <>
                  <button type="button" className="tiktok-btn tiktok-btn--primary" onClick={() => handleStart('group')}>
                    <Play size={16}/> Chạy liên tục Group ({runGroupChannels.length} kênh)
                  </button>
                  <button type="button" className="tiktok-btn tiktok-btn--outline" onClick={() => handleStartOnce('group')}>
                    <Play size={16}/> Group 1 lần ({runGroupChannels.length} kênh)
                  </button>
                </>
              )}
            </div>

            <div ref={groupLogRef} className="tiktok-log" style={{ height: '320px', overflowY: 'auto' }}>
              {groupStatus.logs.map((log, idx) => (
                <p key={idx}>{log}</p>
              ))}
              {groupStatus.is_running && <p className="animate-pulse">_</p>}
            </div>
          </article>
        </div>
      )}

      {activeTab === 'sources' && (
        <div className="grid">
          <div className="card">
            <h3>{editingSourceId ? 'Sửa nguồn Page' : 'Thêm nguồn Facebook Page / Group (Tự động nhận diện)'}</h3>
            <p style={{ color: 'var(--text-secondary)', marginTop: '0.5rem', fontSize: '0.85rem' }}>
              Bạn có thể dán lẫn lộn cả link Fanpage lẫn link Nhóm (Group) vào đây. Hệ thống sẽ tự động nhận diện đâu là Page, đâu là Group để lưu đúng bảng và nhớ mốc bài cào mỗi ngày.
            </p>
            {editingSourceId ? (
              <>
                <div className="form-group" style={{ marginTop: '1rem' }}>
                  <label className="form-label" htmlFor="edit-page-channel">ID kênh đích:</label>
                  <select
                    id="edit-page-channel"
                    className="form-input"
                    value={newSource.id_tiktok}
                    onChange={e => setNewSource({...newSource, id_tiktok: e.target.value})}
                  >
                    {uniqueChannels.map(ch => <option key={ch} value={ch}>{ch}</option>)}
                  </select>
                </div>
                <div className="form-group" style={{ marginTop: '1rem' }}>
                  <label className="form-label" htmlFor="edit-page-name">Tên Nguồn:</label>
                  <input id="edit-page-name" type="text" className="form-input" placeholder="VD: VTV24 News" value={newSource.source_name} onChange={e => setNewSource({...newSource, source_name: e.target.value})} />
                </div>
                <div className="form-group" style={{ marginTop: '1rem' }}>
                  <label className="form-label" htmlFor="edit-page-url">URL Page:</label>
                  <input id="edit-page-url" type="text" className="form-input" placeholder="VD: https://facebook.com/vtv24" value={newSource.source_url} onChange={e => setNewSource({...newSource, source_url: e.target.value})} autoCorrect="off" autoCapitalize="none" spellCheck={false} />
                </div>
              </>
            ) : (
              <>
                <fieldset style={{ border: '1px solid var(--border)', borderRadius: '10px', padding: '0.85rem', marginTop: '1rem' }}>
                  <legend style={{ padding: '0 0.5rem', fontSize: '0.88rem', fontWeight: 600 }}>
                    1. Chọn Kênh Đích ({selectedPageChannels.length} kênh đang chọn)
                  </legend>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                    {uniqueChannels.map(ch => {
                      const checked = selectedPageChannels.includes(ch);
                      const count = sources.filter(s => getFacebookChannelId(s) === ch).length;
                      return (
                        <label
                          key={ch}
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '0.4rem',
                            padding: '0.35rem 0.65rem',
                            borderRadius: '8px',
                            cursor: 'pointer',
                            fontSize: '0.83rem',
                            fontWeight: checked ? 600 : 400,
                            background: checked ? 'rgba(99, 102, 241, 0.22)' : 'rgba(255,255,255,0.05)',
                            border: checked ? '1px solid #6366f1' : '1px solid rgba(255,255,255,0.1)',
                          }}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => togglePageTargetChannel(ch)}
                          />
                          <span>{ch}</span>
                          <span style={{ fontSize: '0.75rem', opacity: 0.7 }}>({count})</span>
                        </label>
                      );
                    })}
                  </div>
                </fieldset>

                <div style={{ marginTop: '1rem' }}>
                  <span className="form-label" style={{ display: 'block', marginBottom: '0.5rem' }}>
                    2. Danh sách nguồn Facebook cần thêm (Tự nhận diện Page / Group):
                  </span>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                    {pageRows.map((row, idx) => {
                      const detectedType = detectFacebookUrlType(row.source_url);
                      return (
                        <div key={idx} style={{ display: 'grid', gridTemplateColumns: '1fr 1.4fr auto auto', gap: '0.5rem', alignItems: 'center' }}>
                          <input
                            type="text"
                            className="form-input"
                            placeholder={`Tên nguồn #${idx + 1} (tự lấy nếu để trống)`}
                            value={row.source_name}
                            onChange={e => updatePageRow(idx, 'source_name', e.target.value)}
                          />
                          <input
                            type="text"
                            className="form-input"
                            placeholder="Dán link Page hoặc link Group Facebook..."
                            value={row.source_url}
                            onChange={e => updatePageRow(idx, 'source_url', e.target.value)}
                            autoCorrect="off"
                            autoCapitalize="none"
                            spellCheck={false}
                          />
                          <span
                            style={{
                              fontSize: '0.74rem',
                              fontWeight: 600,
                              padding: '0.25rem 0.5rem',
                              borderRadius: '6px',
                              whiteSpace: 'nowrap',
                              background:
                                detectedType === 'group'
                                  ? 'rgba(99, 102, 241, 0.2)'
                                  : detectedType === 'page'
                                    ? 'rgba(16, 185, 129, 0.2)'
                                    : 'rgba(255,255,255,0.06)',
                              color:
                                detectedType === 'group'
                                  ? '#a5b4fc'
                                  : detectedType === 'page'
                                    ? '#6ee7b7'
                                    : 'var(--text-secondary)',
                            }}
                          >
                            {detectedType === 'group'
                              ? '👥 Group'
                              : detectedType === 'page'
                                ? '📄 Page'
                                : '🔗 Tự nhận diện'}
                          </span>
                          <button
                            type="button"
                            className="btn"
                            style={{ padding: '0.45rem', color: 'var(--danger)', background: 'transparent' }}
                            onClick={() => removePageRow(idx)}
                          >
                            <Trash2 size={16} />
                          </button>
                        </div>
                      );
                    })}
                    <div>
                      <button type="button" className="btn" style={{ padding: '0.35rem 0.75rem', fontSize: '0.82rem' }} onClick={addPageRow}>
                        <Plus size={15} /> Thêm dòng nguồn khác
                      </button>
                    </div>
                  </div>
                </div>
              </>
            )}
            <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', marginTop: '1rem', gap: '1rem' }}>
              <div className="form-group">
                <label className="form-label" htmlFor="page-max-hours">Max giờ:</label>
                <input id="page-max-hours" type="number" className="form-input" value={newSource.max_video_age_hours} onChange={e => setNewSource({...newSource, max_video_age_hours: parseInt(e.target.value) || 0})} />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="page-delogo">Toạ độ Delogo:</label>
                <input id="page-delogo" type="text" className="form-input" placeholder="x=683:y=231:w=280:h=85" value={newSource.delogo} onChange={e => setNewSource({...newSource, delogo: e.target.value})} autoCorrect="off" autoCapitalize="none" spellCheck={false} />
              </div>
            </div>
            <div className="form-group" style={{ marginTop: '1rem' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', cursor: 'pointer' }}>
                <input type="checkbox" checked={newSource.hide_chrome} onChange={e => setNewSource({...newSource, hide_chrome: e.target.checked})} />
                <span>Ẩn Chrome (chạy ngầm không hiển thị cửa sổ)</span>
              </label>
            </div>
            <div style={{ display: 'flex', gap: '0.75rem', marginTop: '1.25rem' }}>
              <button type="button" className="btn btn-primary" style={{ flex: 1, justifyContent: 'center' }} onClick={handleAddSource}>
                {editingSourceId ? <Save size={18} /> : <Plus size={18} />}
                {editingSourceId ? 'Lưu Page' : `Thêm nguồn Page cho ${selectedPageChannels.length} kênh`}
              </button>
              {editingSourceId && (
                <button type="button" className="btn" onClick={cancelEditSource}><X size={18} /> Hủy</button>
              )}
            </div>
          </div>

          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
              <h3>Nguồn Page đang theo dõi ({sources.length})</h3>
              <button type="button" className="btn" style={{ background: 'var(--sidebar-bg)' }} onClick={fetchSources}>
                <RefreshCw size={16} /> Làm mới
              </button>
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginTop: '0.85rem' }}>
              <button
                type="button"
                className={`btn ${pageFilterChannel === 'ALL' ? 'btn-primary' : ''}`}
                style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
                onClick={() => setPageFilterChannel('ALL')}
              >
                Tất cả ({sources.length})
              </button>
              {uniqueChannels.map(ch => {
                const count = sources.filter(s => getFacebookChannelId(s) === ch).length;
                return (
                  <button
                    key={ch}
                    type="button"
                    className={`btn ${pageFilterChannel === ch ? 'btn-primary' : ''}`}
                    style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
                    onClick={() => setPageFilterChannel(ch)}
                  >
                    {ch} ({count})
                  </button>
                );
              })}
            </div>

            <div style={{ marginTop: '1rem', overflowX: 'auto' }}>
              <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid var(--border)' }}>
                    <th style={{ padding: '0.5rem' }}>ID kênh đích</th>
                    <th style={{ padding: '0.5rem' }}>Tên Nguồn</th>
                    <th style={{ padding: '0.5rem' }}>URL</th>
                    <th style={{ padding: '0.5rem' }}>Mốc bài gần nhất</th>
                    <th style={{ padding: '0.5rem' }}>Max Giờ</th>
                    <th style={{ padding: '0.5rem' }}>Delogo</th>
                    <th style={{ padding: '0.5rem' }}>Ẩn Chrome</th>
                    <th style={{ padding: '0.5rem' }}>Hành động</th>
                  </tr>
                </thead>
                <tbody>
                  {sources
                    .filter(s => pageFilterChannel === 'ALL' || getFacebookChannelId(s) === pageFilterChannel)
                    .map(s => (
                    <tr key={s.id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                      <td style={{ padding: '0.5rem', fontWeight: 'bold' }}>{getFacebookChannelId(s)}</td>
                      <td style={{ padding: '0.5rem' }}>{s.source_name}</td>
                      <td style={{ padding: '0.5rem', color: 'var(--info)' }}>{s.source_url}</td>
                      <td style={{ padding: '0.5rem', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                        {s.last_video_id ? (
                          <span title={s.last_scan_at ? `Quét lúc: ${new Date(s.last_scan_at).toLocaleString('vi-VN')}` : ''}>
                            📌 <code>{s.last_video_id}</code>
                          </span>
                        ) : (
                          <span>Chưa quét</span>
                        )}
                      </td>
                      <td style={{ padding: '0.5rem' }}>{s.max_video_age_hours}</td>
                      <td style={{ padding: '0.5rem', color: 'var(--text-secondary)' }}>{s.delogo || 'Không'}</td>
                      <td style={{ padding: '0.5rem' }}>{s.hide_chrome ? 'Có' : 'Không'}</td>
                      <td style={{ padding: '0.5rem' }}>
                        <button type="button" className="btn" style={{ background: 'transparent', color: 'var(--info)', padding: '0.25rem' }} onClick={() => handleEditSource(s)}>
                          <Pencil size={16} />
                        </button>
                        <button type="button" className="btn" style={{ background: 'transparent', color: 'var(--danger)', padding: '0.25rem' }} onClick={() => handleDeleteSource(s.id)}>
                          <Trash2 size={16} />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {sources.length === 0 && (
                    <tr><td colSpan={8} style={{ padding: '1rem', textAlign: 'center', color: 'var(--text-secondary)' }}>Chưa có nguồn Page.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'groups' && (
        <FacebookGroupSourcesPanel
          sources={groupSources}
          channels={uniqueChannels}
          auth={facebookAuth}
          onRefresh={fetchGroupSources}
          onRefreshPages={fetchSources}
          onLogin={handleFacebookLogin}
        />
      )}

      {activeTab === 'group-review' && <FacebookGroupReviewPanel />}

      {activeTab === 'content' && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <h3>Chỉ đạo nội dung Facebook theo kênh đích</h3>
            <button className="btn btn-success" onClick={handleSaveChannelProfile} disabled={!selectedChannel}>
              <Save size={18} /> Lưu chỉ đạo
            </button>
          </div>
          <p style={{ color: 'var(--text-secondary)', marginBottom: '1rem', fontSize: '0.85rem' }}>
            Bộ chỉ đạo này dùng chung với kho chỉ đạo của Tool TikTok theo ID kênh đích. Với Facebook hiện tại, các link tổng hợp sẽ mặc định dùng kênh Adsup News: Adsupnews.
          </p>
          <div className="form-group" style={{ marginBottom: '1rem' }}>
            <label className="form-label">Chọn ID kênh đích:</label>
            <select className="form-select" value={selectedChannel} onChange={e => handleChannelSelect(e.target.value)}>
              <option value="">-- Chọn kênh --</option>
              {uniqueChannels.map(ch => <option key={ch} value={ch}>{ch}</option>)}
            </select>
          </div>
          {selectedChannel && (
            <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))' }}>
              <div className="form-group">
                <label className="form-label">Tên/định vị kênh:</label>
                <input className="form-input" value={channelProfile.channel_name} onChange={e => handleProfileUpdate('channel_name', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Chủ đề chính:</label>
                <input className="form-input" value={channelProfile.topic} onChange={e => handleProfileUpdate('topic', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Mục tiêu chính:</label>
                <select className="form-select" value={channelProfile.primary_goal} onChange={e => handleProfileUpdate('primary_goal', e.target.value)}>
                  <option value="view">Tăng view</option>
                  <option value="follow">Tăng follow</option>
                  <option value="comment">Kéo bình luận</option>
                  <option value="share">Kéo chia sẻ</option>
                  <option value="lead">Kéo inbox/lead</option>
                  <option value="traffic">Kéo traffic</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Độ dài video:</label>
                <select className="form-select" value={channelProfile.video_length} onChange={e => handleProfileUpdate('video_length', e.target.value)}>
                  <option value="38-42s">38-42s (khoảng 40s)</option>
                  <option value="30-45s">30-45s</option>
                  <option value="45-60s">45-60s</option>
                  <option value="60-90s">60-90s</option>
                  <option value="90-120s">90-120s</option>
                </select>
              </div>
              <div className="form-group" style={{ gridColumn: '1 / -1' }}>
                <label className="form-label">Tệp người xem:</label>
                <textarea className="form-input" style={{ minHeight: '80px' }} value={channelProfile.audience} onChange={e => handleProfileUpdate('audience', e.target.value)} />
              </div>
              <div className="form-group" style={{ gridColumn: '1 / -1' }}>
                <label className="form-label">Lời hứa nội dung:</label>
                <textarea className="form-input" style={{ minHeight: '80px' }} value={channelProfile.content_promise} onChange={e => handleProfileUpdate('content_promise', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Giọng văn/phong cách:</label>
                <input className="form-input" value={channelProfile.tone_style} onChange={e => handleProfileUpdate('tone_style', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Format lặp lại:</label>
                <input className="form-input" value={channelProfile.format_style} onChange={e => handleProfileUpdate('format_style', e.target.value)} />
              </div>
              <div className="form-group" style={{ gridColumn: '1 / -1' }}>
                <label className="form-label">Kiểu hook phù hợp:</label>
                <textarea className="form-input" style={{ minHeight: '80px' }} value={channelProfile.hook_style} onChange={e => handleProfileUpdate('hook_style', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Ưu tiên chọn nguồn/video:</label>
                <input className="form-input" value={channelProfile.source_preference} onChange={e => handleProfileUpdate('source_preference', e.target.value)} placeholder="VD: ưu tiên video có conflict, cảm xúc mạnh, hành động rõ" />
              </div>
              <div className="form-group">
                <label className="form-label">Cách kéo bình luận:</label>
                <input className="form-input" value={channelProfile.comment_strategy} onChange={e => handleProfileUpdate('comment_strategy', e.target.value)} placeholder="VD: kết bằng câu hỏi chọn phe hoặc hỏi trải nghiệm cá nhân" />
              </div>
              <div className="form-group" style={{ gridColumn: '1 / -1' }}>
                <label className="form-label">Điều cần tránh:</label>
                <textarea className="form-input" style={{ minHeight: '80px' }} value={channelProfile.avoid} onChange={e => handleProfileUpdate('avoid', e.target.value)} />
              </div>
              <div className="form-group" style={{ gridColumn: '1 / -1' }}>
                <label className="form-label">Ví dụ từng hiệu quả:</label>
                <textarea className="form-input" style={{ minHeight: '100px' }} value={channelProfile.winning_examples} onChange={e => handleProfileUpdate('winning_examples', e.target.value)} />
              </div>
              <div className="form-group" style={{ gridColumn: '1 / -1' }}>
                <label className="form-label">Chỉ đạo tùy biến thêm:</label>
                <textarea className="form-input" style={{ minHeight: '110px' }} value={channelProfile.custom_instruction} onChange={e => handleProfileUpdate('custom_instruction', e.target.value)} placeholder="Quy tắc riêng: từ cấm dùng, cách xưng hô, cấu trúc câu, tiêu chuẩn chọn video..." />
              </div>
            </div>
          )}
        </div>
      )}

      {activeTab === 'display' && (
        <div>
          <div className="channel-select-bar">
            <label>🎯 Chọn kênh:</label>
            <select className="form-select" value={selectedChannel} onChange={e => handleChannelSelect(e.target.value)}>
              <option value="">-- Chọn kênh --</option>
              {uniqueChannels.map(ch => <option key={ch} value={ch}>{ch}</option>)}
            </select>
            <button className="btn btn-success" onClick={handleSaveChannelProfile} disabled={!selectedChannel}>
              <Save size={18} /> Lưu Cấu Hình
            </button>
          </div>

          {!selectedChannel ? (
            <div className="card">
              <p style={{ color: 'var(--text-secondary)', margin: 0 }}>👆 Hãy chọn kênh để căn chỉnh chữ trên video Facebook.</p>
            </div>
          ) : (
            <div className="visual-editors-grid">
              <TitlePositionEditor
                channelId={selectedChannel}
                label="🎬 Frame Title — Căn text Tiêu đề (Mở đầu)"
                frameUrl={`/api/article/channel-image/${encodeURIComponent(selectedChannel)}/frame_intro.png`}
                sampleText="Tiêu đề Facebook mẫu nhiều dòng để căn chỉnh đẹp"
                yStart={facebookIntroY}
                yEnd={Number(channelConfig.text_y2 || facebookIntroY + 0.14)}
                xOffset={facebookTitleXOffset}
                boxWidth={facebookTitleWidth}
                fontSize={facebookTitleSize}
                color={String(channelConfig.text_color || '#ffffff')}
                strokeWidth={Number(channelConfig.text_stroke ?? 0)}
                strokeColor={String(channelConfig.text_stroke_color || '#000000')}
                textAlign={(channelConfig.text_align as 'left' | 'center' | 'right') || 'center'}
                fontFilename={String(channelConfig.text_font || 'RobotoCondensed-Bold.ttf')}
                onChange={(updates) => handleFacebookTitleEditorChange(updates, 'intro')}
              />

              <TitlePositionEditor
                channelId={selectedChannel}
                label="📝 Frame Content — Căn text Tiêu đề (Nội dung)"
                frameUrl={`/api/article/channel-image/${encodeURIComponent(selectedChannel)}/frame_content.png`}
                sampleText="Tiêu đề Facebook mẫu hiển thị ở phần nội dung"
                yStart={facebookContentY}
                xOffset={facebookTitleXOffset}
                boxWidth={facebookTitleWidth}
                fontSize={facebookTitleSize}
                color={String(channelConfig.text_color || '#ffffff')}
                strokeWidth={Number(channelConfig.text_stroke ?? 0)}
                strokeColor={String(channelConfig.text_stroke_color || '#000000')}
                textAlign={(channelConfig.text_align as 'left' | 'center' | 'right') || 'center'}
                fontFilename={String(channelConfig.text_font || 'RobotoCondensed-Bold.ttf')}
                extraHeaderAction={
                  rawContentY > 0 ? (
                    <button
                      type="button"
                      onClick={() => handleConfigField('text_y_content', 0)}
                      title="Đặt lại vị trí Y Frame Content về tự động (thấp hơn Frame Title)"
                      style={{
                        padding: '3px 8px',
                        borderRadius: '6px',
                        fontSize: '11px',
                        fontWeight: 600,
                        border: '1px solid #cbd5e1',
                        background: '#ffffff',
                        color: '#334155',
                        cursor: 'pointer',
                      }}
                    >
                      ↺ Tự động Y
                    </button>
                  ) : null
                }
                onChange={(updates) => handleFacebookTitleEditorChange(updates, 'content')}
              />
            </div>
          )}
        </div>
      )}

      {activeTab === 'prompt' && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <h3>Chỉnh sửa Prompt Kịch Bản Facebook</h3>
            <button className="btn btn-primary" onClick={handleSavePrompt}>
              <Save size={18} /> Lưu Prompt
            </button>
          </div>
          <p style={{ color: 'var(--text-secondary)', marginBottom: '1rem' }}>
            Nội dung này sẽ được gửi kèm bài đăng cho ChatGPT để phân tích kịch bản. Lưu ý: Không thay đổi cấu trúc trả về bắt buộc nếu có định nghĩa JSON.
          </p>
          <textarea
            className="form-input"
            style={{ width: '100%', minHeight: '520px', fontFamily: 'monospace', fontSize: '14px', lineHeight: '1.5', padding: '1rem' }}
            value={promptContent}
            onChange={(e) => setPromptContent(e.target.value)}
            placeholder="Đang tải prompt..."
          />
        </div>
      )}

      {activeTab === 'voice' && (
        <div className="card">
          <h3>Cài đặt Voice ID mặc định (Toàn cục)</h3>
          <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', marginTop: '1.5rem', gap: '1rem' }}>
            <div className="form-group">
              <label className="form-label">Tích cực:</label>
              <input className="form-input" value={voiceConfig['Tích cực'] || ''} onChange={e => handleVoiceConfigChange('Tích cực', e.target.value)} />
            </div>
            <div className="form-group">
              <label className="form-label">Trung tính:</label>
              <input className="form-input" value={voiceConfig['Trung tính'] || ''} onChange={e => handleVoiceConfigChange('Trung tính', e.target.value)} />
            </div>
            <div className="form-group">
              <label className="form-label">Cảnh báo:</label>
              <input className="form-input" value={voiceConfig['Cảnh báo'] || ''} onChange={e => handleVoiceConfigChange('Cảnh báo', e.target.value)} />
            </div>
            <div className="form-group">
              <label className="form-label">Đồng cảm:</label>
              <input className="form-input" value={voiceConfig['Đồng cảm'] || ''} onChange={e => handleVoiceConfigChange('Đồng cảm', e.target.value)} />
            </div>
          </div>
          <button className="btn btn-primary" style={{ background: 'var(--success)', marginTop: '1.5rem', width: '100%', justifyContent: 'center' }} onClick={handleSaveVoiceConfig}>
            <Save size={18} /> Lưu Cấu Hình Voice
          </button>
        </div>
      )}
    </div>
  );
}
