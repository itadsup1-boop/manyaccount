import { Crosshair, Maximize2, Minimize2, Sparkles, X, ZoomIn, ZoomOut } from 'lucide-react';
import {
  KNOWLEDGE_KIND_LABELS,
  type KnowledgeGraphData,
  type KnowledgeKind,
  type KnowledgeRagResult,
} from '../../types';
import { KIND_COLORS, KIND_ORDER } from './constellationLayout';

interface BrainMapToolbarProps {
  graph: KnowledgeGraphData | null;
  ragChannel: string;
  setRagChannel: (ch: string) => void;
  ragQuery: string;
  setRagQuery: (q: string) => void;
  ragResult: KnowledgeRagResult | null;
  busyAction: string;
  showBridges: boolean;
  setShowBridges: (updater: (v: boolean) => boolean) => void;
  showLabels: boolean;
  setShowLabels: (updater: (v: boolean) => boolean) => void;
  fullscreen: boolean;
  setFullscreen: (updater: (v: boolean) => boolean) => void;
  filterChannel: string;
  filterKind: KnowledgeKind | '';
  setFilterKind: (kind: KnowledgeKind | '') => void;
  onRunRagLaser: (e: React.FormEvent) => void;
  onClearRag: () => void;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onResetFit: () => void;
  onClearFilters: () => void;
}

export function BrainMapToolbar({
  graph,
  ragChannel,
  setRagChannel,
  ragQuery,
  setRagQuery,
  ragResult,
  busyAction,
  showBridges,
  setShowBridges,
  showLabels,
  setShowLabels,
  fullscreen,
  setFullscreen,
  filterChannel,
  filterKind,
  setFilterKind,
  onRunRagLaser,
  onClearRag,
  onZoomIn,
  onZoomOut,
  onResetFit,
  onClearFilters,
}: BrainMapToolbarProps) {
  return (
    <>
      <div
        style={{
          padding: '12px 14px',
          background: '#0f172a',
          borderBottom: '1px solid #1e293b',
          display: 'flex',
          flexWrap: 'wrap',
          gap: 10,
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <form onSubmit={onRunRagLaser} style={{ display: 'flex', flexWrap: 'wrap', gap: 8, flex: 1, minWidth: 320 }}>
          <select
            value={ragChannel}
            onChange={(e) => setRagChannel(e.target.value)}
            style={{
              padding: '7px 10px',
              borderRadius: 8,
              border: '1px solid #334155',
              background: '#1e293b',
              color: '#f8fafc',
              fontSize: 12.5,
              fontWeight: 600,
            }}
          >
            {(graph?.heatmap || [])
              .filter((r) => r.channel_id !== '_global')
              .map((r) => (
                <option key={r.channel_id} value={r.channel_id}>
                  {r.display_name}
                </option>
              ))}
          </select>
          <input
            type="text"
            value={ragQuery}
            onChange={(e) => setRagQuery(e.target.value)}
            placeholder="Mô phỏng tia sáng RAG — gõ thử tiêu đề tin (VD: Giá vàng SJC vượt đỉnh, mức phạt đèn đỏ...)"
            style={{
              flex: 1,
              minWidth: 220,
              padding: '7px 11px',
              borderRadius: 8,
              border: '1px solid #334155',
              background: '#1e293b',
              color: '#f8fafc',
              fontSize: 12.5,
            }}
          />
          <button
            type="submit"
            disabled={busyAction === 'rag'}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 13px',
              borderRadius: 8,
              border: 'none',
              background: '#0284c7',
              color: '#fff',
              fontWeight: 700,
              fontSize: 12.5,
              cursor: 'pointer',
            }}
          >
            <Sparkles size={14} />
            {busyAction === 'rag' ? 'Đang chiếu...' : 'Chiếu Tia RAG'}
          </button>
          {ragResult && (
            <button
              type="button"
              onClick={onClearRag}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                padding: '7px 10px',
                borderRadius: 8,
                border: '1px solid #475569',
                background: 'transparent',
                color: '#cbd5e1',
                fontSize: 12,
                cursor: 'pointer',
              }}
            >
              <X size={13} /> Tắt tia RAG
            </button>
          )}
        </form>

        <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          <button
            type="button"
            onClick={() => setShowBridges((v) => !v)}
            style={{
              padding: '6px 10px',
              borderRadius: 7,
              border: '1px solid #334155',
              background: showBridges ? '#1d4ed8' : '#1e293b',
              color: '#f8fafc',
              fontSize: 11.5,
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            Cầu liên kênh
          </button>
          <button
            type="button"
            onClick={() => setShowLabels((v) => !v)}
            style={{
              padding: '6px 10px',
              borderRadius: 7,
              border: '1px solid #334155',
              background: showLabels ? '#334155' : '#1e293b',
              color: '#f8fafc',
              fontSize: 11.5,
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            Nhãn
          </button>
          <button
            type="button"
            title="Phóng to"
            onClick={onZoomIn}
            style={{ padding: 6, borderRadius: 7, border: '1px solid #334155', background: '#1e293b', color: '#f8fafc', cursor: 'pointer' }}
          >
            <ZoomIn size={14} />
          </button>
          <button
            type="button"
            title="Thu nhỏ"
            onClick={onZoomOut}
            style={{ padding: 6, borderRadius: 7, border: '1px solid #334155', background: '#1e293b', color: '#f8fafc', cursor: 'pointer' }}
          >
            <ZoomOut size={14} />
          </button>
          <button
            type="button"
            title="Căn vừa khung"
            onClick={onResetFit}
            style={{ padding: 6, borderRadius: 7, border: '1px solid #334155', background: '#1e293b', color: '#f8fafc', cursor: 'pointer' }}
          >
            <Crosshair size={14} />
          </button>
          <button
            type="button"
            title={fullscreen ? 'Thu gọn' : 'Toàn màn hình'}
            onClick={() => setFullscreen((v) => !v)}
            style={{ padding: 6, borderRadius: 7, border: '1px solid #334155', background: '#1e293b', color: '#f8fafc', cursor: 'pointer' }}
          >
            {fullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          </button>
        </div>
      </div>

      <div
        style={{
          padding: '8px 14px',
          background: '#0b1120',
          borderBottom: '1px solid #1e293b',
          display: 'flex',
          flexWrap: 'wrap',
          gap: 8,
          alignItems: 'center',
          fontSize: 11.5,
          color: '#cbd5e1',
        }}
      >
        <span style={{ color: '#94a3b8', fontWeight: 700 }}>Chú giải màu (bấm để lọc):</span>
        {KIND_ORDER.map((k) => {
          const active = filterKind === k;
          return (
            <button
              key={k}
              type="button"
              onClick={() => setFilterKind(active ? '' : k)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                padding: '3px 9px',
                borderRadius: 99,
                border: active ? `1px solid ${KIND_COLORS[k]}` : '1px solid #334155',
                background: active ? `${KIND_COLORS[k]}33` : '#111827',
                color: '#f1f5f9',
                fontSize: 11.5,
                fontWeight: active ? 700 : 500,
                cursor: 'pointer',
              }}
            >
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: KIND_COLORS[k] }} />
              {KNOWLEDGE_KIND_LABELS[k]}
            </button>
          );
        })}
        {(filterChannel || filterKind) && (
          <button
            type="button"
            onClick={onClearFilters}
            style={{
              marginLeft: 'auto',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              padding: '3px 9px',
              borderRadius: 99,
              border: '1px solid #60a5fa',
              background: '#1e3a8a',
              color: '#eff6ff',
              fontSize: 11.5,
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            <X size={12} /> Bỏ lọc ({filterChannel || 'Tất cả kênh'}
            {filterKind ? ` · ${KNOWLEDGE_KIND_LABELS[filterKind]}` : ''})
          </button>
        )}
      </div>
    </>
  );
}
