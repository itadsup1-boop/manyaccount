import { useCallback, useEffect, useState } from 'react';
import { learningApi } from '../../../../api/learningApi';
import type {
  HarvestHistoryItem,
  KnowledgeEntry,
  KnowledgeSourceItem,
  KnowledgeStats,
  LearningHypothesis,
} from '../../types';
import type { AddKnowledgeSourcePayload } from '../harvester/HarvesterAddSourceForm';
import { KnowledgeHarvesterCard } from '../harvester/KnowledgeHarvesterCard';
import { VaultEntriesList, type ScopeFilter } from './VaultEntriesList';
import type { FeedbackAction } from './VaultEntryCard';
import { VaultHypothesisSection } from './VaultHypothesisSection';
import { VaultIngestionCard } from './VaultIngestionCard';
import { VaultRagTesterCard } from './VaultRagTesterCard';
import { VaultStatsHeader } from './VaultStatsHeader';

interface KnowledgeVaultPanelProps {
  channelId: string;
  channelDisplayName: string;
}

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

  const [scopeFilter, setScopeFilter] = useState<ScopeFilter>('channel_and_global');
  const [kindFilter, setKindFilter] = useState<string>('');
  const [sourceFilter, setSourceFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('active');
  const [searchQuery, setSearchQuery] = useState<string>('');

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const targetChannel =
        scopeFilter === 'global_only'
          ? '_global'
          : scopeFilter === 'competitor_pool'
            ? '_competitor_pool'
            : channelId;
      const includeGlobal = scopeFilter === 'channel_and_global';
      const [vaultRes, hypRes, srcRes] = await Promise.all([
        learningApi.listKnowledge<{ items: KnowledgeEntry[]; stats: KnowledgeStats }>({
          channel_id: targetChannel,
          kind: kindFilter || undefined,
          source: sourceFilter || undefined,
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
  }, [channelId, scopeFilter, kindFilter, sourceFilter, statusFilter, searchQuery]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const waitForHarvestJob = async <T = any>(initial: any, progressLabel: string): Promise<T> => {
    if (!initial || initial.status !== 'accepted' || !initial.job_id) {
      return initial as T;
    }
    const jobId = String(initial.job_id);
    for (let i = 0; i < 150; i++) {
      await new Promise((resolve) => setTimeout(resolve, 2500));
      const job = await learningApi.getHarvestJob<{
        status: 'running' | 'done' | 'error';
        result?: T;
        error?: string;
        elapsed_sec?: number;
      }>(jobId);
      if (job.status === 'done') return (job.result || {}) as T;
      if (job.status === 'error') throw new Error(job.error || 'Tác vụ thu hoạch gặp lỗi.');
      setBanner({
        type: 'ok',
        text: `Đang chạy nền ${progressLabel} (${Math.round(job.elapsed_sec ?? (i + 1) * 2.5)}s — đang quét, tách thoại Whisper & phân tích Gemini)...`,
      });
    }
    throw new Error('Tác vụ chạy quá 6 phút, hãy F5 kiểm tra lại kho tri thức sau ít phút.');
  };

  const handleBackfill = async () => {
    setBusy('backfill');
    setBanner(null);
    try {
      const res = await learningApi.backfillKnowledge<{ channels: number; created: number; reinforced: number }>();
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

  const handleBackfillEmbeddings = async () => {
    setBusy('embeddings');
    setBanner(null);
    try {
      const res = await learningApi.backfillEmbeddings<{ processed: number; succeeded: number; failed: number }>({
        only_active: false,
        force: false,
      });
      setBanner({
        type: res.failed > 0 && res.succeeded === 0 ? 'err' : 'ok',
        text: `Embedding backfill/retry hoàn tất: xử lý ${res.processed}, thành công ${res.succeeded}, lỗi ${res.failed}.`,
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
        provisional?: LearningHypothesis[];
      }>(force);
      const provCount = res.provisional?.length ?? res.pending.length;
      setBanner({
        type: 'ok',
        text: `Cập nhật kiểm chứng: ${res.validated.length} đã xác nhận (đủ ≥30/nhánh), ${res.rejected.length} bác bỏ, ${provCount} đang thu thập mẫu (chỉ cập nhật báo cáo tạm thời).`,
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleAddSource = async (payload: AddKnowledgeSourcePayload) => {
    setBusy('add-source');
    setBanner(null);
    try {
      const res = await learningApi.addKnowledgeSource<{ created: boolean }>(payload);
      setBanner({
        type: 'ok',
        text: res.created
          ? 'Đã thêm nguồn / đối thủ kèm hồ sơ thị trường P3 (sẽ lọc VN/tiếng Việt/đúng ngành tự động).'
          : 'Nguồn URL này đã tồn tại trong danh sách.',
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleUpdateSource = async (sourceId: number, payload: { list_status?: 'allowed' | 'excluded'; priority?: number }) => {
    setBusy(`upd-src-${sourceId}`);
    try {
      await learningApi.updateKnowledgeSource(sourceId, payload);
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
    setBanner({ type: 'ok', text: `Đang khởi chạy thu hoạch nguồn #${sourceId} (chạy nền)...` });
    try {
      const started = await learningApi.runKnowledgeSource<any>(sourceId, true);
      const res = await waitForHarvestJob<{
        label: string;
        status?: string;
        processed_items?: number;
        created?: number;
        reinforced?: number;
        skipped_duplicate?: number;
        daily_cap?: number;
        errors?: string[];
      }>(started, `nguồn #${sourceId}`);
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
    setBanner({ type: 'ok', text: `Đang thu hoạch nền cho kênh ${channelDisplayName}...` });
    try {
      const started = await learningApi.runChannelKnowledgeHarvest<any>(channelId, true);
      const res = await waitForHarvestJob<{ sources_ran?: number; created?: number; reinforced?: number }>(
        started,
        `kênh ${channelDisplayName}`,
      );
      setBanner({
        type: 'ok',
        text: `Đã chạy ${res.sources_ran ?? 0} nguồn tự học cho ${channelDisplayName}: +${res.created ?? 0} thẻ tri thức mới, củng cố ${res.reinforced ?? 0} thẻ.`,
      });
      await loadData();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  const handleRunAllChannelsHarvest = async () => {
    setBusy('harvest-all');
    setBanner({ type: 'ok', text: 'Đang thu hoạch nền cho toàn bộ 6 kênh (không bị timeout Cloudflare)...' });
    try {
      const started = await learningApi.runChannelKnowledgeHarvest<any>('', true);
      const res = await waitForHarvestJob<{ sources_ran?: number; created?: number; reinforced?: number }>(
        started,
        'toàn bộ 6 kênh',
      );
      setBanner({
        type: 'ok',
        text: `Đã thu hoạch toàn hệ thống (${res.sources_ran ?? 0} nguồn đang bật trên tất cả kênh): +${res.created ?? 0} thẻ mới, củng cố ${res.reinforced ?? 0} thẻ.`,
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
      const res = await learningApi.seedDefaultKnowledgeSources<{ created: number; total: number }>();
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

  const handleFeedback = async (entryId: number, action: FeedbackAction) => {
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

      <VaultStatsHeader
        channelDisplayName={channelDisplayName}
        stats={stats}
        busy={busy}
        onSelectStatusFilter={setStatusFilter}
        onBackfillPlaybooks={handleBackfill}
        onBackfillEmbeddings={handleBackfillEmbeddings}
        onEvaluateHypotheses={() => handleEvaluateHypotheses(true)}
      />

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: 16 }}>
        <VaultIngestionCard
          channelId={channelId}
          channelDisplayName={channelDisplayName}
          busy={busy}
          setBusy={setBusy}
          setBanner={setBanner}
          waitForHarvestJob={waitForHarvestJob}
          onReload={loadData}
        />
        <VaultRagTesterCard
          channelId={channelId}
          channelDisplayName={channelDisplayName}
          busy={busy}
          setBusy={setBusy}
          setBanner={setBanner}
        />
      </div>

      <KnowledgeHarvesterCard
        channelId={channelId}
        channelDisplayName={channelDisplayName}
        sources={sources}
        history={harvestHistory}
        busy={busy}
        onAddSource={handleAddSource}
        onUpdateSource={handleUpdateSource}
        onToggleSource={handleToggleSource}
        onDeleteSource={handleDeleteSource}
        onRunSource={handleRunSource}
        onRunChannelHarvest={handleRunChannelHarvest}
        onRunAllChannelsHarvest={handleRunAllChannelsHarvest}
        onSeedDefaults={handleSeedDefaultSources}
      />

      <VaultEntriesList
        channelDisplayName={channelDisplayName}
        entries={entries}
        stats={stats}
        loading={loading}
        busy={busy}
        scopeFilter={scopeFilter}
        setScopeFilter={setScopeFilter}
        kindFilter={kindFilter}
        setKindFilter={setKindFilter}
        sourceFilter={sourceFilter}
        setSourceFilter={setSourceFilter}
        statusFilter={statusFilter}
        setStatusFilter={setStatusFilter}
        searchQuery={searchQuery}
        setSearchQuery={setSearchQuery}
        onFeedback={handleFeedback}
        onDelete={handleDelete}
      />

      <VaultHypothesisSection
        channelId={channelId}
        channelDisplayName={channelDisplayName}
        entries={entries}
        hypotheses={hypotheses}
        busy={busy}
        setBusy={setBusy}
        setBanner={setBanner}
        onReload={loadData}
      />
    </div>
  );
}
