import { useEffect, useRef, useState } from 'react';
import type { MouseEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { RefreshCw, Workflow } from 'lucide-react';
import { dashboardApi } from '../api/dashboardApi';
import { WorkflowCanvas } from '../features/workflow/components/WorkflowCanvas';
import { WorkflowNodeInspector } from '../features/workflow/components/WorkflowNodeInspector';
import type { LiveStats } from '../features/workflow/types';
import { WORKFLOWS } from '../features/workflow/workflowsData';

export default function ToolWorkflowMap() {
  const navigate = useNavigate();
  const [activeWorkflowId, setActiveWorkflowId] = useState<string>('master');
  const [selectedNodeId, setSelectedNodeId] = useState<string>('ai_brain');
  const [stats, setStats] = useState<LiveStats | null>(null);
  const [loadingStats, setLoadingStats] = useState<boolean>(false);
  const [zoom, setZoom] = useState<number>(0.88);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 16, y: 16 });
  const dragRef = useRef({ dragging: false, startX: 0, startY: 0, origX: 0, origY: 0 });

  const workflow = WORKFLOWS.find((w) => w.id === activeWorkflowId) || WORKFLOWS[0];
  const selectedNode = workflow.nodes.find((n) => n.id === selectedNodeId) || workflow.nodes[0];

  const fetchStats = async () => {
    setLoadingStats(true);
    try {
      setStats(await dashboardApi.getWorkflowLiveStats<LiveStats>());
    } catch {
      // ignore
    } finally {
      setLoadingStats(false);
    }
  };

  useEffect(() => {
    fetchStats();
  }, []);

  const switchWorkflow = (wfId: string) => {
    setActiveWorkflowId(wfId);
    const next = WORKFLOWS.find((w) => w.id === wfId) || WORKFLOWS[0];
    setSelectedNodeId(next.nodes[0]?.id || '');
    setPan({ x: 16, y: 16 });
    setZoom(wfId === 'master' ? 0.85 : 0.92);
  };

  const handleMouseDown = (e: MouseEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('[data-flow-node="true"]')) return;
    dragRef.current = { dragging: true, startX: e.clientX, startY: e.clientY, origX: pan.x, origY: pan.y };
  };

  const handleMouseMove = (e: MouseEvent<HTMLDivElement>) => {
    if (!dragRef.current.dragging) return;
    setPan({
      x: dragRef.current.origX + (e.clientX - dragRef.current.startX),
      y: dragRef.current.origY + (e.clientY - dragRef.current.startY),
    });
  };

  const handleMouseUp = () => {
    dragRef.current.dragging = false;
  };

  return (
    <div style={{ padding: '16px 20px', height: 'calc(100vh - 64px)', display: 'flex', flexDirection: 'column', gap: 12, boxSizing: 'border-box' }}>
      <div
        style={{
          background: '#fff',
          border: '1px solid #e2e8f0',
          borderRadius: 12,
          padding: '12px 16px',
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 10,
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: 19, display: 'flex', alignItems: 'center', gap: 8, color: '#0f172a' }}>
            <Workflow size={22} color="#4f46e5" />
            Sơ Đồ Luồng Quy Trình (n8n Visual Flow)
          </h1>
          <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>{workflow.summary}</div>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {WORKFLOWS.map((wf) => (
            <button
              key={wf.id}
              type="button"
              onClick={() => switchWorkflow(wf.id)}
              style={{
                padding: '7px 12px',
                borderRadius: 8,
                border: activeWorkflowId === wf.id ? '1.5px solid #4f46e5' : '1px solid #cbd5e1',
                background: activeWorkflowId === wf.id ? '#eef2ff' : '#fff',
                color: activeWorkflowId === wf.id ? '#3730a3' : '#334155',
                fontWeight: 600,
                fontSize: 13,
                cursor: 'pointer',
              }}
            >
              {wf.label}
            </button>
          ))}

          <button
            type="button"
            onClick={fetchStats}
            disabled={loadingStats}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 5,
              padding: '7px 11px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: '#fff',
              color: '#0f172a',
              fontSize: 13,
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            <RefreshCw size={14} />
            {loadingStats ? '...' : 'Cập nhật live'}
          </button>
        </div>
      </div>

      <div style={{ flex: 1, minHeight: 0, display: 'grid', gridTemplateColumns: '1fr 350px', gap: 12 }}>
        <WorkflowCanvas
          workflow={workflow}
          selectedNode={selectedNode}
          stats={stats}
          zoom={zoom}
          pan={pan}
          onZoomIn={() => setZoom((z) => Math.min(1.4, +(z + 0.1).toFixed(2)))}
          onZoomOut={() => setZoom((z) => Math.max(0.5, +(z - 0.1).toFixed(2)))}
          onResetView={() => {
            setZoom(activeWorkflowId === 'master' ? 0.85 : 0.92);
            setPan({ x: 16, y: 16 });
          }}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onSelectNode={setSelectedNodeId}
        />

        {selectedNode && (
          <WorkflowNodeInspector
            selectedNode={selectedNode}
            stats={stats}
            onNavigate={navigate}
          />
        )}
      </div>
    </div>
  );
}
