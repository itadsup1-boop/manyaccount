import { useEffect, useState } from 'react';
import {
  BrainCircuit,
  RefreshCw,
  CheckCircle2,
  XCircle,
  RotateCcw,
  Sparkles,
  TrendingUp,
  TrendingDown,
  Clock,
  Layers,
  ShieldCheck,
  Zap,
  FileJson,
  Lock,
} from 'lucide-react';
import { ChatGPTAuditPanel, PromptOptimizerPanel } from '../components/ChatGPTAuditAndOptimizer';

interface BestHour {
  hour: number;
  count: number;
  avg_views: number;
  avg_likes: number;
}

interface SourceStat {
  source_type: string;
  count: number;
  median_views: number;
  median_score: number;
  avg_shares_per_1000: number;
}

interface VideoRow {
  video_id: string;
  title: string;
  hook?: string;
  source_type: string;
  views: number;
  likes: number;
  comments: number;
  shares: number;
  performance_score: number;
  posted_at?: string;
}

interface Playbook {
  version?: number;
  proposed_version?: number;
  created_at?: string;
  approved_at?: string;
  model_used?: string;
  sample_size?: number;
  valid_sample_size?: number;
  comparison_group_min_size?: number;
  learning_status?: 'ready' | 'observe_only';
  eligible_for_prompt?: boolean;
  expires_at?: string;
  baseline_median_views?: number;
  baseline_median_score?: number;
  best_posting_hours?: number[];
  summary?: string;
  do_rules?: string[];
  avoid_rules?: string[];
  winning_hooks?: string[];
  source_advice?: string;
  prompt_lessons?: string[];
}

interface ChannelLearningItem {
  channel_id: string;
  username: string;
  display_name: string;
  followers: number;
  growth24h_followers: number;
  total_videos: number;
  matched_videos: number;
  median_views: number;
  median_score: number;
  best_posting_hours: BestHour[];
  source_breakdown: SourceStat[];
  top_videos: VideoRow[];
  bottom_videos: VideoRow[];
  synced_at: string;
  mode: 'semi_auto' | 'full_auto';
  enabled: boolean;
  active_version: number;
  active_playbook: Playbook | null;
  pending_playbook: Playbook | null;
  versions: Playbook[];
}

const SOURCE_LABELS: Record<string, string> = {
  article: 'Bài Báo',
  facebook_page: 'Facebook Page',
  facebook_group: 'Facebook Group',
  tiktok: 'TikTok Matrix',
  telegram: 'Telegram Bot',
  unattributed: 'Chưa gắn nguồn (cũ)',
};

export default function ToolAILearning() {
  const [channels, setChannels] = useState<ChannelLearningItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [syncedAt, setSyncedAt] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(true);
  const [busyAction, setBusyAction] = useState<string>('');
  const [notice, setNotice] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [editedLessonsText, setEditedLessonsText] = useState<string>('');
  const [activeSubTab, setActiveSubTab] = useState<'playbook' | 'audit' | 'optimizer'>('playbook');

  const loadOverview = async () => {
    setLoading(true);
    try {
      const res = await fetch('/api/learning/overview');
      const data = await res.json();
      const list: ChannelLearningItem[] = data.channels || [];
      setChannels(list);
      setSyncedAt(data.synced_at || '');
      if (list.length > 0 && (!selectedId || !list.some((c) => c.channel_id === selectedId))) {
        setSelectedId(list[0].channel_id);
      }
    } catch (err) {
      setNotice({ type: 'err', text: `Không tải được dữ liệu AI Tự Học: ${err}` });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadOverview();
  }, []);

  const current = channels.find((c) => c.channel_id === selectedId) || channels[0] || null;

  useEffect(() => {
    if (current?.pending_playbook?.prompt_lessons) {
      setEditedLessonsText(current.pending_playbook.prompt_lessons.join('\n'));
    } else {
      setEditedLessonsText('');
    }
  }, [current?.channel_id, current?.pending_playbook?.created_at]);

  const runAction = async (
    actionKey: string,
    url: string,
    body?: Record<string, unknown>,
    successMsg?: string,
  ) => {
    setBusyAction(actionKey);
    setNotice(null);
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || data.error || `HTTP ${res.status}`);
      }
      const warn = data.warning ? ` (Lưu ý: ${data.warning})` : '';
      setNotice({ type: 'ok', text: (successMsg || 'Đã cập nhật thành công!') + warn });
      await loadOverview();
    } catch (err) {
      setNotice({ type: 'err', text: String(err) });
    } finally {
      setBusyAction('');
    }
  };

  const handleApprove = () => {
    if (!current) return;
    const lessons = editedLessonsText
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean);
    runAction(
      'approve',
      `/api/learning/channel/${encodeURIComponent(current.channel_id)}/approve`,
      { prompt_lessons: lessons.length > 0 ? lessons : undefined },
      `Đã duyệt & kích hoạt Playbook mới cho kênh ${current.channel_id}!`,
    );
  };

  return (
    <div style={{ padding: '20px 24px', maxWidth: 1360, margin: '0 auto' }}>
      {/* Header */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 12,
          marginBottom: 18,
          background: '#fff',
          padding: '16px 20px',
          borderRadius: 12,
          border: '1px solid #e2e8f0',
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: 22, display: 'flex', alignItems: 'center', gap: 8, color: '#0f172a' }}>
            <BrainCircuit size={24} color="#7c3aed" />
            AI Agent Tự Học & Tối Ưu Nội Dung (Tất Cả Nguồn)
          </h1>
          <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
            Tự động kéo chỉ số từ TikTok Analytics (:4000) → Gemini Critic rút kinh nghiệm (chỉ đọc TEXT) → Bơm bài học vào Bài Báo, FB Page, FB Group & TikTok.
            {syncedAt ? ` · Đồng bộ gần nhất: ${syncedAt}` : ''}
          </p>
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button
            type="button"
            disabled={!!busyAction}
            onClick={() =>
              runAction('sync', '/api/learning/sync', { timeframe: 'month' }, 'Đã đồng bộ số liệu mới nhất từ TikTok Analytics!')
            }
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '9px 14px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: '#fff',
              color: '#0f172a',
              fontWeight: 600,
              cursor: busyAction ? 'wait' : 'pointer',
            }}
          >
            <RefreshCw size={16} />
            {busyAction === 'sync' ? 'Đang đồng bộ...' : 'Đồng bộ số liệu (:4000)'}
          </button>

          <button
            type="button"
            disabled={!!busyAction}
            onClick={() =>
              runAction(
                'run-all',
                '/api/learning/run-all',
                undefined,
                'Đã chạy AI Tự Học cho toàn bộ 6 kênh!',
              )
            }
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '9px 16px',
              borderRadius: 8,
              border: 'none',
              background: '#7c3aed',
              color: '#fff',
              fontWeight: 600,
              cursor: busyAction ? 'wait' : 'pointer',
            }}
          >
            <Sparkles size={16} />
            {busyAction === 'run-all' ? 'Đang phân tích 6 kênh...' : 'Chạy AI Tự Học Toàn Bộ Kênh'}
          </button>
        </div>
      </div>

      {notice && (
        <div
          style={{
            marginBottom: 16,
            padding: '10px 14px',
            borderRadius: 8,
            background: notice.type === 'ok' ? '#ecfdf5' : '#fef2f2',
            border: `1px solid ${notice.type === 'ok' ? '#6ee7b7' : '#fca5a5'}`,
            color: notice.type === 'ok' ? '#065f46' : '#991b1b',
            fontSize: 14,
          }}
        >
          {notice.text}
        </div>
      )}

      {/* Channel Cards */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fill, minmax(210px, 1fr))',
          gap: 12,
          marginBottom: 20,
        }}
      >
        {channels.map((ch) => {
          const isSelected = current?.channel_id === ch.channel_id;
          const hasPending = !!ch.pending_playbook;
          return (
            <button
              key={ch.channel_id}
              type="button"
              onClick={() => setSelectedId(ch.channel_id)}
              style={{
                textAlign: 'left',
                padding: 14,
                borderRadius: 10,
                border: isSelected ? '2px solid #7c3aed' : '1px solid #e2e8f0',
                background: isSelected ? '#f5f3ff' : '#fff',
                cursor: 'pointer',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                <strong style={{ fontSize: 14, color: '#0f172a' }}>{ch.display_name}</strong>
                {hasPending ? (
                  <span style={{ fontSize: 11, padding: '2px 7px', borderRadius: 99, background: '#fef3c7', color: '#92400e', fontWeight: 600 }}>
                    Chờ duyệt
                  </span>
                ) : ch.active_version > 0 ? (
                  <span style={{ fontSize: 11, padding: '2px 7px', borderRadius: 99, background: '#dcfce7', color: '#166534', fontWeight: 600 }}>
                    v{ch.active_version}
                  </span>
                ) : (
                  <span style={{ fontSize: 11, padding: '2px 7px', borderRadius: 99, background: '#f1f5f9', color: '#64748b' }}>
                    Mới
                  </span>
                )}
              </div>
              <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>@{ch.username}</div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 10, fontSize: 12, color: '#334155' }}>
                <span>Video: <strong>{ch.total_videos}</strong></span>
                <span>Median: <strong>{Math.round(ch.median_views).toLocaleString()}</strong></span>
              </div>
              <div style={{ marginTop: 6, fontSize: 11, color: ch.mode === 'full_auto' ? '#059669' : '#4f46e5' }}>
                {ch.mode === 'full_auto' ? '⚡ Tự động hoàn toàn' : '🛡️ Bán tự động'}
              </div>
            </button>
          );
        })}
      </div>

      {loading && !current && (
        <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>Đang tải dữ liệu...</div>
      )}

      {current && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Sub-Tab Bar */}
          <div
            style={{
              display: 'inline-flex',
              flexWrap: 'wrap',
              gap: 6,
              background: '#fff',
              padding: 6,
              borderRadius: 12,
              border: '1px solid #e2e8f0',
              alignSelf: 'flex-start',
            }}
          >
            <button
              type="button"
              onClick={() => setActiveSubTab('playbook')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: activeSubTab === 'playbook' ? '#7c3aed' : 'transparent',
                color: activeSubTab === 'playbook' ? '#fff' : '#475569',
              }}
            >
              <BrainCircuit size={15} /> Playbook & Hiệu Suất
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('audit')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: activeSubTab === 'audit' ? '#2563eb' : 'transparent',
                color: activeSubTab === 'audit' ? '#fff' : '#475569',
              }}
            >
              <FileJson size={15} /> Kiểm Tra ChatGPT (Audit)
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('optimizer')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: activeSubTab === 'optimizer' ? '#059669' : 'transparent',
                color: activeSubTab === 'optimizer' ? '#fff' : '#475569',
              }}
            >
              <Lock size={15} /> Tối Ưu Prompt (Khóa JSON)
            </button>
          </div>

          {activeSubTab === 'audit' && <ChatGPTAuditPanel channelId={current.channel_id} />}
          {activeSubTab === 'optimizer' && <PromptOptimizerPanel channelId={current.channel_id} />}

          {activeSubTab === 'playbook' && (
            <>
          {/* Control Strip */}
          <div
            style={{
              background: '#fff',
              padding: '14px 18px',
              borderRadius: 12,
              border: '1px solid #e2e8f0',
              display: 'flex',
              flexWrap: 'wrap',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 12,
            }}
          >
            <div>
              <div style={{ fontSize: 17, fontWeight: 700, color: '#0f172a' }}>
                {current.display_name} <span style={{ fontWeight: 400, color: '#64748b', fontSize: 14 }}>({current.channel_id})</span>
              </div>
              <div style={{ fontSize: 13, color: '#475569', marginTop: 2 }}>
                {current.total_videos} video tháng này · Khớp kịch bản gốc: {current.matched_videos} · Trung vị: <strong>{Math.round(current.median_views).toLocaleString()} views</strong> · Điểm: <strong>{current.median_score}/100</strong>
              </div>
              {current.active_playbook && (
                <div style={{ fontSize: 12, marginTop: 4, color: current.active_playbook.learning_status === 'observe_only' ? '#b45309' : '#047857', fontWeight: 500 }}>
                  {current.active_playbook.learning_status === 'observe_only'
                    ? `👀 Đang quan sát (${current.active_playbook.valid_sample_size ?? 0}/30 mẫu đúng chủ đề) — ở chế độ Tự động sẽ tự bật bơm Prompt ngay khi đạt đủ 30 video.`
                    : `✅ Đủ mẫu thật (${current.active_playbook.valid_sample_size ?? current.total_videos} video đúng chủ đề · tối đa 3 quy tắc · hạn dùng ${(current.active_playbook.expires_at || '').slice(0, 10) || '14 ngày'}).`}
                </div>
              )}
            </div>

            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <button
                type="button"
                disabled={!!busyAction}
                onClick={() =>
                  runAction(
                    'mode',
                    `/api/learning/channel/${encodeURIComponent(current.channel_id)}/mode`,
                    { mode: current.mode === 'semi_auto' ? 'full_auto' : 'semi_auto' },
                    `Đã chuyển kênh ${current.channel_id} sang chế độ ${current.mode === 'semi_auto' ? 'Tự động hoàn toàn' : 'Bán tự động'}.`,
                  )
                }
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  padding: '7px 12px',
                  borderRadius: 8,
                  border: '1px solid #cbd5e1',
                  background: current.mode === 'full_auto' ? '#ecfdf5' : '#eef2ff',
                  color: current.mode === 'full_auto' ? '#065f46' : '#3730a3',
                  fontWeight: 600,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                {current.mode === 'full_auto' ? <Zap size={14} /> : <ShieldCheck size={14} />}
                {current.mode === 'full_auto' ? 'Chế độ: Tự động hoàn toàn' : 'Chế độ: Bán tự động'}
              </button>

              <button
                type="button"
                disabled={!!busyAction}
                onClick={() =>
                  runAction(
                    'toggle',
                    `/api/learning/channel/${encodeURIComponent(current.channel_id)}/toggle`,
                    { enabled: !current.enabled },
                    `${!current.enabled ? 'Đã bật' : 'Đã tắt'} tự động bơm bài học vào Prompt cho kênh ${current.channel_id}.`,
                  )
                }
                style={{
                  padding: '7px 12px',
                  borderRadius: 8,
                  border: '1px solid #cbd5e1',
                  background: current.enabled ? '#f0fdf4' : '#f8fafc',
                  color: current.enabled ? '#166534' : '#64748b',
                  fontWeight: 600,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                {current.enabled ? '🟢 Đang bơm Prompt' : '⚪ Đang tắt Prompt'}
              </button>

              <button
                type="button"
                disabled={!!busyAction}
                onClick={() =>
                  runAction(
                    'critic',
                    `/api/learning/channel/${encodeURIComponent(current.channel_id)}/run-critic`,
                    undefined,
                    `Đã chạy AI Tự Học cho kênh ${current.channel_id}!`,
                  )
                }
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '7px 14px',
                  borderRadius: 8,
                  border: 'none',
                  background: '#4f46e5',
                  color: '#fff',
                  fontWeight: 600,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                <Sparkles size={14} />
                {busyAction === 'critic' ? 'Đang phân tích...' : 'Chạy AI Tự Học kênh này'}
              </button>

              {current.versions.length >= 2 && (
                <button
                  type="button"
                  disabled={!!busyAction}
                  onClick={() =>
                    runAction(
                      'rollback',
                      `/api/learning/channel/${encodeURIComponent(current.channel_id)}/rollback`,
                      {},
                      `Đã Rollback kênh ${current.channel_id} về phiên bản Playbook trước đó.`,
                    )
                  }
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 5,
                    padding: '7px 12px',
                    borderRadius: 8,
                    border: '1px solid #fca5a5',
                    background: '#fff',
                    color: '#b91c1c',
                    fontWeight: 600,
                    fontSize: 13,
                    cursor: 'pointer',
                  }}
                >
                  <RotateCcw size={14} />
                  Rollback
                </button>
              )}
            </div>
          </div>

          {/* Pending Playbook Approval Card (Semi-Auto) */}
          {current.pending_playbook && (
            <div
              style={{
                background: '#fffbeb',
                border: '2px solid #f59e0b',
                borderRadius: 12,
                padding: 18,
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                <div>
                  <h2 style={{ margin: 0, fontSize: 16, color: '#92400e' }}>
                    📝 Đề xuất Playbook mới (v{current.pending_playbook.proposed_version}) — Chờ bạn duyệt
                  </h2>
                  <div style={{ fontSize: 12, color: '#b45309', marginTop: 2 }}>
                    Model: {current.pending_playbook.model_used} · Phân tích từ {current.pending_playbook.sample_size} video · {current.pending_playbook.created_at}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    type="button"
                    disabled={!!busyAction}
                    onClick={handleApprove}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '8px 16px',
                      borderRadius: 8,
                      border: 'none',
                      background: '#16a34a',
                      color: '#fff',
                      fontWeight: 700,
                      cursor: 'pointer',
                    }}
                  >
                    <CheckCircle2 size={16} />
                    Duyệt & Áp Dụng Ngay
                  </button>
                  <button
                    type="button"
                    disabled={!!busyAction}
                    onClick={() =>
                      runAction(
                        'reject',
                        `/api/learning/channel/${encodeURIComponent(current.channel_id)}/reject`,
                        undefined,
                        'Đã bỏ qua bản đề xuất Playbook này.',
                      )
                    }
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 6,
                      padding: '8px 14px',
                      borderRadius: 8,
                      border: '1px solid #cbd5e1',
                      background: '#fff',
                      color: '#475569',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    <XCircle size={16} />
                    Bỏ qua
                  </button>
                </div>
              </div>

              {current.pending_playbook.summary && (
                <p style={{ margin: '12px 0 10px', fontSize: 14, color: '#1e293b' }}>
                  <strong>Tóm tắt AI:</strong> {current.pending_playbook.summary}
                </p>
              )}

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12, marginBottom: 12 }}>
                <div style={{ background: '#fff', padding: 12, borderRadius: 8, border: '1px solid #fde68a' }}>
                  <strong style={{ color: '#15803d', fontSize: 13 }}>✅ NÊN LÀM</strong>
                  <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 13, color: '#334155' }}>
                    {(current.pending_playbook.do_rules || []).map((r, i) => (
                      <li key={i} style={{ marginBottom: 4 }}>{r}</li>
                    ))}
                  </ul>
                </div>
                <div style={{ background: '#fff', padding: 12, borderRadius: 8, border: '1px solid #fde68a' }}>
                  <strong style={{ color: '#b91c1c', fontSize: 13 }}>⛔ CẦN TRÁNH</strong>
                  <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 13, color: '#334155' }}>
                    {(current.pending_playbook.avoid_rules || []).map((r, i) => (
                      <li key={i} style={{ marginBottom: 4 }}>{r}</li>
                    ))}
                  </ul>
                </div>
              </div>

              <div>
                <label style={{ display: 'block', fontSize: 13, fontWeight: 600, color: '#78350f', marginBottom: 6 }}>
                  Các dòng bài học sẽ bơm vào Prompt cho ChatGPT / Gemini (bạn có thể sửa trực tiếp trước khi bấm Duyệt):
                </label>
                <textarea
                  value={editedLessonsText}
                  onChange={(e) => setEditedLessonsText(e.target.value)}
                  rows={5}
                  style={{
                    width: '100%',
                    padding: 10,
                    borderRadius: 8,
                    border: '1px solid #fcd34d',
                    fontSize: 13,
                    fontFamily: 'inherit',
                    boxSizing: 'border-box',
                  }}
                />
              </div>
            </div>
          )}

          {/* Active Playbook */}
          <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 18 }}>
            <h2 style={{ margin: '0 0 10px', fontSize: 16, color: '#0f172a' }}>
              📚 Playbook đang áp dụng cho toàn bộ nguồn {current.active_version > 0 ? `(v${current.active_version})` : '(Chưa kích hoạt)'}
            </h2>
            {current.active_playbook ? (
              <div>
                {current.active_playbook.summary && (
                  <p style={{ margin: '0 0 10px', fontSize: 14, color: '#334155' }}>{current.active_playbook.summary}</p>
                )}
                <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13, color: '#1e293b' }}>
                  {(current.active_playbook.prompt_lessons || []).map((lesson, idx) => (
                    <li key={idx} style={{ marginBottom: 5 }}>{lesson}</li>
                  ))}
                </ul>
                {current.active_playbook.source_advice && (
                  <div style={{ marginTop: 10, padding: '8px 12px', borderRadius: 8, background: '#f8fafc', fontSize: 13, color: '#334155' }}>
                    <strong>Nhận xét nguồn nội dung:</strong> {current.active_playbook.source_advice}
                  </div>
                )}
              </div>
            ) : (
              <p style={{ margin: 0, fontSize: 13, color: '#64748b' }}>
                Chưa có Playbook nào được duyệt cho kênh này. Hãy bấm <strong>Đồng bộ số liệu (:4000)</strong> rồi bấm <strong>Chạy AI Tự Học kênh này</strong>.
              </p>
            )}
          </div>

          {/* Source Breakdown & Best Posting Hours */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 16 }}>
            <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
              <h3 style={{ margin: '0 0 10px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6 }}>
                <Layers size={16} color="#2563eb" /> Hiệu suất theo loại nguồn
              </h3>
              {current.source_breakdown.length === 0 ? (
                <div style={{ fontSize: 13, color: '#64748b' }}>Chưa có dữ liệu đồng bộ.</div>
              ) : (
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid #e2e8f0', color: '#64748b', textAlign: 'left' }}>
                      <th style={{ padding: '6px 4px' }}>Nguồn</th>
                      <th style={{ padding: '6px 4px' }}>Số bài</th>
                      <th style={{ padding: '6px 4px' }}>Median Views</th>
                      <th style={{ padding: '6px 4px' }}>Điểm</th>
                    </tr>
                  </thead>
                  <tbody>
                    {current.source_breakdown.map((s) => (
                      <tr key={s.source_type} style={{ borderBottom: '1px solid #f1f5f9' }}>
                        <td style={{ padding: '7px 4px', fontWeight: 600 }}>{SOURCE_LABELS[s.source_type] || s.source_type}</td>
                        <td style={{ padding: '7px 4px' }}>{s.count}</td>
                        <td style={{ padding: '7px 4px' }}>{Math.round(s.median_views).toLocaleString()}</td>
                        <td style={{ padding: '7px 4px', fontWeight: 600, color: '#4f46e5' }}>{s.median_score}/100</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
              <h3 style={{ margin: '0 0 10px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6 }}>
                <Clock size={16} color="#d97706" /> Khung giờ vàng đăng bài (30 ngày)
              </h3>
              {current.best_posting_hours.length === 0 ? (
                <div style={{ fontSize: 13, color: '#64748b' }}>Chưa có dữ liệu khung giờ.</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {current.best_posting_hours.map((h) => (
                    <div
                      key={h.hour}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        padding: '8px 10px',
                        borderRadius: 8,
                        background: '#f8fafc',
                        fontSize: 13,
                      }}
                    >
                      <strong>{String(h.hour).padStart(2, '0')}:00</strong>
                      <span>{h.count} video</span>
                      <span style={{ color: '#059669', fontWeight: 600 }}>TB {Math.round(h.avg_views).toLocaleString()} views</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Top 5 Win vs Bottom 5 Flop */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: 16 }}>
            <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
              <h3 style={{ margin: '0 0 10px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#15803d' }}>
                <TrendingUp size={16} /> Top 5 Video Thắng Đậm
              </h3>
              {current.top_videos.length === 0 ? (
                <div style={{ fontSize: 13, color: '#64748b' }}>Chưa có dữ liệu video.</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {current.top_videos.map((v) => (
                    <div key={v.video_id} style={{ padding: 10, borderRadius: 8, background: '#f0fdf4', border: '1px solid #bbf7d0', fontSize: 13 }}>
                      <div style={{ fontWeight: 600, color: '#0f172a' }}>{v.title || v.hook || '(Không tiêu đề)'}</div>
                      <div style={{ fontSize: 12, color: '#475569', marginTop: 4 }}>
                        {SOURCE_LABELS[v.source_type] || v.source_type} · <strong>{v.views.toLocaleString()}</strong> views · {v.likes} likes · {v.shares} shares · Điểm <strong>{v.performance_score}</strong>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
              <h3 style={{ margin: '0 0 10px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#b91c1c' }}>
                <TrendingDown size={16} /> Bottom 5 Video Hiệu Suất Thấp
              </h3>
              {current.bottom_videos.length === 0 ? (
                <div style={{ fontSize: 13, color: '#64748b' }}>Chưa có dữ liệu video.</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {current.bottom_videos.map((v) => (
                    <div key={v.video_id} style={{ padding: 10, borderRadius: 8, background: '#fef2f2', border: '1px solid #fecaca', fontSize: 13 }}>
                      <div style={{ fontWeight: 600, color: '#0f172a' }}>{v.title || v.hook || '(Không tiêu đề)'}</div>
                      <div style={{ fontSize: 12, color: '#475569', marginTop: 4 }}>
                        {SOURCE_LABELS[v.source_type] || v.source_type} · <strong>{v.views.toLocaleString()}</strong> views · {v.likes} likes · {v.shares} shares · Điểm <strong>{v.performance_score}</strong>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
