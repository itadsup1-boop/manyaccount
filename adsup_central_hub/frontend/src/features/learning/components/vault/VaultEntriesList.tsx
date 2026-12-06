import { Database } from 'lucide-react';
import {
  KNOWLEDGE_ENTRY_SOURCE_LABELS,
  KNOWLEDGE_KIND_LABELS,
  type KnowledgeEntry,
  type KnowledgeEntrySource,
  type KnowledgeKind,
  type KnowledgeStats,
} from '../../types';
import { VaultEntryCard, type FeedbackAction } from './VaultEntryCard';
import { cardStyle, inputStyle } from './vaultStyles';

export type ScopeFilter = 'channel_and_global' | 'channel_only' | 'global_only' | 'competitor_pool';

interface VaultEntriesListProps {
  channelDisplayName: string;
  entries: KnowledgeEntry[];
  stats: KnowledgeStats | null;
  loading: boolean;
  busy: string;
  scopeFilter: ScopeFilter;
  setScopeFilter: (val: ScopeFilter) => void;
  kindFilter: string;
  setKindFilter: (val: string) => void;
  sourceFilter: string;
  setSourceFilter: (val: string) => void;
  statusFilter: string;
  setStatusFilter: (val: string) => void;
  searchQuery: string;
  setSearchQuery: (val: string) => void;
  onFeedback: (entryId: number, action: FeedbackAction) => void;
  onDelete: (entryId: number) => void;
}

export function VaultEntriesList({
  channelDisplayName,
  entries,
  stats,
  loading,
  busy,
  scopeFilter,
  setScopeFilter,
  kindFilter,
  setKindFilter,
  sourceFilter,
  setSourceFilter,
  statusFilter,
  setStatusFilter,
  searchQuery,
  setSearchQuery,
  onFeedback,
  onDelete,
}: VaultEntriesListProps) {
  return (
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
            onChange={(e) => {
              const next = e.target.value as ScopeFilter;
              setScopeFilter(next);
              if (next === 'competitor_pool' && statusFilter === 'active') {
                setStatusFilter('testing');
              }
            }}
            style={{ ...inputStyle, width: 'auto' }}
          >
            <option value="channel_and_global">Kênh {channelDisplayName} + Chung</option>
            <option value="channel_only">Chỉ riêng {channelDisplayName}</option>
            <option value="global_only">Chỉ Toàn hệ thống</option>
            <option value="competitor_pool">Quan sát đối thủ ({stats?.competitor_staging ?? 0})</option>
          </select>
          <select value={kindFilter} onChange={(e) => setKindFilter(e.target.value)} style={{ ...inputStyle, width: 'auto' }}>
            <option value="">Tất cả loại tri thức</option>
            {(Object.keys(KNOWLEDGE_KIND_LABELS) as KnowledgeKind[]).map((k) => (
              <option key={k} value={k}>
                {KNOWLEDGE_KIND_LABELS[k]}
              </option>
            ))}
          </select>
          <select value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} style={{ ...inputStyle, width: 'auto' }}>
            <option value="">Tất cả nguồn</option>
            {(Object.keys(KNOWLEDGE_ENTRY_SOURCE_LABELS) as KnowledgeEntrySource[]).map((s) => (
              <option key={s} value={s}>
                {KNOWLEDGE_ENTRY_SOURCE_LABELS[s]}
              </option>
            ))}
          </select>
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} style={{ ...inputStyle, width: 'auto' }}>
            <option value="active">Vào Prompt (Approved / Validated)</option>
            <option value="pending">Chờ duyệt (Quan sát / Đề xuất)</option>
            <option value="proposed">Chỉ Đề xuất (Proposed)</option>
            <option value="testing">Chỉ Quan sát / Đang thử nghiệm (Testing)</option>
            <option value="validated">Chỉ Đã kiểm chứng A/B (Validated)</option>
            <option value="approved">Chỉ Duyệt dùng thử (Approved — chưa A/B)</option>
            <option value="rejected">Chỉ Bị bác bỏ (Rejected)</option>
            <option value="archived">Đã lưu trữ (Archived)</option>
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
        <div style={{ padding: 24, textAlign: 'center', color: '#64748b', fontSize: 13 }}>Đang tải Kho Tri Thức...</div>
      ) : entries.length === 0 ? (
        <div style={{ padding: 28, textAlign: 'center', color: '#64748b', fontSize: 13 }}>
          Chưa có thẻ tri thức nào khớp bộ lọc. Bấm <strong>Nạp tinh hoa từ lịch sử Playbook</strong> ở trên để khôi phục ngay toàn bộ bài học Gemini!
        </div>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(360px, 1fr))', gap: 12 }}>
          {entries.map((item) => (
            <VaultEntryCard key={item.id} item={item} busy={busy} onFeedback={onFeedback} onDelete={onDelete} />
          ))}
        </div>
      )}
    </div>
  );
}
