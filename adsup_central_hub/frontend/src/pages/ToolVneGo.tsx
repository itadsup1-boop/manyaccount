import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import {
  Play,
  Square,
  RefreshCw,
  Save,
  Search,
  ExternalLink,
  CheckCircle2,
  Clock,
  Sliders,
  History,
  Workflow,
  Sparkles,
} from 'lucide-react';
import ToolPageHeader from '../components/ui/ToolPageHeader';

interface NewsSourceOption {
  id: string;
  label: string;
  url: string;
}

interface CategoryOption {
  slug: string;
  label: string;
  url: string;
}

interface VneGoConfig {
  enabled_sources: string[];
  enabled_categories: string[];
  enabled_channels: string[];
  edit_mode: 'auto' | 'full_ai_voiceover' | 'hook_then_original' | 'intro_frame_body_clean_ai_voice';
  only_today: boolean;
  max_age_days: number;
  min_duration_sec: number;
  max_duration_sec: number;
  max_scrolls_per_feed: number;
  max_videos_per_run: number;
  interval_minutes: number;
  use_ai_router: boolean;
}

interface PreviewItem {
  source_portal?: string;
  source_label?: string;
  vid: string;
  aid: string;
  title: string;
  category: string;
  duration: number;
  time_post: string;
  url: string;
  status: string;
  skip_reason?: string;
  routed_channel: string;
  route_confidence: number;
  route_method: string;
  route_reason: string;
  hd_m3u8?: string;
}

interface HistoryItem {
  source_portal?: string;
  source_label?: string;
  vid: string;
  aid: string;
  title: string;
  category: string;
  time_post: string;
  duration: number;
  url: string;
  status: string;
  routed_channel: string;
  route_reason?: string;
  drive_link?: string;
  sheet_row?: number;
  processed_at?: string;
}

const CHANNEL_BADGE_COLORS: Record<string, { bg: string; color: string }> = {
  Adsupnews: { bg: '#dbeafe', color: '#1d4ed8' },
  adsup_sport: { bg: '#dcfce7', color: '#15803d' },
  'gbn.car.24h': { bg: '#fef3c7', color: '#b45309' },
  showbiz124h: { bg: '#fce7f3', color: '#be185d' },
  taichinh24444h: { bg: '#ede9fe', color: '#6d28d9' },
  tintucthammy24h: { bg: '#ffe4e6', color: '#be123c' },
};

const DEFAULT_SOURCES: NewsSourceOption[] = [
  { id: 'vnego', label: 'VnExpress VNE-GO', url: 'https://vnexpress.net/vne-go' },
  { id: 'dantri_dt360', label: 'Dân Trí DT360', url: 'https://dantri.com.vn/dt360.htm' },
  { id: 'tuoitre_video', label: 'Tuổi Trẻ Video', url: 'https://tuoitre.vn/video.htm' },
];

const DEFAULT_CFG: VneGoConfig = {
  enabled_sources: ['vnego', 'dantri_dt360', 'tuoitre_video'],
  enabled_categories: ['discover', 'trong-nuoc', 'quoc-te', 'giai-thich', 'cong-nghe', 'doi-song', 'the-thao', 'giai-tri'],
  enabled_channels: ['Adsupnews', 'adsup_sport', 'gbn.car.24h', 'showbiz124h', 'taichinh24444h', 'tintucthammy24h'],
  edit_mode: 'intro_frame_body_clean_ai_voice',
  only_today: true,
  max_age_days: 0,
  min_duration_sec: 12,
  max_duration_sec: 240,
  max_scrolls_per_feed: 8,
  max_videos_per_run: 5,
  interval_minutes: 45,
  use_ai_router: true,
};

export default function ToolVneGo() {
  const location = useLocation();
  const [activeTab, setActiveTab] = useState<'pipeline' | 'config' | 'history'>('pipeline');
  const [config, setConfig] = useState<VneGoConfig>(DEFAULT_CFG);
  const [allSources, setAllSources] = useState<NewsSourceOption[]>(DEFAULT_SOURCES);
  const [allCategories, setAllCategories] = useState<CategoryOption[]>([]);
  const [allChannels, setAllChannels] = useState<string[]>(DEFAULT_CFG.enabled_channels);
  const [status, setStatus] = useState<{ is_running: boolean; pid?: number | null; logs: string[] }>({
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
      const res = await fetch('/api/vnego/config', { cache: 'no-store' });
      const data = await res.json();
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
      const res = await fetch('/api/vnego/status', { cache: 'no-store' });
      const data = await res.json();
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
      const res = await fetch('/api/vnego/history?limit=100', { cache: 'no-store' });
      const data = await res.json();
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
      const res = await fetch('/api/vnego/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config),
      });
      const data = await res.json();
      if (res.ok && data.status === 'success') {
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
      const res = await fetch('/api/vnego/preview', { method: 'POST' });
      const data = await res.json();
      if (res.ok && data.status === 'success') {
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
    const endpoint = loopMode ? '/api/vnego/start' : '/api/vnego/start_once';
    const res = await fetch(endpoint, { method: 'POST' });
    const data = await res.json();
    if (data.status === 'error') {
      alert(data.message);
    }
    fetchStatus();
  };

  const handleStop = async () => {
    await fetch('/api/vnego/stop', { method: 'POST' });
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
      const res = await fetch('/api/vnego/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(nextCfg),
      });
      const data = await res.json();
      if (res.ok && data.config) setConfig(data.config);
    } catch (err) {
      console.error(err);
    }
  };

  const getSourceStyle = (portal?: string) => {
    if (portal === 'dantri_dt360') {
      return { bg: '#f0fdfa', badgeBg: '#ccfbf1', color: '#0f766e', border: '#99f6e4', strongBorder: '#0d9488', short: 'DT360' };
    }
    if (portal === 'tuoitre_video') {
      return { bg: '#eff6ff', badgeBg: '#dbeafe', color: '#1d4ed8', border: '#bfdbfe', strongBorder: '#2563eb', short: 'Tuổi Trẻ' };
    }
    return { bg: '#fef2f2', badgeBg: '#fee2e2', color: '#b91c1c', border: '#fecaca', strongBorder: '#dc2626', short: 'VNE-GO' };
  };

  const renderSourceBadge = (portal?: string, label?: string) => {
    const st = getSourceStyle(portal);
    return (
      <span
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          padding: '2px 8px',
          borderRadius: 999,
          fontSize: 11,
          fontWeight: 700,
          background: st.badgeBg,
          color: st.color,
          whiteSpace: 'nowrap',
        }}
      >
        {portal === 'dantri_dt360' || portal === 'tuoitre_video' || !label || label === 'VnExpress VNE-GO' ? st.short : label}
      </span>
    );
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

  const renderChannelBadge = (ch: string) => {
    if (!ch) return <span style={{ color: '#94a3b8', fontSize: 12 }}>—</span>;
    const style = CHANNEL_BADGE_COLORS[ch] || { bg: '#e2e8f0', color: '#334155' };
    return (
      <span
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          padding: '3px 9px',
          borderRadius: 999,
          fontSize: 12,
          fontWeight: 700,
          background: style.bg,
          color: style.color,
        }}
      >
        {ch}
      </span>
    );
  };

  const renderStatusPill = (st: string) => {
    const map: Record<string, { label: string; bg: string; color: string }> = {
      ready: { label: 'Sẵn sàng làm', bg: '#dcfce7', color: '#15803d' },
      done: { label: 'Hoàn tất', bg: '#dcfce7', color: '#15803d' },
      already_done: { label: 'Đã làm', bg: '#e2e8f0', color: '#475569' },
      duplicate_story: { label: 'Trùng bài báo', bg: '#fef3c7', color: '#b45309' },
      duplicate_video: { label: 'Trùng video', bg: '#fef3c7', color: '#b45309' },
      duplicate: { label: 'Trùng lặp', bg: '#fef3c7', color: '#b45309' },
      skip: { label: 'Bỏ qua', bg: '#f1f5f9', color: '#64748b' },
      skipped: { label: 'Bỏ qua', bg: '#f1f5f9', color: '#64748b' },
      failed: { label: 'Lỗi', bg: '#fee2e2', color: '#b91c1c' },
    };
    const info = map[st] || { label: st, bg: '#f1f5f9', color: '#334155' };
    return (
      <span
        style={{
          display: 'inline-block',
          padding: '2px 8px',
          borderRadius: 999,
          fontSize: 11,
          fontWeight: 700,
          background: info.bg,
          color: info.color,
        }}
      >
        {info.label}
      </span>
    );
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      <ToolPageHeader
        title="Video Của Nhà Báo"
        description="Tổng hợp nguồn video ngắn từ các tòa soạn báo điện tử (VnExpress VNE-GO, Dân Trí DT360...) — tự lọc video mới, chống trùng 4 lớp và phân luồng vào 6 kênh."
        status={
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '6px 12px',
              borderRadius: 999,
              fontSize: 12,
              fontWeight: 700,
              background: status.is_running ? '#dcfce7' : '#f1f5f9',
              color: status.is_running ? '#15803d' : '#475569',
              border: '1px solid #e2e8f0',
            }}
          >
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                background: status.is_running ? '#16a34a' : '#94a3b8',
              }}
            />
            {status.is_running ? `Đang chạy (PID ${status.pid})` : 'Đang chờ'}
          </span>
        }
      />

      {/* Nguồn báo điện tử */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          flexWrap: 'wrap',
          padding: '10px 14px',
          background: '#ffffff',
          border: '1px solid var(--border)',
          borderRadius: 12,
        }}
      >
        <span style={{ fontSize: 12, fontWeight: 700, color: '#475569', textTransform: 'uppercase', letterSpacing: '0.03em' }}>
          Nguồn nhà báo:
        </span>
        {allSources.map((src) => {
          const active = (config.enabled_sources || []).includes(src.id);
          const st = getSourceStyle(src.id);
          return (
            <button
              key={src.id}
              type="button"
              onClick={() => quickToggleSourceAndSave(src.id)}
              title={`Bấm để bật/tắt nguồn ${src.label} (${src.url})`}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '5px 12px',
                borderRadius: 999,
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: active ? st.bg : '#f8fafc',
                color: active ? st.color : '#94a3b8',
                border: active ? `1px solid ${st.border}` : '1px solid #e2e8f0',
                transition: 'all 0.15s ease',
              }}
            >
              {active ? '●' : '○'} {src.label}
            </button>
          );
        })}
        <span style={{ fontSize: 12, color: '#94a3b8' }}>
          (Bấm vào từng nguồn để bật/tắt trực tiếp)
        </span>
      </div>

      {/* Tabs */}
      <div style={{ display: 'flex', gap: 8, borderBottom: '1px solid var(--border)', paddingBottom: 8 }}>
        {[
          { id: 'pipeline', label: 'Pipeline & Quét thử', icon: Workflow },
          { id: 'config', label: 'Cấu hình Chuyên mục & Phân kênh', icon: Sliders },
          { id: 'history', label: `Lịch sử đã làm (${historyItems.length})`, icon: History },
        ].map((t) => {
          const Icon = t.icon;
          const active = activeTab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setActiveTab(t.id as any);
                if (t.id === 'history') fetchHistory();
              }}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: active ? '1px solid #4f46e5' : '1px solid transparent',
                background: active ? '#eef2ff' : 'transparent',
                color: active ? '#4338ca' : '#475569',
                fontWeight: active ? 700 : 600,
                fontSize: 13,
                cursor: 'pointer',
              }}
            >
              <Icon size={15} /> {t.label}
            </button>
          );
        })}
      </div>

      {/* TAB 1: PIPELINE */}
      {activeTab === 'pipeline' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div className="card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 16 }}>Điều khiển Pipeline Video Nhà Báo</h3>
              <p style={{ margin: '4px 0 0', fontSize: 13, color: 'var(--text-secondary)' }}>
                Đang bật <strong>{(config.enabled_sources || []).length}</strong> nguồn báo · Kiểu dựng:{' '}
                <strong>
                  {config.edit_mode === 'intro_frame_body_clean_ai_voice'
                    ? 'Intro có Frame + Body video sạch dùng Voice Script AI'
                    : config.edit_mode === 'hook_then_original'
                      ? 'Hook AI + Tiếng gốc'
                      : config.edit_mode === 'full_ai_voiceover'
                        ? 'Full Frame + Voice AI'
                        : 'Tự động (Full Frame + Voice AI)'}
                </strong>{' '}
                · Phạm vi: <strong>{config.max_age_days > 0 ? `${config.max_age_days} ngày gần nhất` : 'Chỉ hôm nay'}</strong> · Tối đa <strong>{config.max_videos_per_run}</strong> bài/lượt.
              </p>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn"
                onClick={handlePreview}
                disabled={previewLoading}
                style={{ background: '#f8fafc', border: '1px solid #cbd5e1', color: '#0f172a' }}
              >
                <Search size={16} /> {previewLoading ? 'Đang quét các nguồn báo...' : 'Quét thử & Xem phân kênh'}
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => handleStart(false)}
                disabled={status.is_running}
              >
                <Play size={16} /> Chạy 1 lượt ngay
              </button>
              <button
                type="button"
                className="btn btn-success"
                onClick={() => handleStart(true)}
                disabled={status.is_running}
              >
                <Clock size={16} /> Chạy tự động ({config.interval_minutes}p/lần)
              </button>
              {status.is_running && (
                <button
                  type="button"
                  className="btn"
                  onClick={handleStop}
                  style={{ background: '#fee2e2', color: '#b91c1c', border: '1px solid #fecaca' }}
                >
                  <Square size={16} /> Dừng
                </button>
              )}
            </div>
          </div>

          {/* Preview Results Table */}
          {previewItems.length > 0 && (
            <div className="card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
                <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Sparkles size={16} color="#4f46e5" /> Kết quả quét thử trong ngày ({previewItems.length} video)
                </h3>
                <span style={{ fontSize: 12, color: '#64748b' }}>
                  Sẵn sàng: <strong>{previewItems.filter((x) => x.status === 'ready').length}</strong> · Trùng/Đã làm:{' '}
                  <strong>{previewItems.filter((x) => x.status !== 'ready').length}</strong>
                </span>
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid #e2e8f0', textAlign: 'left', color: '#64748b' }}>
                      <th style={{ padding: '8px 10px' }}>Nguồn</th>
                      <th style={{ padding: '8px 10px' }}>Tiêu đề video</th>
                      <th style={{ padding: '8px 10px' }}>Mục gốc</th>
                      <th style={{ padding: '8px 10px' }}>Thời gian</th>
                      <th style={{ padding: '8px 10px' }}>Độ dài</th>
                      <th style={{ padding: '8px 10px' }}>Xếp vào kênh</th>
                      <th style={{ padding: '8px 10px' }}>Trạng thái & Lý do phân tích</th>
                    </tr>
                  </thead>
                  <tbody>
                    {previewItems.map((item) => (
                      <tr key={`${item.source_portal || 'vnego'}-${item.vid || item.aid}`} style={{ borderBottom: '1px solid #f1f5f9' }}>
                        <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                          {renderSourceBadge(item.source_portal, item.source_label)}
                        </td>
                        <td style={{ padding: '9px 10px', maxWidth: 340 }}>
                          <a
                            href={item.url}
                            target="_blank"
                            rel="noreferrer"
                            style={{ color: '#0f172a', fontWeight: 600, textDecoration: 'none' }}
                          >
                            {item.title} <ExternalLink size={11} style={{ display: 'inline', marginLeft: 3 }} />
                          </a>
                        </td>
                        <td style={{ padding: '9px 10px', whiteSpace: 'nowrap', color: '#475569' }}>{item.category}</td>
                        <td style={{ padding: '9px 10px', whiteSpace: 'nowrap', color: '#475569' }}>{item.time_post}</td>
                        <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>{item.duration}s</td>
                        <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>{renderChannelBadge(item.routed_channel)}</td>
                        <td style={{ padding: '9px 10px' }}>
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                            <div>{renderStatusPill(item.status)}</div>
                            <span style={{ fontSize: 12, color: '#64748b' }}>
                              {item.skip_reason || item.route_reason}
                            </span>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Live Log Terminal */}
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
              <h3 style={{ margin: 0, fontSize: 15 }}>Nhật ký chạy realtime</h3>
              <button
                type="button"
                onClick={fetchStatus}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  padding: '4px 10px',
                  borderRadius: 6,
                  border: '1px solid #cbd5e1',
                  background: '#fff',
                  fontSize: 12,
                  cursor: 'pointer',
                }}
              >
                <RefreshCw size={12} /> Làm mới
              </button>
            </div>
            <pre
              style={{
                background: '#0f172a',
                color: '#e2e8f0',
                padding: 14,
                borderRadius: 10,
                minHeight: 240,
                maxHeight: 420,
                overflowY: 'auto',
                fontSize: 12,
                lineHeight: 1.55,
                margin: 0,
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}
            >
              {status.logs.length
                ? status.logs.join('\n')
                : 'Chưa có log. Bấm "Quét thử & Xem phân kênh" hoặc "Chạy 1 lượt ngay" để bắt đầu.'}
            </pre>
          </div>
        </div>
      )}

      {/* TAB 2: CONFIG */}
      {activeTab === 'config' && (
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <h3 style={{ margin: 0 }}>Cấu hình Nguồn Báo & Bộ định tuyến 6 kênh</h3>
              <p style={{ margin: '4px 0 0', fontSize: 13, color: 'var(--text-secondary)' }}>
                Bật/tắt từng tòa soạn báo điện tử, chọn chuyên mục, bộ lọc thời gian/độ dài và danh sách kênh nhận video tự động.
              </p>
            </div>
            <button type="button" className="btn btn-success" onClick={handleSaveConfig} disabled={saving}>
              <Save size={16} /> {saving ? 'Đang lưu...' : 'Lưu Cấu Hình'}
            </button>
          </div>

          {/* News Sources */}
          <div>
            <label className="form-label" style={{ display: 'block', marginBottom: 8 }}>
              0. Nguồn báo điện tử đang bật:
            </label>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {allSources.map((src) => {
                const active = (config.enabled_sources || []).includes(src.id);
                const st = getSourceStyle(src.id);
                return (
                  <button
                    key={src.id}
                    type="button"
                    onClick={() => toggleSource(src.id)}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '8px 14px',
                      borderRadius: 8,
                      border: active ? `1px solid ${st.strongBorder}` : '1px solid #cbd5e1',
                      background: active ? st.bg : '#ffffff',
                      color: active ? st.color : '#475569',
                      fontWeight: active ? 700 : 500,
                      fontSize: 13,
                      cursor: 'pointer',
                    }}
                  >
                    {active && <CheckCircle2 size={14} />} {src.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Categories */}
          <div>
            <label className="form-label" style={{ display: 'block', marginBottom: 8 }}>
              1. Chuyên mục VNE-GO được quét (bỏ qua Podcast):
            </label>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {allCategories.map((cat) => {
                const active = config.enabled_categories.includes(cat.slug);
                return (
                  <button
                    key={cat.slug}
                    type="button"
                    onClick={() => toggleCategory(cat.slug)}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '7px 12px',
                      borderRadius: 8,
                      border: active ? '1px solid #4f46e5' : '1px solid #cbd5e1',
                      background: active ? '#eef2ff' : '#ffffff',
                      color: active ? '#4338ca' : '#475569',
                      fontWeight: active ? 700 : 500,
                      fontSize: 13,
                      cursor: 'pointer',
                    }}
                  >
                    {active && <CheckCircle2 size={14} />} {cat.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Target Channels */}
          <div>
            <label className="form-label" style={{ display: 'block', marginBottom: 8 }}>
              2. Các kênh đích cho phép tự động phân luồng nội dung:
            </label>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {allChannels.map((ch) => {
                const active = config.enabled_channels.includes(ch);
                return (
                  <button
                    key={ch}
                    type="button"
                    onClick={() => toggleChannel(ch)}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '7px 12px',
                      borderRadius: 8,
                      border: active ? '1px solid #059669' : '1px solid #cbd5e1',
                      background: active ? '#ecfdf5' : '#ffffff',
                      color: active ? '#047857' : '#475569',
                      fontWeight: active ? 700 : 500,
                      fontSize: 13,
                      cursor: 'pointer',
                    }}
                  >
                    {active && <CheckCircle2 size={14} />} {ch}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Numeric & Mode Settings */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 14 }}>
            <div className="form-group">
              <label className="form-label">Chế độ dựng video:</label>
              <select
                className="form-select"
                value={config.edit_mode}
                onChange={(e) => setConfig({ ...config, edit_mode: e.target.value as any })}
              >
                <option value="intro_frame_body_clean_ai_voice">
                  Intro có Frame + Body video gốc sạch ghép Voice Script AI
                </option>
                <option value="auto">Tự động như Facebook (Voice AI + Full Frame, tự fallback Hook + Tiếng gốc)</option>
                <option value="full_ai_voiceover">Luôn Voice AI viết lại bản tin + Full Frame</option>
                <option value="hook_then_original">Luôn Hook AI + Giữ nguyên tiếng gốc VnExpress</option>
              </select>
            </div>

            <div className="form-group">
              <label className="form-label">Độ dài tối thiểu (giây):</label>
              <input
                type="number"
                className="form-input"
                min={5}
                max={120}
                value={config.min_duration_sec}
                onChange={(e) => setConfig({ ...config, min_duration_sec: parseInt(e.target.value, 10) || 12 })}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Độ dài tối đa (giây):</label>
              <input
                type="number"
                className="form-input"
                min={30}
                max={900}
                value={config.max_duration_sec}
                onChange={(e) => setConfig({ ...config, max_duration_sec: parseInt(e.target.value, 10) || 240 })}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Số video tối đa mỗi lượt:</label>
              <input
                type="number"
                className="form-input"
                min={1}
                max={30}
                value={config.max_videos_per_run}
                onChange={(e) => setConfig({ ...config, max_videos_per_run: parseInt(e.target.value, 10) || 5 })}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Số lần cuộn mỗi chuyên mục:</label>
              <input
                type="number"
                className="form-input"
                min={2}
                max={25}
                value={config.max_scrolls_per_feed}
                onChange={(e) => setConfig({ ...config, max_scrolls_per_feed: parseInt(e.target.value, 10) || 8 })}
              />
            </div>

            <div className="form-group">
              <label className="form-label">Phạm vi thời gian lấy video:</label>
              <select
                className="form-select"
                value={config.max_age_days || 0}
                onChange={(e) => {
                  const days = parseInt(e.target.value, 10) || 0;
                  setConfig({ ...config, max_age_days: days, only_today: days === 0 });
                }}
              >
                <option value={0}>Chỉ lấy video trong ngày hôm nay</option>
                <option value={2}>2 ngày gần nhất</option>
                <option value={3}>3 ngày gần nhất</option>
                <option value={5}>5 ngày gần nhất</option>
                <option value={7}>7 ngày gần nhất</option>
              </select>
            </div>

            <div className="form-group">
              <label className="form-label">Chu kỳ chạy tự động (phút):</label>
              <input
                type="number"
                className="form-input"
                min={10}
                max={720}
                value={config.interval_minutes}
                onChange={(e) => setConfig({ ...config, interval_minutes: parseInt(e.target.value, 10) || 45 })}
              />
            </div>
          </div>

          <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={config.only_today}
                onChange={(e) => setConfig({ ...config, only_today: e.target.checked })}
              />
              Chỉ lấy video đăng trong ngày hôm nay (bỏ qua tin cũ hôm qua trở về trước)
            </label>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={config.use_ai_router}
                onChange={(e) => setConfig({ ...config, use_ai_router: e.target.checked })}
              />
              Dùng Gemini AI hỗ trợ phân loại kênh đối với video đa chủ đề
            </label>
          </div>
        </div>
      )}

      {/* TAB 3: HISTORY */}
      {activeTab === 'history' && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <h3 style={{ margin: 0, fontSize: 15 }}>Lịch sử video nhà báo đã xử lý</h3>
            <button
              type="button"
              onClick={fetchHistory}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                padding: '5px 10px',
                borderRadius: 6,
                border: '1px solid #cbd5e1',
                background: '#fff',
                fontSize: 12,
                cursor: 'pointer',
              }}
            >
              <RefreshCw size={12} /> Làm mới
            </button>
          </div>
          {historyItems.length === 0 ? (
            <p style={{ color: '#64748b', fontSize: 13 }}>Chưa có video nào được xử lý.</p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                <thead>
                  <tr style={{ borderBottom: '1px solid #e2e8f0', textAlign: 'left', color: '#64748b' }}>
                    <th style={{ padding: '8px 10px' }}>Nguồn</th>
                    <th style={{ padding: '8px 10px' }}>Tiêu đề</th>
                    <th style={{ padding: '8px 10px' }}>Mục gốc</th>
                    <th style={{ padding: '8px 10px' }}>Kênh đích</th>
                    <th style={{ padding: '8px 10px' }}>Trạng thái</th>
                    <th style={{ padding: '8px 10px' }}>Drive / Sheet</th>
                    <th style={{ padding: '8px 10px' }}>Lý do phân kênh</th>
                  </tr>
                </thead>
                <tbody>
                  {historyItems.map((row, idx) => (
                    <tr key={`${row.source_portal || 'vnego'}-${row.vid || row.aid}-${idx}`} style={{ borderBottom: '1px solid #f1f5f9' }}>
                      <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                        {renderSourceBadge(row.source_portal, row.source_label)}
                      </td>
                      <td style={{ padding: '9px 10px', maxWidth: 320 }}>
                        <a href={row.url} target="_blank" rel="noreferrer" style={{ color: '#0f172a', fontWeight: 600, textDecoration: 'none' }}>
                          {row.title}
                        </a>
                      </td>
                      <td style={{ padding: '9px 10px', whiteSpace: 'nowrap', color: '#475569' }}>{row.category}</td>
                      <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>{renderChannelBadge(row.routed_channel)}</td>
                      <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>{renderStatusPill(row.status)}</td>
                      <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                        {row.drive_link ? (
                          <a href={row.drive_link} target="_blank" rel="noreferrer" style={{ color: '#2563eb', fontWeight: 600 }}>
                            Drive {row.sheet_row ? `(Sheet #${row.sheet_row})` : ''}
                          </a>
                        ) : (
                          <span style={{ color: '#94a3b8' }}>—</span>
                        )}
                      </td>
                      <td style={{ padding: '9px 10px', fontSize: 12, color: '#64748b' }}>{row.route_reason || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
