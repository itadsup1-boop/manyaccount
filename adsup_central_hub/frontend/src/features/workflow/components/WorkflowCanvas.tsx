import type { MouseEvent } from 'react';
import { RotateCcw, ZoomIn, ZoomOut } from 'lucide-react';
import {
  CATEGORY_COLORS,
  NODE_H,
  NODE_W,
  computeEdgePath,
  type FlowNode,
  type LiveStats,
  type WorkflowDef,
} from '../types';

interface WorkflowCanvasProps {
  workflow: WorkflowDef;
  selectedNode: FlowNode | undefined;
  stats: LiveStats | null;
  zoom: number;
  pan: { x: number; y: number };
  onZoomIn: () => void;
  onZoomOut: () => void;
  onResetView: () => void;
  onMouseDown: (e: MouseEvent<HTMLDivElement>) => void;
  onMouseMove: (e: MouseEvent<HTMLDivElement>) => void;
  onMouseUp: () => void;
  onSelectNode: (nodeId: string) => void;
}

export function WorkflowCanvas({
  workflow,
  selectedNode,
  stats,
  zoom,
  pan,
  onZoomIn,
  onZoomOut,
  onResetView,
  onMouseDown,
  onMouseMove,
  onMouseUp,
  onSelectNode,
}: WorkflowCanvasProps) {
  const nodeById = Object.fromEntries(workflow.nodes.map((n) => [n.id, n]));

  return (
    <div
      onMouseDown={onMouseDown}
      onMouseMove={onMouseMove}
      onMouseUp={onMouseUp}
      onMouseLeave={onMouseUp}
      style={{
        position: 'relative',
        overflow: 'hidden',
        borderRadius: 12,
        border: '1px solid #cbd5e1',
        backgroundColor: '#f8fafc',
        backgroundImage: 'radial-gradient(#cbd5e1 1.25px, transparent 1.25px)',
        backgroundSize: '22px 22px',
        cursor: 'grab',
        userSelect: 'none',
      }}
    >
      {/* Floating Zoom Controls */}
      <div
        style={{
          position: 'absolute',
          bottom: 14,
          left: 14,
          zIndex: 20,
          display: 'flex',
          alignItems: 'center',
          gap: 4,
          background: '#fff',
          padding: '4px 6px',
          borderRadius: 8,
          border: '1px solid #cbd5e1',
          boxShadow: '0 2px 8px rgba(15,23,42,0.08)',
        }}
      >
        <button type="button" onClick={onZoomOut} style={{ border: 'none', background: 'transparent', padding: 5, cursor: 'pointer' }} title="Thu nhỏ">
          <ZoomOut size={15} />
        </button>
        <span style={{ fontSize: 12, fontWeight: 600, minWidth: 42, textAlign: 'center', color: '#334155' }}>
          {Math.round(zoom * 100)}%
        </span>
        <button type="button" onClick={onZoomIn} style={{ border: 'none', background: 'transparent', padding: 5, cursor: 'pointer' }} title="Phóng to">
          <ZoomIn size={15} />
        </button>
        <button type="button" onClick={onResetView} style={{ border: 'none', background: 'transparent', padding: 5, cursor: 'pointer' }} title="Căn lại">
          <RotateCcw size={14} />
        </button>
      </div>

      {/* Hint badge */}
      <div
        style={{
          position: 'absolute',
          top: 12,
          left: 14,
          zIndex: 20,
          fontSize: 12,
          color: '#475569',
          background: 'rgba(255,255,255,0.92)',
          padding: '5px 10px',
          borderRadius: 99,
          border: '1px solid #e2e8f0',
        }}
      >
        💡 Kéo nền để di chuyển · Bấm vào bất kỳ ô nào để xem chi tiết bên phải
      </div>

      {/* Transformed Stage */}
      <div
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          transformOrigin: '0 0',
          width: workflow.width,
          height: workflow.height,
          position: 'relative',
        }}
      >
        <svg
          width={workflow.width}
          height={workflow.height}
          style={{ position: 'absolute', inset: 0, pointerEvents: 'none', overflow: 'visible' }}
        >
          <defs>
            <marker id="arrow-default" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b" />
            </marker>
            <marker id="arrow-active" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#4f46e5" />
            </marker>
            <marker id="arrow-feedback" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#db2777" />
            </marker>
          </defs>

          {workflow.edges.map((edge, idx) => {
            const src = nodeById[edge.from];
            const dst = nodeById[edge.to];
            if (!src || !dst) return null;
            const { d, labelX, labelY } = computeEdgePath(src, dst, edge.isFeedback);
            const isConnected = selectedNode && (edge.from === selectedNode.id || edge.to === selectedNode.id);
            const strokeColor = edge.isFeedback ? '#db2777' : isConnected ? '#4f46e5' : '#94a3b8';
            const markerEnd = edge.isFeedback
              ? 'url(#arrow-feedback)'
              : isConnected
                ? 'url(#arrow-active)'
                : 'url(#arrow-default)';

            return (
              <g key={`${edge.from}-${edge.to}-${idx}`}>
                <path
                  d={d}
                  fill="none"
                  stroke={strokeColor}
                  strokeWidth={isConnected || edge.isFeedback ? 3 : 2.2}
                  strokeDasharray={edge.isFeedback ? '7 5' : undefined}
                  markerEnd={markerEnd}
                />
                <circle r={isConnected || edge.isFeedback ? 4 : 3} fill={edge.isFeedback ? '#db2777' : '#4f46e5'}>
                  <animateMotion dur={edge.isFeedback ? '3.5s' : '2.8s'} repeatCount="indefinite" path={d} />
                </circle>
                {edge.label && (
                  <g transform={`translate(${labelX}, ${labelY})`}>
                    <rect
                      x={-edge.label.length * 3.4 - 8}
                      y={-11}
                      width={edge.label.length * 6.8 + 16}
                      height={20}
                      rx={10}
                      fill={edge.isFeedback ? '#fdf2f8' : '#ffffff'}
                      stroke={edge.isFeedback ? '#f9a8d4' : '#cbd5e1'}
                    />
                    <text textAnchor="middle" y={3} fontSize={11} fontWeight={600} fill={edge.isFeedback ? '#be185d' : '#475569'}>
                      {edge.label}
                    </text>
                  </g>
                )}
              </g>
            );
          })}
        </svg>

        {workflow.nodes.map((node) => {
          const Icon = node.icon;
          const palette = CATEGORY_COLORS[node.category];
          const isSelected = selectedNode?.id === node.id;
          const badgeText = node.badge ? node.badge(stats) : '';

          return (
            <div
              key={node.id}
              data-flow-node="true"
              onClick={() => onSelectNode(node.id)}
              style={{
                position: 'absolute',
                left: node.x,
                top: node.y,
                width: NODE_W,
                minHeight: NODE_H,
                background: '#fff',
                borderRadius: 12,
                border: isSelected ? `2.5px solid ${palette.border}` : '1.5px solid #cbd5e1',
                boxShadow: isSelected
                  ? `0 0 0 4px ${palette.bg}, 0 8px 20px rgba(15,23,42,0.12)`
                  : '0 3px 10px rgba(15,23,42,0.06)',
                padding: '10px 12px',
                boxSizing: 'border-box',
                cursor: 'pointer',
                transition: 'box-shadow 0.15s ease, border-color 0.15s ease',
              }}
            >
              <span
                style={{
                  position: 'absolute',
                  left: -6,
                  top: NODE_H / 2 - 5,
                  width: 10,
                  height: 10,
                  borderRadius: '50%',
                  background: '#fff',
                  border: `2px solid ${palette.border}`,
                }}
              />
              <span
                style={{
                  position: 'absolute',
                  right: -6,
                  top: NODE_H / 2 - 5,
                  width: 10,
                  height: 10,
                  borderRadius: '50%',
                  background: palette.border,
                  border: '2px solid #fff',
                }}
              />

              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <div
                  style={{
                    width: 36,
                    height: 36,
                    borderRadius: 9,
                    background: palette.iconBg,
                    color: '#fff',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    flexShrink: 0,
                  }}
                >
                  <Icon size={18} />
                </div>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: 13, fontWeight: 700, color: '#0f172a', lineHeight: 1.25 }}>
                    {node.title}
                  </div>
                  <div style={{ fontSize: 11, color: '#64748b', marginTop: 2, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {node.subtitle}
                  </div>
                </div>
              </div>

              {badgeText && (
                <div
                  style={{
                    marginTop: 8,
                    fontSize: 11,
                    fontWeight: 600,
                    color: palette.text,
                    background: palette.bg,
                    padding: '2px 8px',
                    borderRadius: 99,
                    display: 'inline-block',
                  }}
                >
                  ● {badgeText}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
