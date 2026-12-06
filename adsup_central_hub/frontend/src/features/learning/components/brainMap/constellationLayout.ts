import type { KnowledgeGraphData, KnowledgeGraphNode, KnowledgeKind } from '../../types';

export interface PositionedNode extends KnowledgeGraphNode {
  x: number;
  y: number;
  r: number;
  color: string;
}

export interface ChannelCenterInfo {
  x: number;
  y: number;
  color: string;
  label: string;
}

export const KIND_ORDER: KnowledgeKind[] = [
  'hook_pattern',
  'editorial_rule',
  'domain_knowledge',
  'competitor_insight',
  'anti_pattern',
];

export const KIND_COLORS: Record<KnowledgeKind, string> = {
  hook_pattern: '#f59e0b',
  editorial_rule: '#a855f7',
  domain_knowledge: '#38bdf8',
  competitor_insight: '#22c55e',
  anti_pattern: '#ef4444',
};

export const CHANNEL_PALETTE = [
  '#818cf8',
  '#34d399',
  '#f472b6',
  '#fbbf24',
  '#60a5fa',
  '#fb923c',
  '#2dd4bf',
  '#c084fc',
];

export function computeConstellationLayout(data: KnowledgeGraphData): {
  nodes: PositionedNode[];
  channelCenters: Record<string, ChannelCenterInfo>;
} {
  const byId = new Map<string, PositionedNode>();
  const channelCenters: Record<string, ChannelCenterInfo> = {};

  const coreNode = data.nodes.find((n) => n.type === 'core');
  if (coreNode) {
    byId.set(coreNode.id, { ...coreNode, x: 0, y: 0, r: 28, color: '#38bdf8' });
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

  const parentOfEntry = new Map<string, string>();
  data.edges.forEach((e) => {
    if (e.kind === 'belongs_to') {
      parentOfEntry.set(e.target, e.source);
    }
  });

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

export function heatCellBg(kind: KnowledgeKind, count: number, maxInCol: number): { bg: string; fg: string } {
  if (count <= 0) return { bg: '#f8fafc', fg: '#94a3b8' };
  const ratio = Math.max(0.22, Math.min(1, count / Math.max(1, maxInCol)));
  const hex = KIND_COLORS[kind];
  const r = parseInt(hex.slice(1, 3), 16);
  const g = parseInt(hex.slice(3, 5), 16);
  const b = parseInt(hex.slice(5, 7), 16);
  const alpha = (0.14 + ratio * 0.34).toFixed(2);
  return { bg: `rgba(${r}, ${g}, ${b}, ${alpha})`, fg: '#0f172a' };
}
