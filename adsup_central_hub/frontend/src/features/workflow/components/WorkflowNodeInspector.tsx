import { ArrowRight, CheckCircle2, ExternalLink } from 'lucide-react';
import { CATEGORY_COLORS, type FlowNode, type LiveStats } from '../types';

interface WorkflowNodeInspectorProps {
  selectedNode: FlowNode;
  stats: LiveStats | null;
  onNavigate: (route: string) => void;
}

export function WorkflowNodeInspector({
  selectedNode,
  stats,
  onNavigate,
}: WorkflowNodeInspectorProps) {
  const Icon = selectedNode.icon;
  const palette = CATEGORY_COLORS[selectedNode.category];

  return (
    <div
      style={{
        background: '#fff',
        borderRadius: 12,
        border: '1px solid #e2e8f0',
        padding: 16,
        overflowY: 'auto',
        display: 'flex',
        flexDirection: 'column',
        gap: 14,
      }}
    >
      <div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <div
            style={{
              width: 32,
              height: 32,
              borderRadius: 8,
              background: palette.iconBg,
              color: '#fff',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Icon size={16} />
          </div>
          <div>
            <h2 style={{ margin: 0, fontSize: 16, color: '#0f172a' }}>{selectedNode.title}</h2>
            <div style={{ fontSize: 12, color: '#64748b' }}>{selectedNode.subtitle}</div>
          </div>
        </div>
        <p style={{ margin: '10px 0 0', fontSize: 13, color: '#334155', lineHeight: 1.5 }}>
          {selectedNode.description}
        </p>
      </div>

      {selectedNode.badge && stats && (
        <div
          style={{
            padding: '8px 12px',
            borderRadius: 8,
            background: palette.bg,
            color: palette.text,
            fontSize: 13,
            fontWeight: 700,
          }}
        >
          Trạng thái Live: {selectedNode.badge(stats)}
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 8 }}>
        <div style={{ padding: 10, borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#64748b', textTransform: 'uppercase' }}>
            Đầu vào (Input)
          </div>
          {selectedNode.inputs.map((item, i) => (
            <div key={i} style={{ fontSize: 13, color: '#0f172a', marginTop: 4, display: 'flex', gap: 6, alignItems: 'flex-start' }}>
              <ArrowRight size={14} style={{ marginTop: 3, flexShrink: 0, color: '#3b82f6' }} />
              <span>{item}</span>
            </div>
          ))}
        </div>
        <div style={{ padding: 10, borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#64748b', textTransform: 'uppercase' }}>
            Đầu ra (Output)
          </div>
          {selectedNode.outputs.map((item, i) => (
            <div key={i} style={{ fontSize: 13, color: '#0f172a', marginTop: 4, display: 'flex', gap: 6, alignItems: 'flex-start' }}>
              <CheckCircle2 size={14} style={{ marginTop: 3, flexShrink: 0, color: '#10b981' }} />
              <span>{item}</span>
            </div>
          ))}
        </div>
      </div>

      <div>
        <div style={{ fontSize: 12, fontWeight: 700, color: '#0f172a', marginBottom: 6 }}>
          Bên trong bước này chạy những gì?
        </div>
        <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: '#334155', lineHeight: 1.55 }}>
          {selectedNode.internals.map((step, i) => (
            <li key={i} style={{ marginBottom: 4 }}>{step}</li>
          ))}
        </ul>
      </div>

      <div>
        <div style={{ fontSize: 12, fontWeight: 700, color: '#0f172a', marginBottom: 6 }}>
          File thực tế đang chạy
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          {selectedNode.files.map((file, i) => (
            <code
              key={i}
              style={{
                fontSize: 11,
                background: '#f1f5f9',
                color: '#334155',
                padding: '4px 8px',
                borderRadius: 6,
                wordBreak: 'break-all',
              }}
            >
              {file}
            </code>
          ))}
        </div>
      </div>

      {selectedNode.route && (
        <button
          type="button"
          onClick={() => onNavigate(selectedNode.route!)}
          style={{
            marginTop: 'auto',
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 6,
            padding: '9px 14px',
            borderRadius: 8,
            border: 'none',
            background: '#4f46e5',
            color: '#fff',
            fontWeight: 600,
            fontSize: 13,
            cursor: 'pointer',
          }}
        >
          <ExternalLink size={15} />
          {selectedNode.routeLabel || 'Mở trang cấu hình'}
        </button>
      )}
    </div>
  );
}
