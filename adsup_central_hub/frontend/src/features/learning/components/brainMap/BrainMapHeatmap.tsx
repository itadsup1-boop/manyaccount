import { useMemo } from 'react';
import { Network, RefreshCw, Sparkles } from 'lucide-react';
import { KNOWLEDGE_KIND_LABELS, type KnowledgeGraphData, type KnowledgeKind } from '../../types';
import { KIND_COLORS, KIND_ORDER, heatCellBg } from './constellationLayout';

interface BrainMapHeatmapProps {
  graph: KnowledgeGraphData;
  filterChannel: string;
  filterKind: KnowledgeKind | '';
  busyAction: string;
  onSelectChannel: (channelId: string) => void;
  onSelectCell: (channelId: string, kind: KnowledgeKind) => void;
  onSeedGlobalCraft: () => void;
  onRefresh: () => void;
}

export function BrainMapHeatmap({
  graph,
  filterChannel,
  filterKind,
  busyAction,
  onSelectChannel,
  onSelectCell,
  onSeedGlobalCraft,
  onRefresh,
}: BrainMapHeatmapProps) {
  const maxByKind = useMemo(() => {
    const res: Record<KnowledgeKind, number> = {
      hook_pattern: 1,
      editorial_rule: 1,
      domain_knowledge: 1,
      competitor_insight: 1,
      anti_pattern: 1,
    };
    (graph.heatmap || []).forEach((row) => {
      KIND_ORDER.forEach((k) => {
        res[k] = Math.max(res[k], row.counts[k] || 0);
      });
    });
    return res;
  }, [graph]);

  return (
    <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 10, marginBottom: 12 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
            <Network size={17} color="#7c3aed" />
            Ma Trận Phủ Tri Thức Toàn Hệ Thống (Heatmap — Nhìn Phát Thấy Mạnh / Thiếu)
          </h3>
          <p style={{ margin: '3px 0 0', fontSize: 12, color: '#64748b' }}>
            Tổng <strong>{graph.summary.total_entries}</strong> thẻ tri thức ·{' '}
            <strong>{graph.summary.total_nodes}</strong> node ·{' '}
            <strong>{graph.summary.cross_bridges}</strong> cầu nối liên kênh · Đã kiểm chứng A/B:{' '}
            <strong style={{ color: '#059669' }}>{graph.summary.total_verified ?? 0}</strong>{' '}
            (Quan sát: {graph.summary.by_verification_stage?.observation ?? 0} · Đề xuất:{' '}
            {graph.summary.by_verification_stage?.proposed ?? 0} · Đang thử nghiệm:{' '}
            {graph.summary.by_verification_stage?.testing ?? 0} · Bị bác bỏ:{' '}
            {graph.summary.by_verification_stage?.rejected ?? 0}). Bấm vào hàng kênh hoặc ô để phóng to.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            disabled={busyAction === 'seed-craft'}
            onClick={onSeedGlobalCraft}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 12px',
              borderRadius: 8,
              border: '1px solid #c4b5fd',
              background: '#f5f3ff',
              color: '#5b21b6',
              fontWeight: 700,
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            <Sparkles size={14} />
            {busyAction === 'seed-craft' ? 'Đang nạp...' : 'Nạp 12 Kỹ Thuật Kể Chuyện Chung'}
          </button>
          <button
            type="button"
            onClick={onRefresh}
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
              cursor: 'pointer',
            }}
          >
            <RefreshCw size={14} /> Làm mới bản đồ
          </button>
        </div>
      </div>

      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
          <thead>
            <tr style={{ background: '#f8fafc', color: '#475569' }}>
              <th style={{ padding: '8px 10px', textAlign: 'left', borderBottom: '1px solid #e2e8f0' }}>Kênh / Phạm vi</th>
              {KIND_ORDER.map((k) => (
                <th key={k} style={{ padding: '8px 8px', textAlign: 'center', borderBottom: '1px solid #e2e8f0', whiteSpace: 'nowrap' }}>
                  <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', background: KIND_COLORS[k], marginRight: 5 }} />
                  {KNOWLEDGE_KIND_LABELS[k]}
                </th>
              ))}
              <th style={{ padding: '8px 8px', textAlign: 'center', borderBottom: '1px solid #e2e8f0' }}>Tổng</th>
              <th style={{ padding: '8px 8px', textAlign: 'center', borderBottom: '1px solid #e2e8f0' }}>Đã kiểm chứng A/B</th>
              <th style={{ padding: '8px 8px', textAlign: 'center', borderBottom: '1px solid #e2e8f0' }}>Nguồn RSS</th>
            </tr>
          </thead>
          <tbody>
            {graph.heatmap.map((row) => {
              const isRowSelected = filterChannel === row.channel_id;
              return (
                <tr key={row.channel_id} style={{ borderBottom: '1px solid #f1f5f9', background: isRowSelected ? '#eff6ff' : 'transparent' }}>
                  <td style={{ padding: '7px 10px' }}>
                    <button
                      type="button"
                      onClick={() => onSelectChannel(row.channel_id)}
                      style={{
                        border: 'none',
                        background: 'transparent',
                        padding: 0,
                        cursor: 'pointer',
                        textAlign: 'left',
                        fontWeight: 700,
                        color: row.channel_id === '_global' ? '#0369a1' : '#0f172a',
                        fontSize: 13,
                      }}
                    >
                      {row.display_name}
                      {row.total === 0 && <span style={{ marginLeft: 6, fontSize: 10, color: '#d97706', fontWeight: 700 }}>(Chưa nạp)</span>}
                    </button>
                  </td>
                  {KIND_ORDER.map((k) => {
                    const cnt = row.counts[k] || 0;
                    const cellStyle = heatCellBg(k, cnt, maxByKind[k]);
                    const activeCell = filterChannel === row.channel_id && filterKind === k;
                    return (
                      <td key={k} style={{ padding: '4px 5px', textAlign: 'center' }}>
                        <button
                          type="button"
                          onClick={() => onSelectCell(row.channel_id, k)}
                          style={{
                            width: '100%',
                            minWidth: 54,
                            padding: '6px 8px',
                            borderRadius: 7,
                            border: activeCell ? '2px solid #0f172a' : cnt === 0 ? '1px dashed #cbd5e1' : '1px solid transparent',
                            background: cellStyle.bg,
                            color: cellStyle.fg,
                            fontWeight: cnt > 0 ? 800 : 500,
                            fontSize: 12,
                            cursor: 'pointer',
                          }}
                        >
                          {cnt > 0 ? cnt : 'Trống'}
                        </button>
                      </td>
                    );
                  })}
                  <td style={{ padding: '7px 8px', textAlign: 'center', fontWeight: 800, color: '#0f172a' }}>{row.total}</td>
                  <td style={{ padding: '7px 8px', textAlign: 'center', fontWeight: 700, color: (row.verified_count ?? 0) > 0 ? '#059669' : '#64748b' }}>
                    {row.total > 0 ? `${row.verified_count ?? 0}/${row.total}` : '—'}
                  </td>
                  <td style={{ padding: '7px 8px', textAlign: 'center', color: '#475569' }}>{row.sources_count}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
