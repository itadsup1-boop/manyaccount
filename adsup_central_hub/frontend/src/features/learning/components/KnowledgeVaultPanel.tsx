import { useCallback, useEffect, useState } from 'react';
import {
  Archive,
  BookOpen,
  CheckCircle2,
  Database,
  FlaskConical,
  Globe,
  History,
  Plus,
  RotateCcw,
  Search,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  XCircle,
} from 'lucide-react';
import { learningApi } from '../../../api/learningApi';
import {
  KNOWLEDGE_KIND_LABELS,
  type HarvestHistoryItem,
  type KnowledgeEntry,
  type KnowledgeKind,
  type KnowledgeRagResult,
  type KnowledgeSourceItem,
  type KnowledgeStats,
  type LearningHypothesis,
} from '../types';
import { KnowledgeHarvesterCard } from './KnowledgeHarvesterCard';

interface KnowledgeVaultPanelProps {
  channelId: string;
  channelDisplayName: string;
}

const KIND_STYLES: Record<KnowledgeKind, { bg: string; fg: string; border: string }> = {
  hook_pattern: { bg: '#fef3c7', fg: '#92400e', border: '#fcd34d' },
  editorial_rule: { bg: '#ede9fe', fg: '#5b21b6', border: '#c4b5fd' },
  domain_knowledge: { bg: '#e0f2fe', fg: '#075985', border: '#7dd3fc' },
  competitor_insight: { bg: '#dcfce7', fg: '#166534', border: '#86efac' },
  anti_pattern: { bg: '#fee2e2', fg: '#991b1b', border: '#fca5a5' },
};

const SCOPE_LABELS: Record<string, { text: string; bg: string; fg: string }> = {
  channel: { text: 'Riêng kênh', bg: '#ede9fe', fg: '#5b21b6' },
  global: { text: 'Toàn hệ thống', bg: '#e0f2fe', fg: '#0369a1' },
  cross_channel: { text: 'Liên kênh (Cold-Start)', bg: '#fef3c7', fg: '#92400e' },
};

const cardStyle: React.CSSProperties = {
  background: '#fff',
  borderRadius: 12,
  border: '1px solid #e2e8f0',
  padding: 16,
};

const inputStyle: React.CSSProperties = {
  width: '100%',
  boxSizing: 'border-box',
  padding: '8px 11px',
  borderRadius: 8,
  border: '1px solid #cbd5e1',
  fontSize: 13,
  color: '#0f172a',
  background: '#fff',
};

export function KnowledgeVaultPanel({
  channelId,
  channelDisplayName,
}: KnowledgeVaultPanelProps) {
  const [entries, setEntries] = useState<KnowledgeEntry[]>([]);
  const [stats, setStats] = useState<KnowledgeStats | null>(null);
  const [hypotheses, setHypotheses] = useState<LearningHypothesis[]>([]);
  const [sources, setSources] = useState<KnowledgeSourceItem[]>([]);
  const [harvestHistory, setHarvestHistory] = useState<HarvestHistoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState('');
  const [banner, setBanner] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Filters
  const [scopeFilter, setScopeFilter] = useState<'channel_and_global' | 'channel_only' | 'global_only'>(
    'channel_and_global',
  );
  const [kindFilter, setKindFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('active');
  const [searchQuery, setSearchQuery] = useState<string>('');

  // Active Knowledge Ingestion form
  const [ingestMode, setIngestMode] = useState<'url' | 'distill' | 'manual'>('url');
  const [ingestScope, setIngestScope] = useState<'channel' | '_global'>('channel');
  const [urlInput, setUrlInput] = useState('');
  const [urlLabel, setUrlLabel] = useState('');
  const [distillType, setDistillType] = useState<'document' | 'competitor'>('document');
  const [distillLabel, setDistillLabel] = useState('');
  const [distillText, setDistillText] = useState('');

  const [manualKind, setManualKind] = useState<KnowledgeKind>('domain_knowledge');
  const [manualTitle, setManualTitle] = useState('');
  const [manualContent, setManualContent] = useState('');
  const [manualExample, setManualExample] = useState('');
  const [manualTags, setManualTags] = useState('');

  // RAG Tester
  const [ragQuery, setRagQuery] = useState('');
  const [ragResult, setRagResult] = useState<KnowledgeRagResult | null>(null);

  // New Hypothesis form
  const [hypText, setHypText] = useState('');
  const [hypMetric, setHypMetric] = useState<'median_views' | 'median_score' | 'shares_per_1k'>('median_views');

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const targetChannel =
        scopeFilter === 'global_only' ? '_global' : channelId;
      const includeGlobal = scopeFilter === 'channel_and_global';
      const [vaultRes, hypRes, srcRes] = await Promise.all([
        learningApi.listKnowledge<{ items: KnowledgeEntry[]; stats: KnowledgeStats }>({
          channel_id: targetChannel,
          kind: kindFilter || undefined,
          status: statusFilter || undefined,
          q: searchQuery.trim() || undefined,
          include_global: includeGlobal,
          limit: 150,
        }),
        learningApi.listHypotheses<{ items: LearningHypothesis[] }>({
          channel_id: channelId,
          limit: 40,
        }),
        learningApi.listKnowledgeSources<{
          items: KnowledgeSourceItem[];
          history: HarvestHistoryItem[];
        }>({
          channel_id: channelId,
          include_global: true,
          history_limit: 20,
        }),
      ]);
      setEntries(vaultRes.items || []);
      setStats(vaultRes.stats || null);
      setHypotheses(hypRes.items || []);
      setSources(srcRes.items || []);
      setHarvestHistory(srcRes.history || []);
    } catch (err) {
      setBanner({ type: 'err', text: `Không tải được Kho Tri Thức: ${err}` });
    } finally {
      setLoading(false);
    }
  }, [channelId, scopeFilter, kindFilter, statusFilter, searchQuery]);

  useEffect(() => {
    loadData();
    setRagResult(null);
  }, [loadData]);

  const handleBackfill = async () => {
    setBusy('backfill');
    setBanner(null);
    try {
      const res = await learningApi.backfillKnowledge<{
        channels: number;
        created: number;
        reinforced: number;
      }>();
      setBanner({
        type: 'ok',
        text: `Đã khôi phục tri thức Gemini từ lịch sử Playbook (${res.channels} kênh): +${res.created} thẻ mới, củng cố ${res.reinforced} thẻ.`,
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleEvaluateHypotheses = async (force: boolean) => {
    setBusy('evaluate');
    setBanner(null);
    try {
      const res = await learningApi.evaluateHypotheses<{
        validated: LearningHypothesis[];
        rejected: LearningHypothesis[];
        pending: LearningHypothesis[];
      }>(force);
      setBanner({
        type: 'ok',
        text: `Kiểm chứng xong: ${res.validated.length} xác nhận (tăng uy tín), ${res.rejected.length} bác bỏ (hạ uy tín), ${res.pending.length} đang theo dõi.`,
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleHarvestUrlSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!urlInput.trim()) {
      setBanner({ type: 'err', text: 'Hãy dán đường link bài viết hoặc video YouTube cần học.' });
      return;
    }
    setBusy('harvest-url');
    setBanner(null);
    try {
      const targetChannel = ingestScope === '_global' ? '_global' : channelId;
      const res = await learningApi.harvestKnowledgeUrl<{
        status: string;
        source_kind?: string;
        title?: string;
        created: number;
        reinforced: number;
        model_used?: string;
        warning?: string;
      }>({
        channel_id: targetChannel,
        url: urlInput.trim(),
        source_label: urlLabel.trim(),
        force: true,
      });
      const warn = res.warning ? ` (${res.warning})` : '';
      setBanner({
        type: 'ok',
        text: `Đã học từ ${res.source_kind === 'youtube' ? 'YouTube' : 'Web'} "${res.title || urlInput}": +${res.created} thẻ mới, củng cố ${res.reinforced} thẻ (${res.model_used || 'ok'}).${warn}`,
      });
      setUrlInput('');
      setUrlLabel('');
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleAddSource = async (payload: {
    channel_id: string;
    url: string;
    source_type: string;
    label: string;
    max_items_per_run: number;
  }) => {
    setBusy('add-source');
    setBanner(null);
    try {
      const res = await learningApi.addKnowledgeSource<{ created: boolean }>(payload);
      setBanner({
        type: 'ok',
        text: res.created
          ? 'Đã thêm nguồn tự học mới (sẽ chạy tự động hàng ngày hoặc bấm Chạy ngay).'
          : 'Nguồn URL này đã tồn tại trong danh sách.',
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleToggleSource = async (sourceId: number, enabled: boolean) => {
    setBusy(`toggle-src-${sourceId}`);
    try {
      await learningApi.toggleKnowledgeSource(sourceId, enabled);
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleDeleteSource = async (sourceId: number) => {
    setBusy(`del-src-${sourceId}`);
    try {
      await learningApi.deleteKnowledgeSource(sourceId);
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleRunSource = async (sourceId: number) => {
    setBusy(`run-src-${sourceId}`);
    setBanner(null);
    try {
      const res = await learningApi.runKnowledgeSource<{
        label: string;
        status?: string;
        processed_items?: number;
        created?: number;
        reinforced?: number;
        skipped_duplicate?: number;
        daily_cap?: number;
        errors?: string[];
      }>(sourceId);
      if (res.status === 'skipped_daily_cap') {
        setBanner({
          type: 'ok',
          text: `"${res.label}": kênh này đã học đủ giới hạn ${res.daily_cap ?? 15} thẻ mới trong hôm nay (chống loãng kho) — ngày mai hệ thống sẽ tự thu hoạch tiếp.`,
        });
      } else {
        const errNote = res.errors?.length ? ` · Lỗi: ${res.errors[0]}` : '';
        setBanner({
          type: res.errors?.length && (res.processed_items ?? 0) === 0 ? 'err' : 'ok',
          text: `Thu hoạch "${res.label}": xử lý ${res.processed_items ?? 0} mục, +${res.created ?? 0} thẻ mới, củng cố ${res.reinforced ?? 0} thẻ (bỏ qua ${res.skipped_duplicate ?? 0} link cũ).${errNote}`,
        });
      }
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleRunChannelHarvest = async () => {
    setBusy('harvest-channel');
    setBanner(null);
    try {
      const res = await learningApi.runChannelKnowledgeHarvest<{
        sources_ran: number;
        created: number;
        reinforced: number;
      }>(channelId);
      setBanner({
        type: 'ok',
        text: `Đã chạy ${res.sources_ran} nguồn tự học cho ${channelDisplayName}: +${res.created} thẻ tri thức mới, củng cố ${res.reinforced} thẻ.`,
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleSeedDefaultSources = async () => {
    setBusy('seed-sources');
    setBanner(null);
    try {
      const res = await learningApi.seedDefaultKnowledgeSources<{
        created: number;
        total: number;
      }>();
      setBanner({
        type: 'ok',
        text: `Đã đồng bộ bộ nguồn chuẩn cho 6 kênh: thêm ${res.created} nguồn mới (tổng ${res.total} nguồn mặc định).`,
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleDistillSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (distillText.trim().length < 20) {
      setBanner({ type: 'err', text: 'Hãy dán ít nhất 20 ký tự tài liệu hoặc kịch bản để AI bóc tách.' });
      return;
    }
    setBusy('distill');
    setBanner(null);
    try {
      const targetChannel = ingestScope === '_global' ? '_global' : channelId;
      const res = await learningApi.distillKnowledge<{
        created: number;
        reinforced: number;
        model_used: string;
        warning?: string;
      }>({
        channel_id: targetChannel,
        raw_text: distillText,
        source_type: distillType,
        source_label: distillLabel.trim(),
      });
      const warn = res.warning ? ` (${res.warning})` : '';
      setBanner({
        type: 'ok',
        text: `Đã bóc tách bằng ${res.model_used}: +${res.created} thẻ tri thức mới, củng cố ${res.reinforced} thẻ.${warn}`,
      });
      setDistillText('');
      setDistillLabel('');
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleManualSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (manualContent.trim().length < 6) {
      setBanner({ type: 'err', text: 'Nội dung tri thức tối thiểu 6 ký tự.' });
      return;
    }
    setBusy('manual');
    setBanner(null);
    try {
      const targetChannel = ingestScope === '_global' ? '_global' : channelId;
      const res = await learningApi.createKnowledge<{ created: boolean }>({
        channel_id: targetChannel,
        kind: manualKind,
        title: manualTitle.trim(),
        content: manualContent.trim(),
        example_text: manualExample.trim(),
        tags: manualTags,
        source: 'operator_note',
      });
      setBanner({
        type: 'ok',
        text: res.created
          ? 'Đã thêm thẻ tri thức mới vào Kho Tri Thức (RAG).'
          : 'Thẻ tri thức tương tự đã tồn tại → đã tự động củng cố độ tin cậy (+4%).',
      });
      setManualTitle('');
      setManualContent('');
      setManualExample('');
      setManualTags('');
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleRagSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ragQuery.trim()) return;
    setBusy('rag');
    try {
      const res = await learningApi.searchKnowledgeRag<KnowledgeRagResult>({
        channel_id: channelId,
        query_text: ragQuery.trim(),
        top_k: 6,
      });
      setRagResult(res);
    } catch (err) {
      setBanner({ type: 'err', text: `Lỗi kiểm thử RAG: ${err}` });
    } finally {
      setBusy('');
    }
  };

  const handleFeedback = async (
    entryId: number,
    action: 'upvote' | 'downvote' | 'archive' | 'restore',
  ) => {
    setBusy(`fb-${entryId}`);
    try {
      await learningApi.feedbackKnowledge(entryId, action);
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleDelete = async (entryId: number) => {
    setBusy(`del-${entryId}`);
    try {
      await learningApi.deleteKnowledge(entryId);
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleCreateHypothesis = async (e: React.FormEvent) => {
    e.preventDefault();
    if (hypText.trim().length < 8) {
      setBanner({ type: 'err', text: 'Nội dung giả thuyết tối thiểu 8 ký tự.' });
      return;
    }
    setBusy('hyp');
    setBanner(null);
    try {
      await learningApi.createHypothesis({
        channel_id: channelId,
        hypothesis: hypText.trim(),
        target_metric: hypMetric,
      });
      setHypText('');
      setBanner({
        type: 'ok',
        text: `Đã tạo giả thuyết theo dõi mới cho kênh ${channelDisplayName} theo baseline hiện tại.`,
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {banner && (
        <div
          style={{
            padding: '10px 14px',
            borderRadius: 8,
            background: banner.type === 'ok' ? '#ecfdf5' : '#fef2f2',
            border: `1px solid ${banner.type === 'ok' ? '#6ee7b7' : '#fca5a5'}`,
            color: banner.type === 'ok' ? '#065f46' : '#991b1b',
            fontSize: 13,
          }}
        >
          {banner.text}
        </div>
      )}

      {/* KPI Summary & Quick Actions */}
      <div
        style={{
          ...cardStyle,
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 14,
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 18 }}>
          <div>
            <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>TỔNG TRI THỨC (ACTIVE)</div>
            <div style={{ fontSize: 22, fontWeight: 800, color: '#0f172a' }}>
              {stats?.total_active ?? 0}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>
              RIÊNG {channelDisplayName.toUpperCase()}
            </div>
            <div style={{ fontSize: 22, fontWeight: 800, color: '#7c3aed' }}>
              {stats?.channel_active ?? 0}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>TOÀN HỆ THỐNG</div>
            <div style={{ fontSize: 22, fontWeight: 800, color: '#0284c7' }}>
              {stats?.global_active ?? 0}
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>ĐỘ TIN CẬY TB</div>
            <div style={{ fontSize: 22, fontWeight: 800, color: '#059669' }}>
              {Math.round((stats?.avg_confidence ?? 0) * 100)}%
            </div>
          </div>
          <div>
            <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>GIẢ THUYẾT (CHẠY / ĐẠT / LOẠI)</div>
            <div style={{ fontSize: 18, fontWeight: 700, color: '#0f172a', marginTop: 2 }}>
              <span style={{ color: '#2563eb' }}>{stats?.hypotheses.active ?? 0}</span>
              {' / '}
              <span style={{ color: '#059669' }}>{stats?.hypotheses.validated ?? 0}</span>
              {' / '}
              <span style={{ color: '#dc2626' }}>{stats?.hypotheses.rejected ?? 0}</span>
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            disabled={!!busy}
            onClick={handleBackfill}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 13px',
              borderRadius: 8,
              border: '1px solid #c4b5fd',
              background: '#f5f3ff',
              color: '#5b21b6',
              fontWeight: 700,
              fontSize: 13,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <History size={15} />
            {busy === 'backfill' ? 'Đang khôi phục...' : 'Nạp tinh hoa từ lịch sử Playbook'}
          </button>

          <button
            type="button"
            disabled={!!busy}
            onClick={() => handleEvaluateHypotheses(true)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 13px',
              borderRadius: 8,
              border: '1px solid #86efac',
              background: '#f0fdf4',
              color: '#166534',
              fontWeight: 700,
              fontSize: 13,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <FlaskConical size={15} />
            {busy === 'evaluate' ? 'Đang kiểm chứng...' : 'Kiểm chứng giả thuyết ngay'}
          </button>
        </div>
      </div>

      {/* Top Grid: Active Ingestion + RAG Preview */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))',
          gap: 16,
        }}
      >
        {/* Active Knowledge Ingestion */}
        <div style={cardStyle}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
              <BookOpen size={17} color="#7c3aed" />
              Nạp Kiến Thức Chủ Động (Trau Dồi AI)
            </h3>
            <div style={{ display: 'inline-flex', gap: 4, background: '#f1f5f9', padding: 3, borderRadius: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                onClick={() => setIngestMode('url')}
                style={{
                  padding: '4px 10px',
                  borderRadius: 6,
                  border: 'none',
                  fontSize: 12,
                  fontWeight: 700,
                  cursor: 'pointer',
                  background: ingestMode === 'url' ? '#ea580c' : 'transparent',
                  color: ingestMode === 'url' ? '#fff' : '#475569',
                }}
              >
                Học Từ Link (Web / YT)
              </button>
              <button
                type="button"
                onClick={() => setIngestMode('distill')}
                style={{
                  padding: '4px 10px',
                  borderRadius: 6,
                  border: 'none',
                  fontSize: 12,
                  fontWeight: 700,
                  cursor: 'pointer',
                  background: ingestMode === 'distill' ? '#7c3aed' : 'transparent',
                  color: ingestMode === 'distill' ? '#fff' : '#475569',
                }}
              >
                AI Bóc Tách Text
              </button>
              <button
                type="button"
                onClick={() => setIngestMode('manual')}
                style={{
                  padding: '4px 10px',
                  borderRadius: 6,
                  border: 'none',
                  fontSize: 12,
                  fontWeight: 700,
                  cursor: 'pointer',
                  background: ingestMode === 'manual' ? '#7c3aed' : 'transparent',
                  color: ingestMode === 'manual' ? '#fff' : '#475569',
                }}
              >
                Thêm Nhanh 1 Thẻ
              </button>
            </div>
          </div>

          <div style={{ display: 'flex', gap: 10, marginBottom: 10 }}>
            <label style={{ fontSize: 12, color: '#475569', display: 'flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
              <input
                type="radio"
                checked={ingestScope === 'channel'}
                onChange={() => setIngestScope('channel')}
              />
              Áp dụng cho kênh <strong>{channelDisplayName}</strong>
            </label>
            <label style={{ fontSize: 12, color: '#475569', display: 'flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
              <input
                type="radio"
                checked={ingestScope === '_global'}
                onChange={() => setIngestScope('_global')}
              />
              Áp dụng <strong>Toàn hệ thống</strong>
            </label>
          </div>

          {ingestMode === 'url' ? (
            <form onSubmit={handleHarvestUrlSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <input
                type="url"
                required
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="Dán link bài báo chuyên sâu, Thư Viện Pháp Luật, hoặc link YouTube / YouTube Shorts..."
                style={inputStyle}
              />
              <input
                type="text"
                value={urlLabel}
                onChange={(e) => setUrlLabel(e.target.value)}
                placeholder="Nhãn gợi nhớ (tùy chọn — bỏ trống tự lấy tiêu đề bài / video)"
                style={inputStyle}
              />
              <p style={{ margin: 0, fontSize: 12, color: '#64748b', lineHeight: 1.45 }}>
                Hệ thống tự phát hiện link <strong>Web</strong> (cào nội dung sạch) hoặc <strong>YouTube</strong> (trích phụ đề tiếng Việt/Anh không cần tải video) → Gemini chưng cất thành thẻ tri thức có gắn tag.
              </p>
              <button
                type="submit"
                disabled={!!busy}
                style={{
                  alignSelf: 'flex-start',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '8px 14px',
                  borderRadius: 8,
                  border: 'none',
                  background: '#ea580c',
                  color: '#fff',
                  fontWeight: 700,
                  fontSize: 13,
                  cursor: busy ? 'wait' : 'pointer',
                }}
              >
                <Globe size={15} />
                {busy === 'harvest-url' ? 'Đang cào & chưng cất...' : 'Cào Link & Học Ngay'}
              </button>
            </form>
          ) : ingestMode === 'distill' ? (
            <form onSubmit={handleDistillSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <select
                  value={distillType}
                  onChange={(e) => setDistillType(e.target.value as 'document' | 'competitor')}
                  style={inputStyle}
                >
                  <option value="document">Tài liệu chuyên ngành / ghi chú biên tập</option>
                  <option value="competitor">Kịch bản / phân tích đối thủ viral</option>
                </select>
                <input
                  type="text"
                  value={distillLabel}
                  onChange={(e) => setDistillLabel(e.target.value)}
                  placeholder="Nhãn nguồn (VD: Kiến thức vàng SJC / Kênh đối thủ X)"
                  style={inputStyle}
                />
              </div>
              <textarea
                rows={5}
                value={distillText}
                onChange={(e) => setDistillText(e.target.value)}
                placeholder="Dán tài liệu chuyên sâu, ghi chú ngành, hoặc transcript video viral của đối thủ... Gemini sẽ tự chưng cất thành 3-6 thẻ tri thức ngắn gọn có gắn tag để RAG tự lôi ra đúng lúc."
                style={{ ...inputStyle, resize: 'vertical', lineHeight: 1.45 }}
              />
              <button
                type="submit"
                disabled={!!busy}
                style={{
                  alignSelf: 'flex-start',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '8px 14px',
                  borderRadius: 8,
                  border: 'none',
                  background: '#7c3aed',
                  color: '#fff',
                  fontWeight: 700,
                  fontSize: 13,
                  cursor: busy ? 'wait' : 'pointer',
                }}
              >
                <Sparkles size={15} />
                {busy === 'distill' ? 'AI đang chưng cất tri thức...' : 'AI Tự Bóc Tách & Lưu Vào Kho'}
              </button>
            </form>
          ) : (
            <form onSubmit={handleManualSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                <select
                  value={manualKind}
                  onChange={(e) => setManualKind(e.target.value as KnowledgeKind)}
                  style={inputStyle}
                >
                  {(Object.keys(KNOWLEDGE_KIND_LABELS) as KnowledgeKind[]).map((k) => (
                    <option key={k} value={k}>
                      {KNOWLEDGE_KIND_LABELS[k]}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  value={manualTags}
                  onChange={(e) => setManualTags(e.target.value)}
                  placeholder="Tags (phân tách dấu phẩy: vàng, lãi suất, hook)"
                  style={inputStyle}
                />
              </div>
              <input
                type="text"
                value={manualTitle}
                onChange={(e) => setManualTitle(e.target.value)}
                placeholder="Tiêu đề ngắn gọn (tùy chọn)"
                style={inputStyle}
              />
              <textarea
                rows={3}
                value={manualContent}
                onChange={(e) => setManualContent(e.target.value)}
                placeholder="Nội dung quy tắc / kiến thức chuyên ngành / công thức hook..."
                style={{ ...inputStyle, resize: 'vertical' }}
              />
              <input
                type="text"
                value={manualExample}
                onChange={(e) => setManualExample(e.target.value)}
                placeholder="Câu ví dụ minh họa (tùy chọn)"
                style={inputStyle}
              />
              <button
                type="submit"
                disabled={!!busy}
                style={{
                  alignSelf: 'flex-start',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '8px 14px',
                  borderRadius: 8,
                  border: 'none',
                  background: '#0f172a',
                  color: '#fff',
                  fontWeight: 700,
                  fontSize: 13,
                  cursor: busy ? 'wait' : 'pointer',
                }}
              >
                <Plus size={15} />
                {busy === 'manual' ? 'Đang lưu...' : 'Lưu Thẻ Tri Thức'}
              </button>
            </form>
          )}
        </div>

        {/* Live Contextual RAG Tester */}
        <div style={cardStyle}>
          <h3 style={{ margin: '0 0 8px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
            <Search size={17} color="#0284c7" />
            Kiểm Thử Truy Hồi Ngữ Cảnh (RAG Preview)
          </h3>
          <p style={{ margin: '0 0 10px', fontSize: 12, color: '#64748b' }}>
            Nhập thử 1 tiêu đề bài báo / video sắp làm cho <strong>{channelDisplayName}</strong> để xem hệ thống sẽ tự bơm đúng thẻ tri thức & hook nào vào Prompt.
          </p>
          <form onSubmit={handleRagSearch} style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
            <input
              type="text"
              value={ragQuery}
              onChange={(e) => setRagQuery(e.target.value)}
              placeholder="VD: Giá vàng SJC tăng sốc vượt đỉnh, người dân đổ xô đi bán..."
              style={inputStyle}
            />
            <button
              type="submit"
              disabled={!!busy}
              style={{
                whiteSpace: 'nowrap',
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                background: '#0284c7',
                color: '#fff',
                fontWeight: 700,
                fontSize: 13,
                cursor: busy ? 'wait' : 'pointer',
              }}
            >
              {busy === 'rag' ? 'Đang tìm...' : 'Thử RAG'}
            </button>
          </form>

          {ragResult ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 260, overflowY: 'auto' }}>
              {ragResult.cold_start_transfer && (
                <div
                  style={{
                    fontSize: 12,
                    padding: '6px 10px',
                    borderRadius: 6,
                    background: '#fffbeb',
                    border: '1px solid #fcd34d',
                    color: '#92400e',
                  }}
                >
                  Kênh này hiện có &lt;3 thẻ riêng → đã tự kích hoạt <strong>Transfer Learning liên kênh</strong>.
                </div>
              )}
              {ragResult.items.length === 0 ? (
                <div style={{ fontSize: 13, color: '#64748b', padding: 12 }}>
                  Kho tri thức chưa có thẻ nào phù hợp. Hãy bấm <strong>Nạp tinh hoa từ lịch sử Playbook</strong> hoặc thêm tri thức bên trái!
                </div>
              ) : (
                ragResult.items.map((item) => {
                  const ks = KIND_STYLES[item.kind] || KIND_STYLES.editorial_rule;
                  const sc = SCOPE_LABELS[item.scope || 'channel'] || SCOPE_LABELS.channel;
                  return (
                    <div
                      key={item.id}
                      style={{
                        padding: 10,
                        borderRadius: 8,
                        border: '1px solid #e2e8f0',
                        background: '#f8fafc',
                      }}
                    >
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', marginBottom: 4 }}>
                        <span
                          style={{
                            fontSize: 11,
                            fontWeight: 700,
                            padding: '2px 7px',
                            borderRadius: 99,
                            background: ks.bg,
                            color: ks.fg,
                          }}
                        >
                          {KNOWLEDGE_KIND_LABELS[item.kind] || item.kind}
                        </span>
                        <span
                          style={{
                            fontSize: 11,
                            fontWeight: 600,
                            padding: '2px 7px',
                            borderRadius: 99,
                            background: sc.bg,
                            color: sc.fg,
                          }}
                        >
                          {sc.text}
                        </span>
                        <span style={{ fontSize: 11, color: '#059669', fontWeight: 700, marginLeft: 'auto' }}>
                          Khớp {Math.round((item.relevance_score ?? 0) * 100)}% · Tin cậy {Math.round(item.confidence * 100)}%
                        </span>
                      </div>
                      <div style={{ fontSize: 13, color: '#0f172a', lineHeight: 1.4 }}>{item.content}</div>
                    </div>
                  );
                })
              )}
            </div>
          ) : (
            <div style={{ fontSize: 12, color: '#94a3b8', padding: '18px 8px', textAlign: 'center', border: '1px dashed #cbd5e1', borderRadius: 8 }}>
              Kết quả truy hồi RAG sẽ hiển thị tại đây cùng % độ khớp ngữ cảnh và độ tin cậy.
            </div>
          )}
        </div>
      </div>

      {/* Auto-Knowledge Harvester (RSS / Google Trends VN / YouTube / Daily Schedule) */}
      <KnowledgeHarvesterCard
        channelId={channelId}
        channelDisplayName={channelDisplayName}
        sources={sources}
        history={harvestHistory}
        busy={busy}
        onAddSource={handleAddSource}
        onToggleSource={handleToggleSource}
        onDeleteSource={handleDeleteSource}
        onRunSource={handleRunSource}
        onRunChannelHarvest={handleRunChannelHarvest}
        onSeedDefaults={handleSeedDefaultSources}
      />

      {/* Knowledge Vault Entries List */}
      <div style={cardStyle}>
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 10,
            marginBottom: 14,
          }}
        >
          <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
            <Database size={17} color="#7c3aed" />
            Kho Tri Thức Dài Hạn ({entries.length} thẻ)
          </h3>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            <select
              value={scopeFilter}
              onChange={(e) => setScopeFilter(e.target.value as any)}
              style={{ ...inputStyle, width: 'auto' }}
            >
              <option value="channel_and_global">Kênh {channelDisplayName} + Chung</option>
              <option value="channel_only">Chỉ riêng {channelDisplayName}</option>
              <option value="global_only">Chỉ Toàn hệ thống</option>
            </select>
            <select
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value)}
              style={{ ...inputStyle, width: 'auto' }}
            >
              <option value="">Tất cả loại tri thức</option>
              {(Object.keys(KNOWLEDGE_KIND_LABELS) as KnowledgeKind[]).map((k) => (
                <option key={k} value={k}>
                  {KNOWLEDGE_KIND_LABELS[k]}
                </option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              style={{ ...inputStyle, width: 'auto' }}
            >
              <option value="active">Đang hoạt động</option>
              <option value="archived">Đã lưu trữ</option>
              <option value="">Tất cả trạng thái</option>
            </select>
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Lọc từ khóa..."
              style={{ ...inputStyle, width: 170 }}
            />
          </div>
        </div>

        {loading && entries.length === 0 ? (
          <div style={{ padding: 24, textAlign: 'center', color: '#64748b', fontSize: 13 }}>
            Đang tải Kho Tri Thức...
          </div>
        ) : entries.length === 0 ? (
          <div style={{ padding: 28, textAlign: 'center', color: '#64748b', fontSize: 13 }}>
            Chưa có thẻ tri thức nào khớp bộ lọc. Bấm <strong>Nạp tinh hoa từ lịch sử Playbook</strong> ở trên để khôi phục ngay toàn bộ bài học Gemini!
          </div>
        ) : (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fill, minmax(360px, 1fr))',
              gap: 12,
            }}
          >
            {entries.map((item) => {
              const ks = KIND_STYLES[item.kind] || KIND_STYLES.editorial_rule;
              const confPct = Math.round(item.confidence * 100);
              return (
                <div
                  key={item.id}
                  style={{
                    border: '1px solid #e2e8f0',
                    borderRadius: 10,
                    padding: 12,
                    background: item.status === 'archived' ? '#f8fafc' : '#fff',
                    opacity: item.status === 'archived' ? 0.72 : 1,
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 8,
                  }}
                >
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                    <span
                      style={{
                        fontSize: 11,
                        fontWeight: 700,
                        padding: '2px 8px',
                        borderRadius: 99,
                        background: ks.bg,
                        color: ks.fg,
                        border: `1px solid ${ks.border}`,
                      }}
                    >
                      {KNOWLEDGE_KIND_LABELS[item.kind] || item.kind}
                    </span>
                    <span
                      style={{
                        fontSize: 11,
                        fontWeight: 600,
                        padding: '2px 7px',
                        borderRadius: 99,
                        background: item.channel_id === '_global' ? '#e0f2fe' : '#f1f5f9',
                        color: item.channel_id === '_global' ? '#0369a1' : '#334155',
                      }}
                    >
                      {item.channel_id === '_global' ? 'Toàn hệ thống' : item.channel_id}
                    </span>
                    <span style={{ fontSize: 11, color: '#64748b', marginLeft: 'auto' }}>
                      Dùng {item.usage_count}x · +{item.wins_count}/-{item.losses_count}
                    </span>
                  </div>

                  <div style={{ fontSize: 13, color: '#0f172a', lineHeight: 1.45, fontWeight: 500 }}>
                    {item.content}
                  </div>

                  {item.example_text && (
                    <div
                      style={{
                        fontSize: 12,
                        color: '#475569',
                        background: '#f8fafc',
                        borderLeft: '3px solid #cbd5e1',
                        padding: '5px 8px',
                        borderRadius: 4,
                      }}
                    >
                      Ví dụ: “{item.example_text}”
                    </div>
                  )}

                  {/* Confidence bar */}
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <div style={{ flex: 1, height: 6, borderRadius: 99, background: '#e2e8f0', overflow: 'hidden' }}>
                      <div
                        style={{
                          width: `${confPct}%`,
                          height: '100%',
                          background: confPct >= 75 ? '#10b981' : confPct >= 50 ? '#f59e0b' : '#ef4444',
                        }}
                      />
                    </div>
                    <span style={{ fontSize: 11, fontWeight: 700, color: '#334155', minWidth: 56, textAlign: 'right' }}>
                      Tin cậy {confPct}%
                    </span>
                  </div>

                  {/* Tags & Actions */}
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, marginTop: 'auto' }}>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                      {item.tags.slice(0, 4).map((t) => (
                        <span
                          key={t}
                          style={{
                            fontSize: 10,
                            padding: '1px 6px',
                            borderRadius: 4,
                            background: '#f1f5f9',
                            color: '#475569',
                          }}
                        >
                          #{t}
                        </span>
                      ))}
                    </div>

                    <div style={{ display: 'inline-flex', gap: 4 }}>
                      <button
                        type="button"
                        title="Tăng độ tin cậy (+8%)"
                        disabled={!!busy}
                        onClick={() => handleFeedback(item.id, 'upvote')}
                        style={{
                          padding: '4px 6px',
                          borderRadius: 6,
                          border: '1px solid #cbd5e1',
                          background: '#fff',
                          color: '#059669',
                          cursor: 'pointer',
                        }}
                      >
                        <ThumbsUp size={13} />
                      </button>
                      <button
                        type="button"
                        title="Giảm độ tin cậy (-12%)"
                        disabled={!!busy}
                        onClick={() => handleFeedback(item.id, 'downvote')}
                        style={{
                          padding: '4px 6px',
                          borderRadius: 6,
                          border: '1px solid #cbd5e1',
                          background: '#fff',
                          color: '#dc2626',
                          cursor: 'pointer',
                        }}
                      >
                        <ThumbsDown size={13} />
                      </button>
                      <button
                        type="button"
                        title={item.status === 'archived' ? 'Khôi phục' : 'Lưu trữ'}
                        disabled={!!busy}
                        onClick={() =>
                          handleFeedback(item.id, item.status === 'archived' ? 'restore' : 'archive')
                        }
                        style={{
                          padding: '4px 6px',
                          borderRadius: 6,
                          border: '1px solid #cbd5e1',
                          background: '#fff',
                          color: '#475569',
                          cursor: 'pointer',
                        }}
                      >
                        {item.status === 'archived' ? <RotateCcw size={13} /> : <Archive size={13} />}
                      </button>
                      <button
                        type="button"
                        title="Xóa thẻ tri thức"
                        disabled={!!busy}
                        onClick={() => handleDelete(item.id)}
                        style={{
                          padding: '4px 6px',
                          borderRadius: 6,
                          border: '1px solid #fecaca',
                          background: '#fff',
                          color: '#b91c1c',
                          cursor: 'pointer',
                        }}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Hypothesis Verification Loop */}
      <div style={cardStyle}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 10 }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
              <FlaskConical size={17} color="#059669" />
              Vòng Lặp Giả Thuyết & Tự Kiểm Chứng ({channelDisplayName})
            </h3>
            <p style={{ margin: '3px 0 0', fontSize: 12, color: '#64748b' }}>
              Mỗi quy tắc mới sẽ được đối chiếu với Analytics sau 48h: tăng ≥ +8% → tự tăng uy tín (+12%), giảm ≤ -10% → tự bác bỏ & hạ uy tín (-15%).
            </p>
          </div>
        </div>

        <form onSubmit={handleCreateHypothesis} style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
          <input
            type="text"
            value={hypText}
            onChange={(e) => setHypText(e.target.value)}
            placeholder="Đặt giả thuyết mới (VD: Đưa con số tiền cụ thể vào 8 từ đầu Hook sẽ tăng median views)..."
            style={{ ...inputStyle, flex: 1, minWidth: 260 }}
          />
          <select
            value={hypMetric}
            onChange={(e) => setHypMetric(e.target.value as any)}
            style={{ ...inputStyle, width: 170 }}
          >
            <option value="median_views">Chỉ số: Median Views</option>
            <option value="median_score">Chỉ số: Median Score</option>
            <option value="shares_per_1k">Chỉ số: Shares / 1k</option>
          </select>
          <button
            type="submit"
            disabled={!!busy}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 14px',
              borderRadius: 8,
              border: 'none',
              background: '#059669',
              color: '#fff',
              fontWeight: 700,
              fontSize: 13,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <Plus size={15} />
            Tạo Giả Thuyết
          </button>
        </form>

        {hypotheses.length === 0 ? (
          <div style={{ fontSize: 13, color: '#64748b', padding: 14, textAlign: 'center', background: '#f8fafc', borderRadius: 8 }}>
            Chưa có giả thuyết nào cho kênh này. Giả thuyết mới cũng sẽ tự động tạo mỗi khi bạn chạy AI Tự Học Critic.
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ background: '#f8fafc', color: '#475569', textAlign: 'left' }}>
                  <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Giả thuyết</th>
                  <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Chỉ số</th>
                  <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Baseline → Thực tế</th>
                  <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Trạng thái</th>
                  <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Kết luận kiểm chứng</th>
                </tr>
              </thead>
              <tbody>
                {hypotheses.map((h) => (
                  <tr key={h.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '9px 10px', color: '#0f172a', fontWeight: 500, maxWidth: 360 }}>
                      {h.hypothesis}
                    </td>
                    <td style={{ padding: '9px 10px', color: '#475569' }}>{h.target_metric}</td>
                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                      {h.baseline_value.toLocaleString()}
                      {' → '}
                      {h.observed_value !== null ? h.observed_value.toLocaleString() : '—'}
                      {h.delta_pct !== null && (
                        <span
                          style={{
                            marginLeft: 6,
                            fontWeight: 700,
                            color: h.delta_pct >= 0 ? '#059669' : '#dc2626',
                          }}
                        >
                          ({h.delta_pct >= 0 ? '+' : ''}
                          {h.delta_pct}%)
                        </span>
                      )}
                    </td>
                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                      {h.status === 'validated' ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: '#059669', fontWeight: 700 }}>
                          <CheckCircle2 size={14} /> Đã xác nhận
                        </span>
                      ) : h.status === 'rejected' ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: '#dc2626', fontWeight: 700 }}>
                          <XCircle size={14} /> Bị bác bỏ
                        </span>
                      ) : (
                        <span style={{ color: '#2563eb', fontWeight: 700 }}>Đang theo dõi</span>
                      )}
                    </td>
                    <td style={{ padding: '9px 10px', color: '#475569', fontSize: 12 }}>
                      {h.evidence_note || `Chờ đủ ${h.min_wait_hours}h dữ liệu mới`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
