import { Archive, ThumbsDown, ThumbsUp, X } from 'lucide-react';
import {
  KNOWLEDGE_KIND_LABELS,
  VERIFICATION_STAGE_LABELS,
  type VerificationStage,
} from '../../types';
import type { PositionedNode } from './constellationLayout';

interface BrainMapInspectorProps {
  selectedNode: PositionedNode;
  connectedEntries: PositionedNode[];
  maxHeight: number;
  busyAction: string;
  onClose: () => void;
  onSelectNode: (nodeId: string) => void;
  onFilterChannel: (channelId: string) => void;
  onNodeFeedback: (entryId: number, action: 'upvote' | 'downvote' | 'archive') => void;
}

export function BrainMapInspector({
  selectedNode,
  connectedEntries,
  maxHeight,
  busyAction,
  onClose,
  onSelectNode,
  onFilterChannel,
  onNodeFeedback,
}: BrainMapInspectorProps) {
  return (
    <div
      style={{
        width: 340,
        background: '#0f172a',
        borderLeft: '1px solid #1e293b',
        padding: 14,
        color: '#f1f5f9',
        overflowY: 'auto',
        maxHeight,
        display: 'flex',
        flexDirection: 'column',
        gap: 10,
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
        <span
          style={{
            fontSize: 11,
            fontWeight: 700,
            padding: '2px 8px',
            borderRadius: 99,
            background: `${selectedNode.color}28`,
            color: selectedNode.color,
            border: `1px solid ${selectedNode.color}70`,
          }}
        >
          {selectedNode.type === 'entry'
            ? KNOWLEDGE_KIND_LABELS[selectedNode.kind || 'editorial_rule']
            : selectedNode.type === 'channel'
              ? `Kênh · ${selectedNode.count ?? 0} thẻ`
              : selectedNode.type === 'topic'
                ? `Chủ đề · ${selectedNode.count ?? 0} thẻ`
                : 'Não AI Toàn Hệ Thống'}
        </span>
        <button
          type="button"
          onClick={onClose}
          style={{ border: 'none', background: 'transparent', color: '#94a3b8', cursor: 'pointer', padding: 2 }}
        >
          <X size={16} />
        </button>
      </div>

      <div style={{ fontSize: 14, fontWeight: 700, color: '#fff', lineHeight: 1.4 }}>
        {selectedNode.title || selectedNode.label}
      </div>

      {selectedNode.type === 'entry' && selectedNode.entry_id !== undefined ? (
        <>
          <div style={{ fontSize: 13, color: '#cbd5e1', lineHeight: 1.55 }}>{selectedNode.content}</div>

          {selectedNode.example_text && (
            <div
              style={{
                fontSize: 12,
                color: '#e2e8f0',
                background: '#1e293b',
                borderLeft: `3px solid ${selectedNode.color}`,
                padding: '7px 10px',
                borderRadius: 6,
              }}
            >
              Ví dụ: “{selectedNode.example_text}”
            </div>
          )}

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, fontSize: 12 }}>
            <div style={{ background: '#1e293b', padding: 8, borderRadius: 8 }}>
              <div style={{ color: '#94a3b8', fontSize: 10.5 }}>TRẠNG THÁI KIỂM CHỨNG</div>
              <div
                style={{
                  fontSize: 13.5,
                  fontWeight: 800,
                  color: selectedNode.is_experiment_verified ? '#34d399' : '#fbbf24',
                  marginTop: 2,
                }}
              >
                {VERIFICATION_STAGE_LABELS[(selectedNode.verification_stage || 'observation') as VerificationStage]}
              </div>
              <div style={{ fontSize: 10.5, color: '#94a3b8', marginTop: 2 }}>
                Thực chứng A/B: {Math.round((selectedNode.empirical_support ?? 0) * 100)}% · Nguồn:{' '}
                {Math.round((selectedNode.source_quality ?? 0) * 100)}%
              </div>
            </div>
            <div style={{ background: '#1e293b', padding: 8, borderRadius: 8 }}>
              <div style={{ color: '#94a3b8', fontSize: 10.5 }}>LƯỢT RAG DÙNG</div>
              <div style={{ fontSize: 16, fontWeight: 800, color: '#38bdf8' }}>{selectedNode.usage_count ?? 0}x</div>
            </div>
          </div>

          <div style={{ fontSize: 11.5, color: '#94a3b8' }}>
            Kênh: <strong style={{ color: '#f8fafc' }}>{selectedNode.channel_id}</strong> · Nguồn:{' '}
            <strong style={{ color: '#f8fafc' }}>{selectedNode.source}</strong> · Thắng/Thua:{' '}
            <strong style={{ color: '#34d399' }}>+{selectedNode.wins_count ?? 0}</strong>/
            <strong style={{ color: '#f87171' }}>-{selectedNode.losses_count ?? 0}</strong>
          </div>

          {(selectedNode.tags || []).length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
              {(selectedNode.tags || []).map((t) => (
                <span key={t} style={{ fontSize: 10.5, padding: '2px 7px', borderRadius: 99, background: '#1e293b', color: '#cbd5e1' }}>
                  #{t}
                </span>
              ))}
            </div>
          )}

          <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
            <button
              type="button"
              disabled={!!busyAction}
              onClick={() => onNodeFeedback(selectedNode.entry_id!, 'upvote')}
              style={{
                flex: 1,
                display: 'inline-flex',
                justifyContent: 'center',
                alignItems: 'center',
                gap: 5,
                padding: '7px 8px',
                borderRadius: 8,
                border: 'none',
                background: '#059669',
                color: '#fff',
                fontWeight: 700,
                fontSize: 12,
                cursor: 'pointer',
              }}
            >
              <ThumbsUp size={13} /> +8%
            </button>
            <button
              type="button"
              disabled={!!busyAction}
              onClick={() => onNodeFeedback(selectedNode.entry_id!, 'downvote')}
              style={{
                flex: 1,
                display: 'inline-flex',
                justifyContent: 'center',
                alignItems: 'center',
                gap: 5,
                padding: '7px 8px',
                borderRadius: 8,
                border: 'none',
                background: '#dc2626',
                color: '#fff',
                fontWeight: 700,
                fontSize: 12,
                cursor: 'pointer',
              }}
            >
              <ThumbsDown size={13} /> -12%
            </button>
            <button
              type="button"
              disabled={!!busyAction}
              onClick={() => onNodeFeedback(selectedNode.entry_id!, 'archive')}
              title="Ẩn/Lưu trữ thẻ này"
              style={{
                padding: '7px 10px',
                borderRadius: 8,
                border: '1px solid #475569',
                background: '#1e293b',
                color: '#cbd5e1',
                cursor: 'pointer',
              }}
            >
              <Archive size={13} />
            </button>
          </div>
        </>
      ) : (
        <>
          {selectedNode.type === 'channel' && (
            <button
              type="button"
              onClick={() => onFilterChannel(selectedNode.channel_id)}
              style={{
                padding: '7px 10px',
                borderRadius: 8,
                border: 'none',
                background: '#2563eb',
                color: '#fff',
                fontWeight: 700,
                fontSize: 12,
                cursor: 'pointer',
              }}
            >
              Phóng to &amp; lọc riêng kênh này
            </button>
          )}
          <div style={{ fontSize: 12, color: '#94a3b8', fontWeight: 700 }}>
            Các thẻ tri thức trong cụm này ({connectedEntries.length}):
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {connectedEntries.map((ce) => (
              <button
                key={ce.id}
                type="button"
                onClick={() => onSelectNode(ce.id)}
                style={{
                  textAlign: 'left',
                  padding: '8px 9px',
                  borderRadius: 8,
                  border: '1px solid #1e293b',
                  background: '#1e293b',
                  color: '#e2e8f0',
                  cursor: 'pointer',
                  fontSize: 12,
                  lineHeight: 1.4,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                  <span style={{ color: ce.color, fontSize: 10.5, fontWeight: 700 }}>
                    {KNOWLEDGE_KIND_LABELS[ce.kind || 'editorial_rule']}
                  </span>
                  <span style={{ color: ce.is_experiment_verified ? '#34d399' : '#fbbf24', fontSize: 10.5, fontWeight: 700 }}>
                    {VERIFICATION_STAGE_LABELS[(ce.verification_stage || 'observation') as VerificationStage]}
                  </span>
                </div>
                {ce.content?.slice(0, 105)}
                {(ce.content?.length || 0) > 105 ? '…' : ''}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
