import {
  Archive,
  CheckCircle2,
  ExternalLink,
  RotateCcw,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  XCircle,
} from 'lucide-react';
import {
  KNOWLEDGE_ENTRY_SOURCE_LABELS,
  KNOWLEDGE_KIND_LABELS,
  VERIFICATION_METHOD_LABELS,
  VERIFICATION_STAGE_LABELS,
  VERIFICATION_STAGE_STYLES,
  type KnowledgeEntry,
  type KnowledgeEntrySource,
  type VerificationStage,
} from '../../types';
import { KIND_STYLES } from './vaultStyles';

export type FeedbackAction = 'approve' | 'upvote' | 'downvote' | 'reject' | 'archive' | 'restore';

interface VaultEntryCardProps {
  item: KnowledgeEntry;
  busy: string;
  onFeedback: (entryId: number, action: FeedbackAction) => void;
  onDelete: (entryId: number) => void;
}

export function VaultEntryCard({ item, busy, onFeedback, onDelete }: VaultEntryCardProps) {
  const ks = KIND_STYLES[item.kind] || KIND_STYLES.editorial_rule;
  const stage: VerificationStage = item.verification_stage || 'observation';
  const stStyle = VERIFICATION_STAGE_STYLES[stage] || VERIFICATION_STAGE_STYLES.observation;

  return (
    <div
      style={{
        border: '1px solid #e2e8f0',
        borderRadius: 10,
        padding: 12,
        background: item.status === 'archived' || stage === 'rejected' ? '#f8fafc' : '#fff',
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
            background:
              item.channel_id === '_global'
                ? '#e0f2fe'
                : item.channel_id === '_competitor_pool'
                  ? '#ffedd5'
                  : '#f1f5f9',
            color:
              item.channel_id === '_global'
                ? '#0369a1'
                : item.channel_id === '_competitor_pool'
                  ? '#9a3412'
                  : '#334155',
          }}
        >
          {item.channel_id === '_global'
            ? 'Toàn hệ thống'
            : item.channel_id === '_competitor_pool'
              ? 'Quan sát đối thủ'
              : item.channel_id}
        </span>
        <span
          style={{
            fontSize: 10,
            fontWeight: 600,
            padding: '2px 7px',
            borderRadius: 99,
            background: item.source === 'experiment_result' ? '#dcfce7' : '#f8fafc',
            color: item.source === 'experiment_result' ? '#166534' : '#475569',
            border: '1px solid #e2e8f0',
          }}
        >
          {KNOWLEDGE_ENTRY_SOURCE_LABELS[item.source as KnowledgeEntrySource] || item.source}
        </span>
        <span
          style={{
            fontSize: 10.5,
            fontWeight: 800,
            padding: '2px 8px',
            borderRadius: 99,
            background: stStyle.bg,
            color: stStyle.fg,
            border: `1px solid ${stStyle.border}`,
          }}
        >
          {VERIFICATION_STAGE_LABELS[stage]}
        </span>
        {item.operator_approved && !item.is_experiment_verified && (
          <span
            style={{
              fontSize: 10,
              fontWeight: 600,
              padding: '2px 7px',
              borderRadius: 99,
              background: '#eff6ff',
              color: '#1d4ed8',
              border: '1px solid #bfdbfe',
            }}
            title="Người vận hành đã duyệt đưa vào prompt nhưng chưa có kết quả kiểm chứng A/B"
          >
            Duyệt dùng thử (chưa A/B)
          </span>
        )}
        <span style={{ fontSize: 11, color: '#64748b', marginLeft: 'auto' }}>
          Dùng {item.usage_count}x · +{item.wins_count}/-{item.losses_count}
          {(item.duplicate_count ?? 0) > 0 ? ` · Trùng ${item.duplicate_count}x` : ''}
        </span>
      </div>

      <div style={{ fontSize: 13, color: '#0f172a', lineHeight: 1.45, fontWeight: 500 }}>{item.content}</div>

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

      {/* P1 #8: Provenance & Evidence Box */}
      <div
        style={{
          fontSize: 11,
          color: '#475569',
          background: '#f8fafc',
          border: '1px solid #e2e8f0',
          borderRadius: 6,
          padding: '6px 8px',
          display: 'flex',
          flexDirection: 'column',
          gap: 3,
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
          <strong style={{ color: '#0f172a' }}>{item.publisher_name || 'Chưa rõ nguồn'}</strong>
          {item.published_at && <span style={{ color: '#64748b' }}>· {item.published_at.slice(0, 10)}</span>}
          {item.verification_method && (
            <span style={{ fontSize: 10, padding: '1px 6px', borderRadius: 99, background: '#e2e8f0', color: '#334155' }}>
              {VERIFICATION_METHOD_LABELS[item.verification_method] || item.verification_method}
            </span>
          )}
          {item.source_url && item.source_url.startsWith('http') && (
            <a
              href={item.source_url}
              target="_blank"
              rel="noopener noreferrer"
              style={{
                marginLeft: 'auto',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 3,
                color: '#0284c7',
                fontWeight: 700,
                textDecoration: 'none',
              }}
            >
              Mở nguồn
              <ExternalLink size={11} />
            </a>
          )}
        </div>
        {item.evidence_excerpt && item.evidence_excerpt !== item.content && (
          <div style={{ color: '#64748b', lineHeight: 1.35 }}>
            Bằng chứng: “{item.evidence_excerpt.slice(0, 140)}
            {item.evidence_excerpt.length > 140 ? '…' : ''}”
          </div>
        )}
        {((item.related_videos?.length ?? 0) > 0 || (item.related_experiments?.length ?? 0) > 0) && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, fontSize: 10, color: '#64748b' }}>
            {(item.related_experiments || []).slice(0, 2).map((exp) => (
              <span key={exp} style={{ background: '#ede9fe', color: '#5b21b6', padding: '1px 5px', borderRadius: 4 }}>
                {exp}
              </span>
            ))}
            {(item.related_videos || []).slice(0, 1).map((vid) =>
              vid.startsWith('http') ? (
                <a
                  key={vid}
                  href={vid}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ background: '#ffedd5', color: '#9a3412', padding: '1px 5px', borderRadius: 4, textDecoration: 'none' }}
                >
                  Video liên quan ↗
                </a>
              ) : (
                <span key={vid} style={{ background: '#f1f5f9', color: '#475569', padding: '1px 5px', borderRadius: 4 }}>
                  Video: {vid.slice(0, 48)}
                </span>
              ),
            )}
          </div>
        )}
      </div>

      {/* P1 #9: Decomposed Trust & Priority Scores + P1 #7 Embedding Badge */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, fontSize: 11, alignItems: 'center' }}>
        <span style={{ padding: '2px 6px', borderRadius: 4, background: '#f1f5f9', color: '#334155', fontWeight: 600 }}>
          Nguồn {Math.round((item.source_quality ?? 0) * 100)}%
        </span>
        <span
          style={{
            padding: '2px 6px',
            borderRadius: 4,
            background: (item.empirical_support ?? 0) > 0 ? '#dcfce7' : '#fef3c7',
            color: (item.empirical_support ?? 0) > 0 ? '#166534' : '#92400e',
            fontWeight: 700,
          }}
        >
          Thực chứng {Math.round((item.empirical_support ?? 0) * 100)}%
        </span>
        <span style={{ padding: '2px 6px', borderRadius: 4, background: '#f1f5f9', color: '#475569' }}>
          Mới {Math.round((item.freshness ?? 0) * 100)}%
        </span>
        <span style={{ padding: '2px 6px', borderRadius: 4, background: '#e0f2fe', color: '#075985', fontWeight: 700 }}>
          Ưu tiên {Math.round((item.final_priority ?? 0) * 100)}%
        </span>
        <span
          style={{ marginLeft: 'auto', fontSize: 10, fontWeight: 600, color: item.has_embedding ? '#059669' : '#dc2626' }}
          title={item.embedding_error || `${item.embedding_model || 'none'} (${item.embedding_dim || 0}d)`}
        >
          {item.has_embedding ? `Vec ${item.embedding_dim || 0}d` : 'Chưa có vec'}
        </span>
      </div>

      {/* P5 #24: Collapsible 'Do not apply when' guardrail */}
      {(item.do_not_apply_when?.length ?? 0) > 0 && (
        <details style={{ fontSize: 11, color: '#92400e', background: '#fffbeb', border: '1px solid #fde68a', borderRadius: 6, padding: '4px 8px' }}>
          <summary style={{ cursor: 'pointer', fontWeight: 700 }}>
            Không nên áp dụng khi ({item.do_not_apply_when!.length} lưu ý)
          </summary>
          <ul style={{ margin: '4px 0 2px 16px', padding: 0, lineHeight: 1.4 }}>
            {item.do_not_apply_when!.map((rule, idx) => (
              <li key={idx}>{rule}</li>
            ))}
          </ul>
        </details>
      )}

      {/* Tags & Actions */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, marginTop: 'auto' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {item.tags.slice(0, 4).map((t) => (
            <span key={t} style={{ fontSize: 10, padding: '1px 6px', borderRadius: 4, background: '#f1f5f9', color: '#475569' }}>
              #{t}
            </span>
          ))}
        </div>

        <div style={{ display: 'inline-flex', gap: 4 }}>
          {(item.status === 'proposed' || item.status === 'testing') && (
            <>
              <button
                type="button"
                title="Duyệt dùng thử đưa vào Prompt (chưa tính là Đã kiểm chứng A/B)"
                disabled={!!busy}
                onClick={() => onFeedback(item.id, 'approve')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 3,
                  padding: '4px 8px',
                  borderRadius: 6,
                  border: '1px solid #86efac',
                  background: '#ecfdf5',
                  color: '#047857',
                  fontWeight: 700,
                  fontSize: 11,
                  cursor: 'pointer',
                }}
              >
                <CheckCircle2 size={13} />
                Duyệt
              </button>
              <button
                type="button"
                title="Bác bỏ bài học này (chuyển sang Bị bác bỏ)"
                disabled={!!busy}
                onClick={() => onFeedback(item.id, 'reject')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 3,
                  padding: '4px 7px',
                  borderRadius: 6,
                  border: '1px solid #fca5a5',
                  background: '#fef2f2',
                  color: '#b91c1c',
                  fontWeight: 700,
                  fontSize: 11,
                  cursor: 'pointer',
                }}
              >
                <XCircle size={13} />
                Bác bỏ
              </button>
            </>
          )}
          <button
            type="button"
            title="Ghi nhận hiệu quả thực tế (+1 bằng chứng)"
            disabled={!!busy}
            onClick={() => onFeedback(item.id, 'upvote')}
            style={{ padding: '4px 6px', borderRadius: 6, border: '1px solid #cbd5e1', background: '#fff', color: '#059669', cursor: 'pointer' }}
          >
            <ThumbsUp size={13} />
          </button>
          <button
            type="button"
            title="Ghi nhận chưa hiệu quả (-1 điểm ưu tiên)"
            disabled={!!busy}
            onClick={() => onFeedback(item.id, 'downvote')}
            style={{ padding: '4px 6px', borderRadius: 6, border: '1px solid #cbd5e1', background: '#fff', color: '#dc2626', cursor: 'pointer' }}
          >
            <ThumbsDown size={13} />
          </button>
          <button
            type="button"
            title={item.status === 'archived' ? 'Khôi phục' : 'Lưu trữ'}
            disabled={!!busy}
            onClick={() => onFeedback(item.id, item.status === 'archived' ? 'restore' : 'archive')}
            style={{ padding: '4px 6px', borderRadius: 6, border: '1px solid #cbd5e1', background: '#fff', color: '#475569', cursor: 'pointer' }}
          >
            {item.status === 'archived' ? <RotateCcw size={13} /> : <Archive size={13} />}
          </button>
          <button
            type="button"
            title="Xóa thẻ tri thức"
            disabled={!!busy}
            onClick={() => onDelete(item.id)}
            style={{ padding: '4px 6px', borderRadius: 6, border: '1px solid #fecaca', background: '#fff', color: '#b91c1c', cursor: 'pointer' }}
          >
            <Trash2 size={13} />
          </button>
        </div>
      </div>
    </div>
  );
}
