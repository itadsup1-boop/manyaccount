import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Archive,
  Crosshair,
  Maximize2,
  Minimize2,
  Network,
  RefreshCw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { learningApi } from '../../../api/learningApi';
import {
  KNOWLEDGE_KIND_LABELS,
  type KnowledgeGraphData,
  type KnowledgeGraphNode,
  type KnowledgeKind,
  type KnowledgeRagResult,
} from '../types';

interface KnowledgeBrainMapPanelProps {
  defaultChannelId?: string;
}

interface PositionedNode extends KnowledgeGraphNode {
  x: number;
  y: number;
  r: number;
  color: string;
}

const KIND_ORDER: KnowledgeKind[] = [
  'hook_pattern',
  'editorial_rule',
  'domain_knowledge',
  'competitor_insight',
  'anti_pattern',
];

const KIND_COLORS: Record<KnowledgeKind, string> = {
  hook_pattern: '#f59e0b',
  editorial_rule: '#a855f7',
  domain_knowledge: '#38bdf8',
  competitor_insight: '#22c55e',
  anti_pattern: '#ef4444',
};

const CHANNEL_PALETTE = [
  '#818cf8',
  '#34d399',
  '#f472b6',
  '#fbbf24',
  '#60a5fa',
  '#fb923c',
  '#2dd4bf',
  '#c084fc',
];

function computeConstellationLayout(data: KnowledgeGraphData): {
  nodes: PositionedNode[];
  channelCenters: Record<string, { x: number; y: number; color: string; label: string }>;
} {
  const byId = new Map<string, PositionedNode>();
  const channelCenters: Record<string, { x: number; y: number; color: string; label: string }> = {};

  const coreNode = data.nodes.find((n) => n.type === 'core');
  if (coreNode) {
    byId.set(coreNode.id, {
      ...coreNode,
      x: 0,
      y: 0,
      r: 28,
      color: '#38bdf8',
    });
    channelCenters._global = { x: 0, y: 0, color: '#38bdf8', label: 'Toàn hệ thống' };
  }

  const channelNodes = data.nodes.filter((n) => n.type === 'channel');
  const chRadius = Math.max(310, channelNodes.length * 52);
  channelNodes.forEach((ch, idx) => {
    const angle = (idx / Math.max(1, channelNodes.length)) * Math.PI * 2 - Math.PI / 2;
    const cx = Math.cos(angle) * chRadius;
    const cy = Math.sin(angle) * chRadius;
    const color = CHANNEL_PALETTE[idx % CHANNEL_PALETTE.length];
    const r = Math.max(18, Math.min(26, 16 + Math.sqrt(ch.count || 0) * 1.1));
    byId.set(ch.id, { ...ch, x: cx, y: cy, r, color });
    channelCenters[ch.channel_id] = { x: cx, y: cy, color, label: ch.label };
  });

  // Position topic nodes around their channel hub
  const topicNodes = data.nodes.filter((n) => n.type === 'topic');
  const topicsByCh = new Map<string, KnowledgeGraphNode[]>();
  topicNodes.forEach((t) => {
    const list = topicsByCh.get(t.channel_id) || [];
    list.push(t);
    topicsByCh.set(t.channel_id, list);
  });

  topicsByCh.forEach((list, cid) => {
    const center = channelCenters[cid] || { x: 0, y: 0, color: '#94a3b8' };
    const baseAngle = Math.atan2(center.y, center.x);
    list.forEach((t, idx) => {
      const spread = Math.PI * 1.35;
      const a =
        list.length === 1
          ? baseAngle
          : baseAngle - spread / 2 + (idx / (list.length - 1)) * spread;
      const dist = 94;
      byId.set(t.id, {
        ...t,
        x: center.x + Math.cos(a) * dist,
        y: center.y + Math.sin(a) * dist,
        r: Math.max(10, Math.min(14, 8 + Math.sqrt(t.count || 1) * 1.5)),
        color: '#e2e8f0',
      });
    });
  });

  // Map entry -> parent node id from belongs_to edges
  const parentOfEntry = new Map<string, string>();
  data.edges.forEach((e) => {
    if (e.kind === 'belongs_to') {
      parentOfEntry.set(e.target, e.source);
    }
  });

  // Group entries by parent and arrange cleanly by kind sector
  const entriesByParent = new Map<string, KnowledgeGraphNode[]>();
  data.nodes
    .filter((n) => n.type === 'entry')
    .forEach((n) => {
      const pid = parentOfEntry.get(n.id) || (n.channel_id === '_global' ? 'hub:_global' : `ch:${n.channel_id}`);
      const list = entriesByParent.get(pid) || [];
      list.push(n);
      entriesByParent.set(pid, list);
    });

  entriesByParent.forEach((list, pid) => {
    const parent = byId.get(pid);
    const px = parent?.x ?? 0;
    const py = parent?.y ?? 0;
    const isTopic = parent?.type === 'topic';
    const outward = Math.atan2(py, px);

    // Sort by kind so colors form neat arcs
    const sorted = [...list].sort((a, b) => {
      const ka = KIND_ORDER.indexOf(a.kind || 'editorial_rule');
      const kb = KIND_ORDER.indexOf(b.kind || 'editorial_rule');
      if (ka !== kb) return ka - kb;
      return (b.confidence || 0) - (a.confidence || 0);
    });

    sorted.forEach((entry, idx) => {
      const ringCap = isTopic ? 8 : 16;
      const ring = Math.floor(idx / ringCap);
      const posInRing = idx % ringCap;
      const countInRing = Math.min(ringCap, sorted.length - ring * ringCap);
      const a = isTopic
        ? outward - Math.PI * 0.75 + ((posInRing + 0.5) / Math.max(1, countInRing)) * Math.PI * 1.5
        : outward + (posInRing / Math.max(1, countInRing)) * Math.PI * 2;
      const dist = isTopic ? 44 + ring * 24 : 74 + ring * 28;
      const conf = entry.confidence ?? 0.65;
      const usageBoost = Math.min(3.5, Math.sqrt(entry.usage_count || 0) * 0.8);
      const r = Math.max(4.5, Math.min(11.5, 4.2 + conf * 4.2 + usageBoost));
      byId.set(entry.id, {
        ...entry,
        x: px + Math.cos(a) * dist,
        y: py + Math.sin(a) * dist,
        r,
        color: KIND_COLORS[entry.kind || 'editorial_rule'] || '#a855f7',
      });
    });
  });

  // Soft collision relaxation on entry & topic nodes so nothing overlaps
  const allNodes = Array.from(byId.values());
  const movable = allNodes.filter((n) => n.type === 'entry' || n.type === 'topic');
  for (let iter = 0; iter < 32; iter++) {
    for (let i = 0; i < movable.length; i++) {
      const a = movable[i];
      for (let j = i + 1; j < allNodes.length; j++) {
        const b = allNodes[j];
        if (a.id === b.id) continue;
        const dx = a.x - b.x;
        const dy = a.y - b.y;
        const distSq = dx * dx + dy * dy;
        const minDist = a.r + b.r + (a.type === 'topic' || b.type === 'topic' ? 10 : 5.5);
        if (distSq < minDist * minDist && distSq > 0.001) {
          const dist = Math.sqrt(distSq);
          const push = (minDist - dist) * 0.42;
          const nx = dx / dist;
          const ny = dy / dist;
          a.x += nx * push;
          a.y += ny * push;
          if (b.type === 'entry' || b.type === 'topic') {
            b.x -= nx * push * 0.5;
            b.y -= ny * push * 0.5;
          }
        }
      }
    }
  }

  return { nodes: allNodes, channelCenters };
}

function heatCellBg(kind: KnowledgeKind, count: number, maxInCol: number): { bg: string; fg: string } {
  if (count <= 0) {
    return { bg: '#f8fafc', fg: '#94a3b8' };
  }
  const ratio = Math.max(0.22, Math.min(1, count / Math.max(1, maxInCol)));
  const hex = KIND_COLORS[kind];
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  const alpha = (0.14 + ratio * 0.34).toFixed(2);
  return {
    bg: `rgba(${r}, ${g}, ${b}, ${alpha})`,
    fg: '#0f172a',
  };
}

export function KnowledgeBrainMapPanel({ defaultChannelId = 'Adsupnews' }: KnowledgeBrainMapPanelProps) {
  const [graph, setGraph] = useState<KnowledgeGraphData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busyAction, setBusyAction] = useState('');

  // Interactive Filters
  const [filterChannel, setFilterChannel] = useState<string>('');
  const [filterKind, setFilterKind] = useState<KnowledgeKind | ''>('');
  const [showBridges, setShowBridges] = useState<boolean>(true);
  const [showLabels, setShowLabels] = useState<boolean>(true);
  const [fullscreen, setFullscreen] = useState<boolean>(false);

  // Selected & Hovered node
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [hoveredNode, setHoveredNode] = useState<{
    node: PositionedNode;
    clientX: number;
    clientY: number;
  } | null>(null);

  // RAG Laser Simulation
  const [ragChannel, setRagChannel] = useState<string>(defaultChannelId);
  const [ragQuery, setRagQuery] = useState<string>('');
  const [ragResult, setRagResult] = useState<KnowledgeRagResult | null>(null);

  // Canvas & Camera refs
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [canvasSize, setCanvasSize] = useState({ width: 920, height: 600 });
  const cameraRef = useRef({ x: 0, y: 0, zoom: 0.72 });
  const dragStateRef = useRef<{
    mode: 'none' | 'pan' | 'node';
    startX: number;
    startY: number;
    camStartX: number;
    camStartY: number;
    nodeId?: string;
    moved: boolean;
  }>({ mode: 'none', startX: 0, startY: 0, camStartX: 0, camStartY: 0, moved: false });

  useEffect(() => {
    if (defaultChannelId) {
      setRagChannel(defaultChannelId);
    }
  }, [defaultChannelId]);

  const loadGraph = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await learningApi.getKnowledgeGraph<KnowledgeGraphData>(false);
      setGraph(data);
    } catch (err) {
      setError(`Không tải được Bản Đồ Não AI: ${err}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadGraph();
  }, [loadGraph]);

  const layout = useMemo(() => {
    if (!graph) return { nodes: [] as PositionedNode[], channelCenters: {} as Record<string, { x: number; y: number; color: string; label: string }> };
    return computeConstellationLayout(graph);
  }, [graph]);

  const nodesRef = useRef<PositionedNode[]>([]);
  useEffect(() => {
    nodesRef.current = layout.nodes;
  }, [layout.nodes]);

  const nodeMap = useMemo(() => {
    const m = new Map<string, PositionedNode>();
    layout.nodes.forEach((n) => m.set(n.id, n));
    return m;
  }, [layout.nodes]);

  const selectedNode = selectedNodeId ? nodeMap.get(selectedNodeId) || null : null;

  // Brightest top 2 entry nodes per channel -> show short readable labels even at overview zoom
  const topStarNodeIds = useMemo(() => {
    const ids = new Set<string>();
    const byCh = new Map<string, PositionedNode[]>();
    layout.nodes.forEach((n) => {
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
  }, [layout.nodes]);

  // Human-readable 3-column digest of what AI has learned (updates dynamically with filterChannel)
  const digestSummary = useMemo(() => {
    const pool = layout.nodes.filter((n) => {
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
  }, [filterChannel, layout.nodes]);

  // RAG highlighted entry map: entryNodeId -> relevance score
  const ragHighlightMap = useMemo(() => {
    const m = new Map<string, { relevance: number; scope: string }>();
    if (!ragResult) return m;
    ragResult.items.forEach((item) => {
      m.set(`entry:${item.id}`, {
        relevance: item.relevance_score ?? 0,
        scope: item.scope || 'channel',
      });
    });
    return m;
  }, [ragResult]);

  // Fit view helper
  const fitView = useCallback(
    (targetChannelId?: string) => {
      const targetNodes = targetChannelId
        ? nodesRef.current.filter((n) => n.channel_id === targetChannelId)
        : nodesRef.current;
      if (targetNodes.length === 0) {
        cameraRef.current = { x: 0, y: 0, zoom: 0.72 };
        return;
      }
      let minX = Infinity;
      let maxX = -Infinity;
      let minY = Infinity;
      let maxY = -Infinity;
      targetNodes.forEach((n) => {
        minX = Math.min(minX, n.x - n.r - 30);
        maxX = Math.max(maxX, n.x + n.r + 30);
        minY = Math.min(minY, n.y - n.r - 30);
        maxY = Math.max(maxY, n.y + n.r + 30);
      });
      const bw = Math.max(200, maxX - minX);
      const bh = Math.max(200, maxY - minY);
      const z = Math.max(0.32, Math.min(1.6, Math.min((canvasSize.width - 40) / bw, (canvasSize.height - 40) / bh)));
      cameraRef.current = {
        x: -(minX + maxX) / 2,
        y: -(minY + maxY) / 2,
        zoom: z,
      };
    },
    [canvasSize.height, canvasSize.width],
  );

  useEffect(() => {
    if (layout.nodes.length > 0) {
      fitView(filterChannel || undefined);
    }
  }, [layout.nodes.length, filterChannel, fitView]);

  // ResizeObserver for crisp HiDPI Canvas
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
  }, [fullscreen]);

  // Main Canvas Animation & Render Loop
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

      // Deep Obsidian neural canvas backdrop
      const grad = ctx.createRadialGradient(width / 2, height / 2, 40, width / 2, height / 2, Math.max(width, height) * 0.72);
      grad.addColorStop(0, '#0f172a');
      grad.addColorStop(1, '#070b14');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, height);

      const cam = cameraRef.current;

      // Subtle background constellation grid
      ctx.strokeStyle = 'rgba(148, 163, 184, 0.05)';
      ctx.lineWidth = 1;
      const gridStep = 70 * cam.zoom;
      if (gridStep >= 18) {
        const ox = ((width / 2 + cam.x * cam.zoom) % gridStep + gridStep) % gridStep;
        const oy = ((height / 2 + cam.y * cam.zoom) % gridStep + gridStep) % gridStep;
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
        if (filterChannel && n.channel_id !== filterChannel && n.type !== 'core') {
          return false;
        }
        if (filterKind && n.type === 'entry' && n.kind !== filterKind) {
          return false;
        }
        return true;
      };

      // Draw soft galaxy territory halos around each channel hub
      Object.entries(layout.channelCenters).forEach(([cid, info]) => {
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

      // Draw Edges
      graph.edges.forEach((edge) => {
        if (edge.kind === 'cross_bridge' && !showBridges) return;
        const src = nodesById.get(edge.source);
        const dst = nodesById.get(edge.target);
        if (!src || !dst) return;

        const focused = isNodeFocused(src) && isNodeFocused(dst);
        ctx.save();
        ctx.beginPath();
        if (edge.kind === 'cross_bridge') {
          const midX = (src.x + dst.x) / 2 * 0.86;
          const midY = (src.y + dst.y) / 2 * 0.86;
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

      // Draw Animated RAG Laser Beams from active Channel Hub -> Retrieved Entry Nodes!
      if (hasRag && ragResult) {
        const originNode =
          nodesById.get(`ch:${ragResult.channel_id}`) || nodesById.get('hub:_global');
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

            // Travelling light photon along the laser beam
            const lx = originNode.x + (target.x - originNode.x) * pulsePhase;
            const ly = originNode.y + (target.y - originNode.y) * pulsePhase;
            ctx.beginPath();
            ctx.arc(lx, ly, 4.2, 0, Math.PI * 2);
            ctx.fillStyle = '#fef08a';
            ctx.fill();
            ctx.restore();

            // Floating % relevance badge near matched node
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

      // Draw Nodes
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

        // Labels for Core, Channels, Topics (and zoomed-in or RAG-hit entries)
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
    canvasSize,
    filterChannel,
    filterKind,
    graph,
    layout.channelCenters,
    ragHighlightMap,
    ragResult,
    selectedNodeId,
    showBridges,
    showLabels,
    topStarNodeIds,
  ]);

  // Coordinate conversions & hit testing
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
      if (dx * dx + dy * dy <= hitR * hitR) {
        return n;
      }
    }
    return null;
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const { wx, wy } = screenToWorld(e.clientX, e.clientY);
    const hit = findNodeAt(wx, wy);
    if (hit) {
      dragStateRef.current = {
        mode: 'node',
        startX: e.clientX,
        startY: e.clientY,
        camStartX: cameraRef.current.x,
        camStartY: cameraRef.current.y,
        nodeId: hit.id,
        moved: false,
      };
    } else {
      dragStateRef.current = {
        mode: 'pan',
        startX: e.clientX,
        startY: e.clientY,
        camStartX: cameraRef.current.x,
        camStartY: cameraRef.current.y,
        moved: false,
      };
    }
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const drag = dragStateRef.current;
    if (drag.mode === 'pan') {
      const dx = (e.clientX - drag.startX) / cameraRef.current.zoom;
      const dy = (e.clientY - drag.startY) / cameraRef.current.zoom;
      if (Math.abs(e.clientX - drag.startX) > 3 || Math.abs(e.clientY - drag.startY) > 3) {
        drag.moved = true;
      }
      cameraRef.current.x = drag.camStartX + dx;
      cameraRef.current.y = drag.camStartY + dy;
      setHoveredNode(null);
      return;
    }
    if (drag.mode === 'node' && drag.nodeId) {
      if (Math.abs(e.clientX - drag.startX) > 3 || Math.abs(e.clientY - drag.startY) > 3) {
        drag.moved = true;
      }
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
    if (hit) {
      setHoveredNode({ node: hit, clientX: e.clientX, clientY: e.clientY });
    } else {
      setHoveredNode(null);
    }
  };

  const handleMouseUp = () => {
    const drag = dragStateRef.current;
    if (drag.mode === 'node' && !drag.moved && drag.nodeId) {
      setSelectedNodeId(drag.nodeId);
    } else if (drag.mode === 'pan' && !drag.moved) {
      setSelectedNodeId(null);
    }
    dragStateRef.current.mode = 'none';
  };

  const handleWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.12 : 0.89;
    cameraRef.current.zoom = Math.max(0.28, Math.min(2.6, cameraRef.current.zoom * factor));
  };

  const handleRunRagLaser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ragQuery.trim()) return;
    setBusyAction('rag');
    try {
      const res = await learningApi.searchKnowledgeRag<KnowledgeRagResult>({
        channel_id: ragChannel,
        query_text: ragQuery.trim(),
        top_k: 6,
      });
      setRagResult(res);
      setFilterChannel('');
      setFilterKind('');
      fitView(res.channel_id);
    } catch (err) {
      setError(`Lỗi mô phỏng tia RAG: ${err}`);
    } finally {
      setBusyAction('');
    }
  };

  const handleSeedGlobalCraft = async () => {
    setBusyAction('seed-craft');
    setError('');
    try {
      await learningApi.seedGlobalCraft();
      await loadGraph();
    } catch (err) {
      setError(`Lỗi nạp bộ kỹ thuật kể chuyện: ${err}`);
    } finally {
      setBusyAction('');
    }
  };

  const handleNodeFeedback = async (
    entryId: number,
    action: 'upvote' | 'downvote' | 'archive',
  ) => {
    setBusyAction(`fb-${entryId}`);
    try {
      await learningApi.feedbackKnowledge(entryId, action);
      await loadGraph();
      if (action === 'archive') {
        setSelectedNodeId(null);
      }
    } catch (err) {
      setError(String(err));
    } finally {
      setBusyAction('');
    }
  };

  // Max per kind column for heatmap scaling
  const maxByKind = useMemo(() => {
    const res: Record<KnowledgeKind, number> = {
      hook_pattern: 1,
      editorial_rule: 1,
      domain_knowledge: 1,
      competitor_insight: 1,
      anti_pattern: 1,
    };
    (graph?.heatmap || []).forEach((row) => {
      KIND_ORDER.forEach((k) => {
        res[k] = Math.max(res[k], row.counts[k] || 0);
      });
    });
    return res;
  }, [graph]);

  // Connected entries list when inspecting a channel or topic node
  const connectedEntries = useMemo(() => {
    if (!selectedNode || selectedNode.type === 'entry') return [];
    if (selectedNode.type === 'core') {
      return layout.nodes.filter((n) => n.type === 'entry' && n.channel_id === '_global').slice(0, 15);
    }
    if (selectedNode.type === 'channel') {
      return layout.nodes
        .filter((n) => n.type === 'entry' && n.channel_id === selectedNode.channel_id)
        .slice(0, 18);
    }
    // Topic node
    const tag = selectedNode.tag || '';
    return layout.nodes
      .filter(
        (n) =>
          n.type === 'entry' &&
          n.channel_id === selectedNode.channel_id &&
          (n.tags || []).some((t) => t.toLowerCase() === tag.toLowerCase()),
      )
      .slice(0, 15);
  }, [layout.nodes, selectedNode]);

  if (loading && !graph) {
    return (
      <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>
        Đang dựng Bản Đồ Não AI (Brain Map)...
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {error && (
        <div
          style={{
            padding: '10px 14px',
            borderRadius: 8,
            background: '#fef2f2',
            border: '1px solid #fca5a5',
            color: '#991b1b',
            fontSize: 13,
          }}
        >
          {error}
        </div>
      )}

      {/* 1. Coverage Heatmap Matrix */}
      {graph && (
        <div
          style={{
            background: '#fff',
            borderRadius: 12,
            border: '1px solid #e2e8f0',
            padding: 16,
          }}
        >
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 10,
              marginBottom: 12,
            }}
          >
            <div>
              <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
                <Network size={17} color="#7c3aed" />
                Ma Trận Phủ Tri Thức Toàn Hệ Thống (Heatmap — Nhìn Phát Thấy Mạnh / Thiếu)
              </h3>
              <p style={{ margin: '3px 0 0', fontSize: 12, color: '#64748b' }}>
                Tổng <strong>{graph.summary.total_entries}</strong> thẻ tri thức ·{' '}
                <strong>{graph.summary.total_nodes}</strong> node ·{' '}
                <strong>{graph.summary.cross_bridges}</strong> cầu nối liên kênh · Độ tin cậy TB{' '}
                <strong>{Math.round(graph.summary.avg_confidence * 100)}%</strong>. Bấm vào bất kỳ hàng kênh hoặc ô nào để phóng to đúng chùm node bên dưới.
              </p>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                disabled={busyAction === 'seed-craft'}
                onClick={handleSeedGlobalCraft}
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
                onClick={loadGraph}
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
                  <th style={{ padding: '8px 10px', textAlign: 'left', borderBottom: '1px solid #e2e8f0' }}>
                    Kênh / Phạm vi
                  </th>
                  {KIND_ORDER.map((k) => (
                    <th
                      key={k}
                      style={{
                        padding: '8px 8px',
                        textAlign: 'center',
                        borderBottom: '1px solid #e2e8f0',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      <span
                        style={{
                          display: 'inline-block',
                          width: 8,
                          height: 8,
                          borderRadius: '50%',
                          background: KIND_COLORS[k],
                          marginRight: 5,
                        }}
                      />
                      {KNOWLEDGE_KIND_LABELS[k]}
                    </th>
                  ))}
                  <th style={{ padding: '8px 8px', textAlign: 'center', borderBottom: '1px solid #e2e8f0' }}>
                    Tổng
                  </th>
                  <th style={{ padding: '8px 8px', textAlign: 'center', borderBottom: '1px solid #e2e8f0' }}>
                    Tin cậy TB
                  </th>
                  <th style={{ padding: '8px 8px', textAlign: 'center', borderBottom: '1px solid #e2e8f0' }}>
                    Nguồn RSS
                  </th>
                </tr>
              </thead>
              <tbody>
                {graph.heatmap.map((row) => {
                  const isRowSelected = filterChannel === row.channel_id;
                  return (
                    <tr
                      key={row.channel_id}
                      style={{
                        borderBottom: '1px solid #f1f5f9',
                        background: isRowSelected ? '#eff6ff' : 'transparent',
                      }}
                    >
                      <td style={{ padding: '7px 10px' }}>
                        <button
                          type="button"
                          onClick={() => {
                            const next = filterChannel === row.channel_id ? '' : row.channel_id;
                            setFilterChannel(next);
                            setFilterKind('');
                            setRagResult(null);
                          }}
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
                          {row.total === 0 && (
                            <span style={{ marginLeft: 6, fontSize: 10, color: '#d97706', fontWeight: 700 }}>
                              (Chưa nạp)
                            </span>
                          )}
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
                              onClick={() => {
                                if (activeCell) {
                                  setFilterChannel('');
                                  setFilterKind('');
                                } else {
                                  setFilterChannel(row.channel_id);
                                  setFilterKind(k);
                                  setRagResult(null);
                                }
                              }}
                              style={{
                                width: '100%',
                                minWidth: 54,
                                padding: '6px 8px',
                                borderRadius: 7,
                                border: activeCell
                                  ? '2px solid #0f172a'
                                  : cnt === 0
                                    ? '1px dashed #cbd5e1'
                                    : '1px solid transparent',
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
                      <td style={{ padding: '7px 8px', textAlign: 'center', fontWeight: 800, color: '#0f172a' }}>
                        {row.total}
                      </td>
                      <td style={{ padding: '7px 8px', textAlign: 'center', fontWeight: 700, color: '#059669' }}>
                        {row.total > 0 ? `${Math.round(row.avg_confidence * 100)}%` : '—'}
                      </td>
                      <td style={{ padding: '7px 8px', textAlign: 'center', color: '#475569' }}>
                        {row.sources_count}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 1.5 Readable 3-Column Digest — What AI Actually Learned */}
      {graph && digestSummary.total > 0 && (
        <div
          style={{
            background: '#fff',
            borderRadius: 12,
            border: '1px solid #e2e8f0',
            padding: 16,
          }}
        >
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

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
              gap: 12,
            }}
          >
            {/* Column 1: Hooks & Viral Patterns */}
            <div style={{ background: '#fffbeb', border: '1px solid #fde68a', borderRadius: 10, padding: 12 }}>
              <div style={{ fontSize: 12, fontWeight: 800, color: '#92400e', marginBottom: 8 }}>
                HOOK & MỞ BÀI THU HÚT NGƯỜI NGHE ({digestSummary.hooks.length})
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {digestSummary.hooks.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedNodeId(item.id)}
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
                      <span style={{ color: '#059669', fontSize: 11 }}>
                        ({Math.round((item.confidence || 0) * 100)}%)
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

            {/* Column 2: Storytelling Craft & Editorial Rules */}
            <div style={{ background: '#f5f3ff', border: '1px solid #ddd6fe', borderRadius: 10, padding: 12 }}>
              <div style={{ fontSize: 12, fontWeight: 800, color: '#5b21b6', marginBottom: 8 }}>
                KỸ THUẬT KỂ CHUYỆN, GIỮ CHÂN & TÂM LÝ KHÁN GIẢ ({digestSummary.craft.length})
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {digestSummary.craft.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedNodeId(item.id)}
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

            {/* Column 3: Anti-Patterns / Drop-off Errors */}
            <div style={{ background: '#fef2f2', border: '1px solid #fecaca', borderRadius: 10, padding: 12 }}>
              <div style={{ fontSize: 12, fontWeight: 800, color: '#991b1b', marginBottom: 8 }}>
                LỖI GÂY CHÁN / FLOP CẤM LẶP LẠI ({digestSummary.antis.length})
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {digestSummary.antis.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedNodeId(item.id)}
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
                      <span style={{ color: '#dc2626', fontSize: 11 }}>
                        ({Math.round((item.confidence || 0) * 100)}%)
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
      )}

      {/* 2. Interactive Obsidian-Style Brain Map Constellation */}
      <div
        style={{
          ...(fullscreen
            ? {
                position: 'fixed',
                inset: 14,
                zIndex: 90,
                boxShadow: '0 24px 64px rgba(0,0,0,0.45)',
              }
            : {}),
          background: '#0b1120',
          borderRadius: 14,
          border: '1px solid #1e293b',
          overflow: 'hidden',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {/* Top Interactive Control & RAG Laser Bar */}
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
          {/* RAG Laser Simulator */}
          <form onSubmit={handleRunRagLaser} style={{ display: 'flex', flexWrap: 'wrap', gap: 8, flex: 1, minWidth: 320 }}>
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
                onClick={() => setRagResult(null)}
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

          {/* Zoom & View Tools */}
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
              onClick={() => {
                cameraRef.current.zoom = Math.min(2.6, cameraRef.current.zoom * 1.25);
              }}
              style={{ padding: 6, borderRadius: 7, border: '1px solid #334155', background: '#1e293b', color: '#f8fafc', cursor: 'pointer' }}
            >
              <ZoomIn size={14} />
            </button>
            <button
              type="button"
              title="Thu nhỏ"
              onClick={() => {
                cameraRef.current.zoom = Math.max(0.28, cameraRef.current.zoom * 0.8);
              }}
              style={{ padding: 6, borderRadius: 7, border: '1px solid #334155', background: '#1e293b', color: '#f8fafc', cursor: 'pointer' }}
            >
              <ZoomOut size={14} />
            </button>
            <button
              type="button"
              title="Căn vừa khung"
              onClick={() => {
                setFilterChannel('');
                setFilterKind('');
                setRagResult(null);
                fitView();
              }}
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

        {/* Legend & Active Filter Pills */}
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
              onClick={() => {
                setFilterChannel('');
                setFilterKind('');
              }}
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

        {/* Canvas + Right Inspector Split */}
        <div style={{ display: 'flex', flex: 1, position: 'relative', minHeight: 590 }}>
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

            {/* Floating Hover Tooltip */}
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
                    <span style={{ fontSize: 11, color: '#34d399', fontWeight: 700 }}>
                      Tin cậy {Math.round((hoveredNode.node.confidence ?? 0) * 100)}%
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

            {/* Bottom Help Hint */}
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
              Cuộn chuột để Zoom · Kéo nền để Di chuyển · Kéo từng Node · Bấm vào Node để xem chi tiết & chấm 👍/👎
            </div>
          </div>

          {/* Right Node Inspector Drawer */}
          {selectedNode && (
            <div
              style={{
                width: 340,
                background: '#0f172a',
                borderLeft: '1px solid #1e293b',
                padding: 14,
                color: '#f1f5f9',
                overflowY: 'auto',
                maxHeight: canvasSize.height,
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
                  onClick={() => setSelectedNodeId(null)}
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
                  <div style={{ fontSize: 13, color: '#cbd5e1', lineHeight: 1.55 }}>
                    {selectedNode.content}
                  </div>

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
                      <div style={{ color: '#94a3b8', fontSize: 10.5 }}>ĐỘ TIN CẬY</div>
                      <div style={{ fontSize: 16, fontWeight: 800, color: '#34d399' }}>
                        {Math.round((selectedNode.confidence ?? 0) * 100)}%
                      </div>
                    </div>
                    <div style={{ background: '#1e293b', padding: 8, borderRadius: 8 }}>
                      <div style={{ color: '#94a3b8', fontSize: 10.5 }}>LƯỢT RAG DÙNG</div>
                      <div style={{ fontSize: 16, fontWeight: 800, color: '#38bdf8' }}>
                        {selectedNode.usage_count ?? 0}x
                      </div>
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
                        <span
                          key={t}
                          style={{
                            fontSize: 10.5,
                            padding: '2px 7px',
                            borderRadius: 99,
                            background: '#1e293b',
                            color: '#cbd5e1',
                          }}
                        >
                          #{t}
                        </span>
                      ))}
                    </div>
                  )}

                  <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                    <button
                      type="button"
                      disabled={!!busyAction}
                      onClick={() => handleNodeFeedback(selectedNode.entry_id!, 'upvote')}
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
                      onClick={() => handleNodeFeedback(selectedNode.entry_id!, 'downvote')}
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
                      onClick={() => handleNodeFeedback(selectedNode.entry_id!, 'archive')}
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
                      onClick={() => setFilterChannel(selectedNode.channel_id)}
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
                      Phóng to & lọc riêng kênh này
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
                        onClick={() => setSelectedNodeId(ce.id)}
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
                          <span style={{ color: '#34d399', fontSize: 10.5, fontWeight: 700 }}>
                            {Math.round((ce.confidence ?? 0) * 100)}%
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
          )}
        </div>
      </div>
    </div>
  );
}
