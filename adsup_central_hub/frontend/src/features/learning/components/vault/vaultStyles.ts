import type React from 'react';
import type { KnowledgeKind } from '../../types';

export const KIND_STYLES: Record<KnowledgeKind, { bg: string; fg: string; border: string }> = {
  hook_pattern: { bg: '#fef3c7', fg: '#92400e', border: '#fcd34d' },
  editorial_rule: { bg: '#ede9fe', fg: '#5b21b6', border: '#c4b5fd' },
  domain_knowledge: { bg: '#e0f2fe', fg: '#075985', border: '#7dd3fc' },
  competitor_insight: { bg: '#dcfce7', fg: '#166534', border: '#86efac' },
  anti_pattern: { bg: '#fee2e2', fg: '#991b1b', border: '#fca5a5' },
};

export const SCOPE_LABELS: Record<string, { text: string; bg: string; fg: string }> = {
  channel: { text: 'Riêng kênh', bg: '#ede9fe', fg: '#5b21b6' },
  global: { text: 'Toàn hệ thống', bg: '#e0f2fe', fg: '#0369a1' },
  cross_channel: { text: 'Liên kênh (Cold-Start)', bg: '#fef3c7', fg: '#92400e' },
};

export const cardStyle: React.CSSProperties = {
  background: '#fff',
  borderRadius: 12,
  border: '1px solid #e2e8f0',
  padding: 16,
};

export const inputStyle: React.CSSProperties = {
  width: '100%',
  boxSizing: 'border-box',
  padding: '8px 11px',
  borderRadius: 8,
  border: '1px solid #cbd5e1',
  fontSize: 13,
  color: '#0f172a',
  background: '#fff',
};
