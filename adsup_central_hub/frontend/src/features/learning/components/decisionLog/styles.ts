import type React from 'react';
import type { DecisionOutcomeStatus } from '../../types';

export const OUTCOME_META: Record<
  DecisionOutcomeStatus,
  { label: string; bg: string; fg: string; border: string }
> = {
  strong: { label: 'Hiệu suất tốt', bg: '#dcfce7', fg: '#166534', border: '#86efac' },
  average: { label: 'Trung bình', bg: '#e0f2fe', fg: '#075985', border: '#7dd3fc' },
  weak: { label: 'Hiệu suất thấp', bg: '#fee2e2', fg: '#991b1b', border: '#fca5a5' },
  published_tracking: { label: 'Đang theo dõi sau đăng', bg: '#fef3c7', fg: '#92400e', border: '#fcd34d' },
  pending_publish: { label: 'Chờ đăng / Chưa có số liệu', bg: '#f1f5f9', fg: '#475569', border: '#cbd5e1' },
};

export const cardStyle: React.CSSProperties = {
  background: '#fff',
  borderRadius: 12,
  border: '1px solid #e2e8f0',
  padding: 16,
};

export const inputStyle: React.CSSProperties = {
  padding: '8px 10px',
  borderRadius: 8,
  border: '1px solid #cbd5e1',
  fontSize: 13,
  color: '#0f172a',
  background: '#fff',
};

export const sectionBoxStyle: React.CSSProperties = {
  background: '#f8fafc',
  border: '1px solid #e2e8f0',
  borderRadius: 10,
  padding: 12,
  display: 'flex',
  flexDirection: 'column',
  gap: 6,
};
