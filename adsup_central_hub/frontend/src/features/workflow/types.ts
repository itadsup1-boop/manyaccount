import type { ElementType } from 'react';

export interface LiveStats {
  total_channels: number;
  analytics_videos: number;
  analytics_synced_at: string;
  active_playbooks: number;
  pending_playbooks: number;
  story_vectors: number;
  video_vectors: number;
  ledger_items: number;
  issues_3d: number;
  top_issue: string;
  hermes_installed: boolean;
}

export interface FlowNode {
  id: string;
  x: number;
  y: number;
  title: string;
  subtitle: string;
  category: 'trigger' | 'process' | 'ai' | 'qa' | 'output' | 'learning';
  icon: ElementType;
  badge?: (stats: LiveStats | null) => string;
  description: string;
  inputs: string[];
  outputs: string[];
  internals: string[];
  files: string[];
  route?: string;
  routeLabel?: string;
}

export interface FlowEdge {
  from: string;
  to: string;
  label?: string;
  isFeedback?: boolean;
  color?: string;
}

export interface WorkflowDef {
  id: string;
  label: string;
  summary: string;
  width: number;
  height: number;
  nodes: FlowNode[];
  edges: FlowEdge[];
}

export const NODE_W = 228;
export const NODE_H = 88;

export const CATEGORY_COLORS: Record<
  FlowNode['category'],
  { border: string; bg: string; iconBg: string; text: string }
> = {
  trigger: { border: '#3b82f6', bg: '#eff6ff', iconBg: '#2563eb', text: '#1d4ed8' },
  process: { border: '#0ea5e9', bg: '#f0f9ff', iconBg: '#0284c7', text: '#0369a1' },
  ai: { border: '#8b5cf6', bg: '#f5f3ff', iconBg: '#7c3aed', text: '#6d28d9' },
  qa: { border: '#f59e0b', bg: '#fffbeb', iconBg: '#d97706', text: '#b45309' },
  output: { border: '#10b981', bg: '#ecfdf5', iconBg: '#059669', text: '#047857' },
  learning: { border: '#ec4899', bg: '#fdf2f8', iconBg: '#db2777', text: '#be185d' },
};

export function computeEdgePath(
  src: FlowNode,
  dst: FlowNode,
  isFeedback?: boolean,
): { d: string; labelX: number; labelY: number } {
  if (isFeedback) {
    const sx = src.x + NODE_W / 2;
    const sy = src.y;
    const tx = dst.x + NODE_W / 2;
    const ty = dst.y + NODE_H;
    const midY = (sy + ty) / 2;
    const d = `M ${sx} ${sy} C ${sx} ${midY}, ${tx} ${midY}, ${tx} ${ty}`;
    return { d, labelX: (sx + tx) / 2, labelY: midY - 8 };
  }

  if (Math.abs(src.x - dst.x) < 40 && dst.y > src.y) {
    const sx = src.x + NODE_W / 2;
    const sy = src.y + NODE_H;
    const tx = dst.x + NODE_W / 2;
    const ty = dst.y;
    const midY = (sy + ty) / 2;
    return { d: `M ${sx} ${sy} C ${sx} ${midY}, ${tx} ${midY}, ${tx} ${ty}`, labelX: sx + 8, labelY: midY };
  }

  if (Math.abs(src.x - dst.x) < 40 && dst.y < src.y) {
    const sx = src.x + NODE_W / 2;
    const sy = src.y;
    const tx = dst.x + NODE_W / 2;
    const ty = dst.y + NODE_H;
    const midY = (sy + ty) / 2;
    return { d: `M ${sx} ${sy} C ${sx} ${midY}, ${tx} ${midY}, ${tx} ${ty}`, labelX: sx + 8, labelY: midY };
  }

  if (dst.x < src.x) {
    const sx = src.x;
    const sy = src.y + NODE_H / 2;
    const tx = dst.x + NODE_W;
    const ty = dst.y + NODE_H / 2;
    const dx = Math.max(60, Math.abs(sx - tx) * 0.45);
    return {
      d: `M ${sx} ${sy} C ${sx - dx} ${sy}, ${tx + dx} ${ty}, ${tx} ${ty}`,
      labelX: (sx + tx) / 2,
      labelY: (sy + ty) / 2 - 10,
    };
  }

  const sx = src.x + NODE_W;
  const sy = src.y + NODE_H / 2;
  const tx = dst.x;
  const ty = dst.y + NODE_H / 2;
  const dx = Math.max(55, Math.abs(tx - sx) * 0.48);
  return {
    d: `M ${sx} ${sy} C ${sx + dx} ${sy}, ${tx - dx} ${ty}, ${tx} ${ty}`,
    labelX: (sx + tx) / 2,
    labelY: (sy + ty) / 2 - 10,
  };
}
