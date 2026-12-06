import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { learningApi } from '../../../../api/learningApi';
import type { KnowledgeGraphData, KnowledgeKind, KnowledgeRagResult } from '../../types';
import { BrainMapCanvas } from './BrainMapCanvas';
import { BrainMapDigest } from './BrainMapDigest';
import { BrainMapHeatmap } from './BrainMapHeatmap';
import { BrainMapInspector } from './BrainMapInspector';
import { BrainMapToolbar } from './BrainMapToolbar';
import { computeConstellationLayout, type ChannelCenterInfo, type PositionedNode } from './constellationLayout';

interface KnowledgeBrainMapPanelProps {
  defaultChannelId?: string;
}

export function KnowledgeBrainMapPanel({ defaultChannelId = 'Adsupnews' }: KnowledgeBrainMapPanelProps) {
  const [graph, setGraph] = useState<KnowledgeGraphData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busyAction, setBusyAction] = useState('');

  const [filterChannel, setFilterChannel] = useState<string>('');
  const [filterKind, setFilterKind] = useState<KnowledgeKind | ''>('');
  const [showBridges, setShowBridges] = useState<boolean>(true);
  const [showLabels, setShowLabels] = useState<boolean>(true);
  const [fullscreen, setFullscreen] = useState<boolean>(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const [ragChannel, setRagChannel] = useState<string>(defaultChannelId);
  const [ragQuery, setRagQuery] = useState<string>('');
  const [ragResult, setRagResult] = useState<KnowledgeRagResult | null>(null);

  const [canvasSize, setCanvasSize] = useState({ width: 920, height: 600 });
  const cameraRef = useRef({ x: 0, y: 0, zoom: 0.72 });
  const nodesRef = useRef<PositionedNode[]>([]);

  useEffect(() => {
    if (defaultChannelId) setRagChannel(defaultChannelId);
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
    if (!graph) {
      return { nodes: [] as PositionedNode[], channelCenters: {} as Record<string, ChannelCenterInfo> };
    }
    return computeConstellationLayout(graph);
  }, [graph]);

  useEffect(() => {
    nodesRef.current = layout.nodes;
  }, [layout.nodes]);

  const nodeMap = useMemo(() => {
    const m = new Map<string, PositionedNode>();
    layout.nodes.forEach((n) => m.set(n.id, n));
    return m;
  }, [layout.nodes]);

  const selectedNode = selectedNodeId ? nodeMap.get(selectedNodeId) || null : null;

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
      cameraRef.current = { x: -(minX + maxX) / 2, y: -(minY + maxY) / 2, zoom: z };
    },
    [canvasSize.height, canvasSize.width],
  );

  useEffect(() => {
    if (layout.nodes.length > 0) fitView(filterChannel || undefined);
  }, [layout.nodes.length, filterChannel, fitView]);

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

  const handleNodeFeedback = async (entryId: number, action: 'upvote' | 'downvote' | 'archive') => {
    setBusyAction(`fb-${entryId}`);
    try {
      await learningApi.feedbackKnowledge(entryId, action);
      await loadGraph();
      if (action === 'archive') setSelectedNodeId(null);
    } catch (err) {
      setError(String(err));
    } finally {
      setBusyAction('');
    }
  };

  const connectedEntries = useMemo(() => {
    if (!selectedNode || selectedNode.type === 'entry') return [];
    if (selectedNode.type === 'core') {
      return layout.nodes.filter((n) => n.type === 'entry' && n.channel_id === '_global').slice(0, 15);
    }
    if (selectedNode.type === 'channel') {
      return layout.nodes.filter((n) => n.type === 'entry' && n.channel_id === selectedNode.channel_id).slice(0, 18);
    }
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
        <div style={{ padding: '10px 14px', borderRadius: 8, background: '#fef2f2', border: '1px solid #fca5a5', color: '#991b1b', fontSize: 13 }}>
          {error}
        </div>
      )}

      {graph && (
        <BrainMapHeatmap
          graph={graph}
          filterChannel={filterChannel}
          filterKind={filterKind}
          busyAction={busyAction}
          onSelectChannel={(cid) => {
            setFilterChannel(filterChannel === cid ? '' : cid);
            setFilterKind('');
            setRagResult(null);
          }}
          onSelectCell={(cid, kind) => {
            if (filterChannel === cid && filterKind === kind) {
              setFilterChannel('');
              setFilterKind('');
            } else {
              setFilterChannel(cid);
              setFilterKind(kind);
              setRagResult(null);
            }
          }}
          onSeedGlobalCraft={handleSeedGlobalCraft}
          onRefresh={loadGraph}
        />
      )}

      {graph && (
        <BrainMapDigest
          graph={graph}
          nodes={layout.nodes}
          filterChannel={filterChannel}
          onSelectNode={setSelectedNodeId}
        />
      )}

      <div
        style={{
          ...(fullscreen ? { position: 'fixed', inset: 14, zIndex: 90, boxShadow: '0 24px 64px rgba(0,0,0,0.45)' } : {}),
          background: '#0b1120',
          borderRadius: 14,
          border: '1px solid #1e293b',
          overflow: 'hidden',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        <BrainMapToolbar
          graph={graph}
          ragChannel={ragChannel}
          setRagChannel={setRagChannel}
          ragQuery={ragQuery}
          setRagQuery={setRagQuery}
          ragResult={ragResult}
          busyAction={busyAction}
          showBridges={showBridges}
          setShowBridges={setShowBridges}
          showLabels={showLabels}
          setShowLabels={setShowLabels}
          fullscreen={fullscreen}
          setFullscreen={setFullscreen}
          filterChannel={filterChannel}
          filterKind={filterKind}
          setFilterKind={setFilterKind}
          onRunRagLaser={handleRunRagLaser}
          onClearRag={() => setRagResult(null)}
          onZoomIn={() => {
            cameraRef.current.zoom = Math.min(2.6, cameraRef.current.zoom * 1.25);
          }}
          onZoomOut={() => {
            cameraRef.current.zoom = Math.max(0.28, cameraRef.current.zoom * 0.8);
          }}
          onResetFit={() => {
            setFilterChannel('');
            setFilterKind('');
            setRagResult(null);
            fitView();
          }}
          onClearFilters={() => {
            setFilterChannel('');
            setFilterKind('');
          }}
        />

        <div style={{ display: 'flex', flex: 1, position: 'relative', minHeight: 590 }}>
          <BrainMapCanvas
            graph={graph}
            nodesRef={nodesRef}
            layoutNodes={layout.nodes}
            channelCenters={layout.channelCenters}
            cameraRef={cameraRef}
            canvasSize={canvasSize}
            setCanvasSize={setCanvasSize}
            fullscreen={fullscreen}
            filterChannel={filterChannel}
            filterKind={filterKind}
            showBridges={showBridges}
            showLabels={showLabels}
            selectedNodeId={selectedNodeId}
            setSelectedNodeId={setSelectedNodeId}
            ragResult={ragResult}
          />

          {selectedNode && (
            <BrainMapInspector
              selectedNode={selectedNode}
              connectedEntries={connectedEntries}
              maxHeight={canvasSize.height}
              busyAction={busyAction}
              onClose={() => setSelectedNodeId(null)}
              onSelectNode={setSelectedNodeId}
              onFilterChannel={setFilterChannel}
              onNodeFeedback={handleNodeFeedback}
            />
          )}
        </div>
      </div>
    </div>
  );
}
