import type { VideoDecisionLogItem } from '../../types';
import { OUTCOME_META, cardStyle } from './styles';

interface DecisionLogListProps {
  items: VideoDecisionLogItem[];
  loading: boolean;
  selectedId: string;
  onSelect: (decisionId: string) => void;
}

export function DecisionLogList({ items, loading, selectedId, onSelect }: DecisionLogListProps) {
  return (
    <div style={{ ...cardStyle, padding: 12, maxHeight: 760, overflowY: 'auto' }}>
      <div style={{ fontSize: 12.5, fontWeight: 800, color: '#334155', marginBottom: 10 }}>
        Danh Sách Video ({items.length})
      </div>
      {loading && items.length === 0 ? (
        <div style={{ padding: 24, textAlign: 'center', color: '#64748b', fontSize: 13 }}>
          Đang tải nhật ký quyết định...
        </div>
      ) : items.length === 0 ? (
        <div style={{ padding: 20, textAlign: 'center', color: '#64748b', fontSize: 12.5, lineHeight: 1.5 }}>
          Chưa có nhật ký video nào cho bộ lọc này. Hãy bấm <strong>Đồng bộ từ Ledger &amp; Analytics</strong> hoặc sản xuất video mới.
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {items.map((item) => {
            const isSelected = item.decision_id === selectedId;
            const om = OUTCOME_META[item.outcome_status] || OUTCOME_META.pending_publish;
            const views = item.post_publish_results?.views ?? 0;
            const title =
              item.selected_hook_and_script?.title_tiktok ||
              item.article_title ||
              item.selected_hook_and_script?.selected_hook ||
              item.decision_id;
            return (
              <button
                key={item.decision_id}
                type="button"
                onClick={() => onSelect(item.decision_id)}
                style={{
                  textAlign: 'left',
                  padding: 10,
                  borderRadius: 10,
                  border: isSelected ? '2px solid #0f766e' : '1px solid #e2e8f0',
                  background: isSelected ? '#f0fdfa' : '#fff',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 5,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                  <span
                    style={{
                      fontSize: 10.5,
                      fontWeight: 700,
                      padding: '2px 7px',
                      borderRadius: 99,
                      background: om.bg,
                      color: om.fg,
                      border: `1px solid ${om.border}`,
                    }}
                  >
                    {om.label}
                  </span>
                  <span style={{ fontSize: 10.5, color: '#64748b' }}>
                    {item.created_at?.slice(0, 10) || '—'}
                  </span>
                </div>
                <div style={{ fontSize: 12.5, fontWeight: 700, color: '#0f172a', lineHeight: 1.35 }}>
                  {title.slice(0, 95)}
                  {title.length > 95 ? '…' : ''}
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, fontSize: 11, color: '#64748b' }}>
                  <span>{item.channel_id}</span>
                  <span>· RAG: {item.rag_knowledge_used?.length ?? 0}</span>
                  {item.experiment_id && <span style={{ color: '#6d28d9', fontWeight: 600 }}>· A/B: {item.experiment_variant || 'on'}</span>}
                  {views > 0 && (
                    <span style={{ marginLeft: 'auto', fontWeight: 700, color: '#0f172a' }}>
                      {views.toLocaleString('vi-VN')} views
                    </span>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
