import { useMemo } from 'react';
import { VERIFICATION_STAGE_LABELS, type KnowledgeGraphData, type VerificationStage } from '../../types';
import type { PositionedNode } from './constellationLayout';

interface BrainMapDigestProps {
  graph: KnowledgeGraphData;
  nodes: PositionedNode[];
  filterChannel: string;
  onSelectNode: (nodeId: string) => void;
}

export function BrainMapDigest({ graph, nodes, filterChannel, onSelectNode }: BrainMapDigestProps) {
  const digestSummary = useMemo(() => {
    const pool = nodes.filter((n) => {
      if (n.type !== 'entry') return false;
      if (filterChannel) {
        return n.channel_id === filterChannel || (filterChannel !== '_global' && n.channel_id === '_global');
      }
      return true;
    });
    const sortBest = (arr: PositionedNode[]) =>
      [...arr].sort((a, b) => {
        const scoreA = (a.confidence || 0) + (a.channel_id === filterChannel ? 0.15 : 0) + Math.min(0.1, (a.usage_count || 0) * 0.01);
        const scoreB = (b.confidence || 0) + (b.channel_id === filterChannel ? 0.15 : 0) + Math.min(0.1, (b.usage_count || 0) * 0.01);
        return scoreB - scoreA;
      });
    const hooks = sortBest(pool.filter((n) => n.kind === 'hook_pattern' || n.kind === 'competitor_insight')).slice(0, 4);
    const craft = sortBest(pool.filter((n) => n.kind === 'editorial_rule' || n.kind === 'domain_knowledge')).slice(0, 5);
    const antis = sortBest(pool.filter((n) => n.kind === 'anti_pattern')).slice(0, 4);
    return { hooks, craft, antis, total: pool.length };
  }, [filterChannel, nodes]);

  if (digestSummary.total === 0) return null;

  return (
    <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
        <h3 style={{ margin: 0, fontSize: 14.5, color: '#0f172a' }}>
          Tóm Tắt Tinh Hoa AI Đang Nhớ —{' '}
          <span style={{ color: '#7c3aed' }}>
            {filterChannel
              ? graph.heatmap.find((r) => r.channel_id === filterChannel)?.display_name || filterChannel
              : 'Toàn Bộ 6 Kênh + Kỹ Thuật Kể Chuyện Chung'}
          </span>
        </h3>
        <span style={{ fontSize: 11.5, color: '#64748b' }}>
          Bấm vào bất kỳ dòng nào để phóng sáng đúng node đó trên Bản Đồ bên dưới
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12 }}>
        <div style={{ background: '#fffbeb', border: '1px solid #fde68a', borderRadius: 10, padding: 12 }}>
          <div style={{ fontSize: 12, fontWeight: 800, color: '#92400e', marginBottom: 8 }}>
            HOOK &amp; MỞ BÀI THU HÚT NGƯỜI NGHE ({digestSummary.hooks.length})
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {digestSummary.hooks.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectNode(item.id)}
                style={{
                  textAlign: 'left',
                  background: '#fff',
                  border: '1px solid #fcd34d',
                  borderRadius: 7,
                  padding: '7px 9px',
                  cursor: 'pointer',
                  fontSize: 12,
                  color: '#0f172a',
                  lineHeight: 1.4,
                }}
              >
                <div style={{ fontWeight: 700, marginBottom: 2 }}>
                  {item.title}{' '}
                  <span style={{ color: item.is_experiment_verified ? '#059669' : '#6d28d9', fontSize: 10.5 }}>
                    [{VERIFICATION_STAGE_LABELS[(item.verification_stage || 'observation') as VerificationStage]}]
                  </span>
                </div>
                <div style={{ color: '#475569', fontSize: 11.5 }}>
                  {(item.example_text || item.content || '').slice(0, 120)}
                  {(item.example_text || item.content || '').length > 120 ? '…' : ''}
                </div>
              </button>
            ))}
          </div>
        </div>

        <div style={{ background: '#f5f3ff', border: '1px solid #ddd6fe', borderRadius: 10, padding: 12 }}>
          <div style={{ fontSize: 12, fontWeight: 800, color: '#5b21b6', marginBottom: 8 }}>
            KỸ THUẬT KỂ CHUYỆN, GIỮ CHÂN &amp; TÂM LÝ KHÁN GIẢ ({digestSummary.craft.length})
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {digestSummary.craft.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectNode(item.id)}
                style={{
                  textAlign: 'left',
                  background: '#fff',
                  border: '1px solid #c4b5fd',
                  borderRadius: 7,
                  padding: '7px 9px',
                  cursor: 'pointer',
                  fontSize: 12,
                  color: '#0f172a',
                  lineHeight: 1.4,
                }}
              >
                <div style={{ fontWeight: 700, marginBottom: 2 }}>
                  {item.title}{' '}
                  <span style={{ color: '#7c3aed', fontSize: 11 }}>
                    [{item.channel_id === '_global' ? 'Chung' : item.channel_id}]
                  </span>
                </div>
                <div style={{ color: '#475569', fontSize: 11.5 }}>
                  {(item.content || '').slice(0, 125)}
                  {(item.content || '').length > 125 ? '…' : ''}
                </div>
              </button>
            ))}
          </div>
        </div>

        <div style={{ background: '#fef2f2', border: '1px solid #fecaca', borderRadius: 10, padding: 12 }}>
          <div style={{ fontSize: 12, fontWeight: 800, color: '#991b1b', marginBottom: 8 }}>
            LỖI GÂY CHÁN / FLOP CẤM LẶP LẠI ({digestSummary.antis.length})
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {digestSummary.antis.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectNode(item.id)}
                style={{
                  textAlign: 'left',
                  background: '#fff',
                  border: '1px solid #fca5a5',
                  borderRadius: 7,
                  padding: '7px 9px',
                  cursor: 'pointer',
                  fontSize: 12,
                  color: '#0f172a',
                  lineHeight: 1.4,
                }}
              >
                <div style={{ fontWeight: 700, marginBottom: 2 }}>
                  {item.title}{' '}
                  <span style={{ color: '#b91c1c', fontSize: 10.5 }}>
                    [{VERIFICATION_STAGE_LABELS[(item.verification_stage || 'observation') as VerificationStage]}]
                  </span>
                </div>
                <div style={{ color: '#475569', fontSize: 11.5 }}>
                  {(item.content || '').slice(0, 120)}
                  {(item.content || '').length > 120 ? '…' : ''}
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
