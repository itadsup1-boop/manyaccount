import { Play, RefreshCw, Rss } from 'lucide-react';
import type { HarvestHistoryItem, KnowledgeSourceItem } from '../../types';
import { HarvesterAddSourceForm, type AddKnowledgeSourcePayload } from './HarvesterAddSourceForm';
import { HarvesterSourceTable } from './HarvesterSourceTable';

interface KnowledgeHarvesterCardProps {
  channelId: string;
  channelDisplayName: string;
  sources: KnowledgeSourceItem[];
  history: HarvestHistoryItem[];
  busy: string;
  onAddSource: (payload: AddKnowledgeSourcePayload) => Promise<void>;
  onUpdateSource?: (
    sourceId: number,
    payload: { list_status?: 'allowed' | 'excluded'; priority?: number },
  ) => Promise<void>;
  onToggleSource: (sourceId: number, enabled: boolean) => Promise<void>;
  onDeleteSource: (sourceId: number) => Promise<void>;
  onRunSource: (sourceId: number) => Promise<void>;
  onRunChannelHarvest: () => Promise<void>;
  onRunAllChannelsHarvest: () => Promise<void>;
  onSeedDefaults: () => Promise<void>;
}

export function KnowledgeHarvesterCard({
  channelId,
  channelDisplayName,
  sources,
  history,
  busy,
  onAddSource,
  onUpdateSource,
  onToggleSource,
  onDeleteSource,
  onRunSource,
  onRunChannelHarvest,
  onRunAllChannelsHarvest,
  onSeedDefaults,
}: KnowledgeHarvesterCardProps) {
  return (
    <div
      style={{
        background: '#fff',
        borderRadius: 12,
        border: '1px solid #e2e8f0',
        padding: 16,
        display: 'flex',
        flexDirection: 'column',
        gap: 14,
      }}
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
            <Rss size={17} color="#ea580c" />
            Nguồn Tự Động Thu Hoạch — Kênh TikTok Đối Thủ / RSS / Google Trends / YouTube ({sources.length} nguồn)
          </h3>
          <p style={{ margin: '3px 0 0', fontSize: 12, color: '#64748b' }}>
            AI Scout chấm <strong>viral_score tương đối theo median kênh</strong> (điều chỉnh tuổi video &amp; engagement), lọc nghiêm thị trường <strong>VN / tiếng Việt / đúng ngành</strong> và <strong>chỉ lưu pattern kỹ thuật</strong> (không sao chép lời thoại hay caption đối thủ).
          </p>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            disabled={!!busy}
            onClick={onSeedDefaults}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 12px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: '#fff',
              color: '#334155',
              fontWeight: 700,
              fontSize: 12,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <RefreshCw size={14} />
            {busy === 'seed-sources' ? 'Đang nạp...' : 'Nạp bộ nguồn chuẩn (6 kênh)'}
          </button>

          <button
            type="button"
            disabled={!!busy}
            onClick={onRunChannelHarvest}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 13px',
              borderRadius: 8,
              border: 'none',
              background: '#ea580c',
              color: '#fff',
              fontWeight: 700,
              fontSize: 12,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <Play size={14} />
            {busy === 'harvest-channel' ? 'Đang thu hoạch...' : `Thu hoạch ${channelDisplayName} ngay`}
          </button>

          <button
            type="button"
            disabled={!!busy}
            onClick={onRunAllChannelsHarvest}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 13px',
              borderRadius: 8,
              border: 'none',
              background: '#0f172a',
              color: '#fff',
              fontWeight: 700,
              fontSize: 12,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <Play size={14} />
            {busy === 'harvest-all' ? 'Đang thu hoạch tất cả...' : 'Thu hoạch tất cả kênh'}
          </button>
        </div>
      </div>

      <HarvesterAddSourceForm
        channelId={channelId}
        channelDisplayName={channelDisplayName}
        busy={busy}
        onAddSource={onAddSource}
      />

      <HarvesterSourceTable
        sources={sources}
        history={history}
        busy={busy}
        onUpdateSource={onUpdateSource}
        onToggleSource={onToggleSource}
        onDeleteSource={onDeleteSource}
        onRunSource={onRunSource}
      />
    </div>
  );
}
