import { useEffect, useMemo, useRef, useState } from 'react';
import {
  KNOWLEDGE_KIND_LABELS,
  VERIFICATION_STAGE_LABELS,
  VERIFICATION_STAGE_STYLES,
  type KnowledgeGraphData,
  type KnowledgeKind,
  type KnowledgeRagResult,
  type VerificationStage,
} from '../../types';
import type { ChannelCenterInfo, PositionedNode } from './constellationLayout';

interface BrainMapCanvasProps {
  graph: KnowledgeGraphData | null;
  nodesRef: React.MutableRefObject<PositionedNode[]>;
  layoutNodes: PositionedNode[];
  channelCenters: Record<string, ChannelCenterInfo>;
  cameraRef: React.MutableRefObject<{ x: number; y: number; zoom: number }>;
  canvasSize: { width: number; height: number };
  setCanvasSize: (size: { width: number; height: number }) => void;
  fullscreen: boolean;
  filterChannel: string;
  filterKind: KnowledgeKind | '';
  showBridges: boolean;
  showLabels: boolean;
  selectedNodeId: string | null;
  setSelectedNodeId: (id: string | null) => void;
  ragResult: KnowledgeRagResult | null;
}

export function BrainMapCanvas({
  graph,
  nodesRef,
  layoutNodes,
  channelCenters,
  cameraRef,
  canvasSize,
  setCanvasSize,
  fullscreen,
  filterChannel,
  filterKind,
  showBridges,
  showLabels,
  selectedNodeId,
  setSelectedNodeId,
  ragResult,
}: BrainMapCanvasProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [hoveredNode, setHoveredNode] = useState<{
    node: PositionedNode;
    clientX: number;
    clientY: number;
  } | null>(null);
  const dragStateRef = useRef<{
    mode: 'none' | 'pan' | 'node';
    startX: number;
    startY: number;
    camStartX: number;
    camStartY: number;
    nodeId?: string;
    moved: boolean;
  }>({ mode: 'none', startX: 0, startY: 0, camStartX: 0, camStartY: 0, moved: false });

  const topStarNodeIds = useMemo(() => {
    const ids = new Set<string>();
    const byCh = new Map<string, PositionedNode[]>();
    layoutNodes.forEach((n) => {
      if (n.type !== 'entry') return;
      const list = byCh.get(n.channel_id) || [];
      list.push(n);
      byCh.set(n.channel_id, list);
    });
    byCh.forEach((list) => {
      const top = [...list]
        .sort((a, b) => (b.confidence || 0) * 100 + (b.usage_count || 0) - ((a.confidence || 0) * 100 + (a.usage_count || 0)))
        .slice(0, 2);
      top.forEach((item) => ids.add(item.id));
    });
    return ids;
  }, [layoutNodes]);

  const ragHighlightMap = useMemo(() => {
    const m = new Map<string, { relevance: number; scope: string }>();
    if (!ragResult) return m;
    ragResult.items.forEach((item) => {
      m.set(`entry:${item.id}`, { relevance: item.relevance_score ?? 0, scope: item.scope || 'channel' });
    });
    return m;
  }, [ragResult]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.max(320, Math.floor(entry.contentRect.width));
        const h = fullscreen ? Math.max(540, window.innerHeight - 190) : 590;
        setCanvasSize({ width: w, height: h });
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [fullscreen, setCanvasSize]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !graph) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let rafId = 0;
    const render = (timeMs: number) => {
      const dpr = window.devicePixelRatio || 1;
      const { width, height } = canvasSize;
      if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
        canvas.width = Math.floor(width * dpr);
        canvas.height = Math.floor(height * dpr);
      }

      ctx.save();
      ctx.scale(dpr, dpr);

      const grad = ctx.createRadialGradient(width / 2, height / 2, 40, width / 2, height / 2, Math.max(width, height) * 0.72);
      grad.addColorStop(0, '#0f172a');
      grad.addColorStop(1, '#070b14');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, height);

      const cam = cameraRef.current;

      ctx.strokeStyle = 'rgba(148, 163, 184, 0.05)';
      ctx.lineWidth = 1;
      const gridStep = 70 * cam.zoom;
      if (gridStep >= 18) {
        const ox = (((width / 2 + cam.x * cam.zoom) % gridStep) + gridStep) % gridStep;
        const oy = (((height / 2 + cam.y * cam.zoom) % gridStep) + gridStep) % gridStep;
        for (let gx = ox; gx < width; gx += gridStep) {
          ctx.beginPath();
          ctx.moveTo(gx, 0);
          ctx.lineTo(gx, height);
          ctx.stroke();
        }
        for (let gy = oy; gy < height; gy += gridStep) {
          ctx.beginPath();
          ctx.moveTo(0, gy);
          ctx.lineTo(width, gy);
          ctx.stroke();
        }
      }

      ctx.translate(width / 2, height / 2);
      ctx.scale(cam.zoom, cam.zoom);
      ctx.translate(cam.x, cam.y);

      const hasRag = ragHighlightMap.size > 0;
      const nodesById = new Map<string, PositionedNode>();
      nodesRef.current.forEach((n) => nodesById.set(n.id, n));

      const isNodeFocused = (n: PositionedNode): boolean => {
        if (hasRag) {
          if (n.type === 'entry') return ragHighlightMap.has(n.id);
          if (n.type === 'channel') return n.channel_id === ragResult?.channel_id;
          return n.type === 'core';
        }
        if (filterChannel && n.channel_id !== filterChannel && n.type !== 'core') return false;
        if (filterKind && n.type === 'entry' && n.kind !== filterKind) return false;
        return true;
      };

      Object.entries(channelCenters).forEach(([cid, info]) => {
        if (cid === '_global') return;
        const dimmed = (filterChannel && filterChannel !== cid) || (hasRag && ragResult?.channel_id !== cid);
        ctx.save();
        ctx.beginPath();
        ctx.arc(info.x, info.y, 175, 0, Math.PI * 2);
        ctx.fillStyle = dimmed ? 'rgba(148, 163, 184, 0.015)' : `${info.color}10`;
        ctx.fill();
        ctx.strokeStyle = dimmed ? 'rgba(148, 163, 184, 0.05)' : `${info.color}30`;
        ctx.lineWidth = 1.2;
        ctx.setLineDash([5, 6]);
        ctx.stroke();
        ctx.restore();
      });

      graph.edges.forEach((edge) => {
        if (edge.kind === 'cross_bridge' && !showBridges) return;
        const src = nodesById.get(edge.source);
        const dst = nodesById.get(edge.target);
        if (!src || !dst) return;
        const focused = isNodeFocused(src) && isNodeFocused(dst);
        ctx.save();
        ctx.beginPath();
        if (edge.kind === 'cross_bridge') {
          const midX = ((src.x + dst.x) / 2) * 0.86;
          const midY = ((src.y + dst.y) / 2) * 0.86;
          ctx.moveTo(src.x, src.y);
          ctx.quadraticCurveTo(midX, midY, dst.x, dst.y);
          ctx.setLineDash([4, 5]);
          ctx.strokeStyle = focused ? 'rgba(56, 189, 248, 0.34)' : 'rgba(148, 163, 184, 0.04)';
          ctx.lineWidth = focused ? 1.2 : 0.6;
        } else if (edge.kind === 'core_channel') {
          ctx.moveTo(src.x, src.y);
          ctx.lineTo(dst.x, dst.y);
          ctx.strokeStyle = focused ? 'rgba(148, 163, 184, 0.36)' : 'rgba(148, 163, 184, 0.08)';
          ctx.lineWidth = 1.8;
        } else {
          ctx.moveTo(src.x, src.y);
          ctx.lineTo(dst.x, dst.y);
          ctx.strokeStyle = focused ? 'rgba(148, 163, 184, 0.22)' : 'rgba(148, 163, 184, 0.04)';
          ctx.lineWidth = edge.kind === 'channel_topic' ? 1.4 : 0.9;
        }
        ctx.stroke();
        ctx.restore();
      });

      if (hasRag && ragResult) {
        const originNode = nodesById.get(`ch:${ragResult.channel_id}`) || nodesById.get('hub:_global');
        if (originNode) {
          const pulsePhase = (timeMs % 1800) / 1800;
          ragHighlightMap.forEach((meta, entryNodeId) => {
            const target = nodesById.get(entryNodeId);
            if (!target) return;
            ctx.save();
            ctx.beginPath();
            ctx.moveTo(originNode.x, originNode.y);
            ctx.lineTo(target.x, target.y);
            ctx.strokeStyle = 'rgba(56, 189, 248, 0.85)';
            ctx.lineWidth = 2.6;
            ctx.shadowColor = '#38bdf8';
            ctx.shadowBlur = 12;
            ctx.stroke();
            const lx = originNode.x + (target.x - originNode.x) * pulsePhase;
            const ly = originNode.y + (target.y - originNode.y) * pulsePhase;
            ctx.beginPath();
            ctx.arc(lx, ly, 4.2, 0, Math.PI * 2);
            ctx.fillStyle = '#fef08a';
            ctx.fill();
            ctx.restore();

            ctx.save();
            const badgeText = `RAG ${Math.round(meta.relevance * 100)}%`;
            ctx.font = 'bold 11px Inter, system-ui, sans-serif';
            const tw = ctx.measureText(badgeText).width + 10;
            const bx = target.x - tw / 2;
            const by = target.y - target.r - 22;
            ctx.fillStyle = '#0284c7';
            ctx.beginPath();
            ctx.roundRect(bx, by, tw, 17, 6);
            ctx.fill();
            ctx.fillStyle = '#ffffff';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(badgeText, target.x, by + 8.5);
            ctx.restore();
          });
        }
      }

      nodesRef.current.forEach((n) => {
        const focused = isNodeFocused(n);
        const isSelected = selectedNodeId === n.id;
        const isRagHit = ragHighlightMap.has(n.id);

        ctx.save();
        ctx.globalAlpha = focused || isSelected ? 1 : 0.14;
        if (isSelected || isRagHit || n.type === 'core' || n.type === 'channel') {
          ctx.shadowColor = isRagHit ? '#38bdf8' : n.color;
          ctx.shadowBlur = isSelected || isRagHit ? 20 : 12;
        }
        ctx.beginPath();
        ctx.arc(n.x, n.y, isRagHit ? n.r + 2.5 : n.r, 0, Math.PI * 2);
        ctx.fillStyle = n.color;
        ctx.fill();

        if (isSelected || isRagHit) {
          ctx.lineWidth = 2.6;
          ctx.strokeStyle = '#ffffff';
          ctx.stroke();
        } else if (n.type === 'core' || n.type === 'channel') {
          ctx.lineWidth = 2;
          ctx.strokeStyle = 'rgba(255,255,255,0.65)';
          ctx.stroke();
        } else if (n.type === 'topic') {
          ctx.lineWidth = 1.5;
          ctx.strokeStyle = '#64748b';
          ctx.stroke();
        }
        ctx.restore();

        if (showLabels && (focused || isSelected)) {
          if (n.type === 'core' || n.type === 'channel') {
            ctx.save();
            ctx.font = n.type === 'core' ? 'bold 13px Inter, system-ui, sans-serif' : 'bold 12px Inter, system-ui, sans-serif';
            const title = `${n.label} (${n.count ?? 0})`;
            const tw = ctx.measureText(title).width + 14;
            const ly = n.y + n.r + 14;
            ctx.fillStyle = 'rgba(15, 23, 42, 0.88)';
            ctx.beginPath();
            ctx.roundRect(n.x - tw / 2, ly - 10, tw, 20, 6);
            ctx.fill();
            ctx.strokeStyle = `${n.color}99`;
            ctx.lineWidth = 1;
            ctx.stroke();
            ctx.fillStyle = '#f8fafc';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(title, n.x, ly);
            ctx.restore();
          } else if (n.type === 'topic' && cam.zoom >= 0.55) {
            ctx.save();
            ctx.font = '600 10.5px Inter, system-ui, sans-serif';
            ctx.fillStyle = '#cbd5e1';
            ctx.textAlign = 'center';
            ctx.fillText(n.label, n.x, n.y + n.r + 12);
            ctx.restore();
          } else if (
            n.type === 'entry' &&
            (cam.zoom >= 1.25 || isSelected || isRagHit || (topStarNodeIds.has(n.id) && cam.zoom >= 0.55 && !hasRag))
          ) {
            ctx.save();
            ctx.font = topStarNodeIds.has(n.id) ? '600 10px Inter, system-ui, sans-serif' : '500 10px Inter, system-ui, sans-serif';
            ctx.fillStyle = topStarNodeIds.has(n.id) ? '#f8fafc' : '#e2e8f0';
            ctx.textAlign = 'center';
            ctx.fillText(n.label.slice(0, 28), n.x, n.y + n.r + 12);
            ctx.restore();
          }
        }
      });

      ctx.restore();
      rafId = requestAnimationFrame(render);
    };

    rafId = requestAnimationFrame(render);
    return () => cancelAnimationFrame(rafId);
  }, [
    cameraRef,
    canvasSize,
    channelCenters,
    filterChannel,
    filterKind,
    graph,
    nodesRef,
    ragHighlightMap,
    ragResult,
    selectedNodeId,
    showBridges,
    showLabels,
    topStarNodeIds,
  ]);

  const screenToWorld = (clientX: number, clientY: number) => {
    const canvas = canvasRef.current;
    if (!canvas) return { wx: 0, wy: 0 };
    const rect = canvas.getBoundingClientRect();
    const sx = clientX - rect.left;
    const sy = clientY - rect.top;
    const cam = cameraRef.current;
    return {
      wx: (sx - canvasSize.width / 2) / cam.zoom - cam.x,
      wy: (sy - canvasSize.height / 2) / cam.zoom - cam.y,
    };
  };

  const findNodeAt = (wx: number, wy: number): PositionedNode | null => {
    const arr = nodesRef.current;
    for (let i = arr.length - 1; i >= 0; i--) {
      const n = arr[i];
      const dx = wx - n.x;
      const dy = wy - n.y;
      const hitR = n.r + 5;
      if (dx * dx + dy * dy <= hitR * hitR) return n;
    }
    return null;
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const { wx, wy } = screenToWorld(e.clientX, e.clientY);
    const hit = findNodeAt(wx, wy);
    dragStateRef.current = hit
      ? {
          mode: 'node',
          startX: e.clientX,
          startY: e.clientY,
          camStartX: cameraRef.current.x,
          camStartY: cameraRef.current.y,
          nodeId: hit.id,
          moved: false,
        }
      : {
          mode: 'pan',
          startX: e.clientX,
          startY: e.clientY,
          camStartX: cameraRef.current.x,
          camStartY: cameraRef.current.y,
          moved: false,
        };
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const drag = dragStateRef.current;
    if (drag.mode === 'pan') {
      const dx = (e.clientX - drag.startX) / cameraRef.current.zoom;
      const dy = (e.clientY - drag.startY) / cameraRef.current.zoom;
      if (Math.abs(e.clientX - drag.startX) > 3 || Math.abs(e.clientY - drag.startY) > 3) drag.moved = true;
      cameraRef.current.x = drag.camStartX + dx;
      cameraRef.current.y = drag.camStartY + dy;
      setHoveredNode(null);
      return;
    }
    if (drag.mode === 'node' && drag.nodeId) {
      if (Math.abs(e.clientX - drag.startX) > 3 || Math.abs(e.clientY - drag.startY) > 3) drag.moved = true;
      const { wx, wy } = screenToWorld(e.clientX, e.clientY);
      const target = nodesRef.current.find((n) => n.id === drag.nodeId);
      if (target) {
        target.x = wx;
        target.y = wy;
      }
      return;
    }
    const { wx, wy } = screenToWorld(e.clientX, e.clientY);
    const hit = findNodeAt(wx, wy);
    setHoveredNode(hit ? { node: hit, clientX: e.clientX, clientY: e.clientY } : null);
  };

  const handleMouseUp = () => {
    const drag = dragStateRef.current;
    if (drag.mode === 'node' && !drag.moved && drag.nodeId) setSelectedNodeId(drag.nodeId);
    else if (drag.mode === 'pan' && !drag.moved) setSelectedNodeId(null);
    dragStateRef.current.mode = 'none';
  };

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.12 : 0.89;
    cameraRef.current.zoom = Math.max(0.28, Math.min(2.6, cameraRef.current.zoom * factor));
  };

  return (
    <div ref={containerRef} style={{ flex: 1, position: 'relative', overflow: 'hidden' }}>
      <canvas
        ref={canvasRef}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={() => {
          dragStateRef.current.mode = 'none';
          setHoveredNode(null);
        }}
        onWheel={handleWheel}
        style={{
          width: canvasSize.width,
          height: canvasSize.height,
          display: 'block',
          cursor: hoveredNode ? 'pointer' : 'grab',
        }}
      />

      {hoveredNode && (
        <div
          style={{
            position: 'fixed',
            left: Math.min(window.innerWidth - 310, hoveredNode.clientX + 16),
            top: Math.min(window.innerHeight - 140, hoveredNode.clientY + 14),
            width: 290,
            pointerEvents: 'none',
            zIndex: 120,
            background: 'rgba(15, 23, 42, 0.96)',
            border: `1px solid ${hoveredNode.node.color}`,
            borderRadius: 10,
            padding: '9px 11px',
            color: '#f8fafc',
            boxShadow: '0 12px 30px rgba(0,0,0,0.45)',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, marginBottom: 4 }}>
            <span style={{ fontSize: 11, fontWeight: 700, color: hoveredNode.node.color }}>
              {hoveredNode.node.type === 'entry'
                ? KNOWLEDGE_KIND_LABELS[hoveredNode.node.kind || 'editorial_rule']
                : hoveredNode.node.type === 'channel'
                  ? 'CHÙM KÊNH'
                  : hoveredNode.node.type === 'topic'
                    ? 'CỤM CHỦ ĐỀ'
                    : 'LÕI TOÀN HỆ THỐNG'}
            </span>
            {hoveredNode.node.type === 'entry' && (
              <span
                style={{
                  fontSize: 10.5,
                  padding: '1px 6px',
                  borderRadius: 99,
                  background: (VERIFICATION_STAGE_STYLES[(hoveredNode.node.verification_stage || 'observation') as VerificationStage] || VERIFICATION_STAGE_STYLES.observation).bg,
                  color: (VERIFICATION_STAGE_STYLES[(hoveredNode.node.verification_stage || 'observation') as VerificationStage] || VERIFICATION_STAGE_STYLES.observation).fg,
                  fontWeight: 700,
                }}
              >
                {VERIFICATION_STAGE_LABELS[(hoveredNode.node.verification_stage || 'observation') as VerificationStage]}
              </span>
            )}
          </div>
          <div style={{ fontSize: 12.5, fontWeight: 700, lineHeight: 1.35, marginBottom: 3 }}>
            {hoveredNode.node.title || hoveredNode.node.label}
          </div>
          {hoveredNode.node.content && (
            <div style={{ fontSize: 11.5, color: '#cbd5e1', lineHeight: 1.4 }}>
              {hoveredNode.node.content.slice(0, 140)}
              {hoveredNode.node.content.length > 140 ? '…' : ''}
            </div>
          )}
        </div>
      )}

      <div
        style={{
          position: 'absolute',
          left: 12,
          bottom: 10,
          padding: '5px 10px',
          borderRadius: 8,
          background: 'rgba(15, 23, 42, 0.78)',
          color: '#94a3b8',
          fontSize: 11,
          pointerEvents: 'none',
        }}
      >
        Cuộn chuột để Zoom · Kéo nền để Di chuyển · Kéo từng Node · Bấm vào Node để xem chi tiết &amp; chấm 👍/👎
      </div>
    </div>
  );
}
