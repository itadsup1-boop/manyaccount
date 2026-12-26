import { BookOpen, BrainCircuit, FileJson, Film, Lock, Network, RefreshCw, Sparkles } from 'lucide-react';
import { ChatGPTAuditPanel } from '../features/learning/components/audit/ChatGPTAuditPanel';
import { PromptOptimizerPanel } from '../features/learning/components/audit/PromptOptimizerPanel';
import { ChannelSelectorGrid } from '../features/learning/components/ChannelSelectorGrid';
import { GeminiKeyPoolPanel } from '../features/learning/components/GeminiKeyPoolPanel';
import { KnowledgeBrainMapPanel } from '../features/learning/components/brainMap/KnowledgeBrainMapPanel';
import { KnowledgeVaultPanel } from '../features/learning/components/vault/KnowledgeVaultPanel';
import { PlaybookAndPerformancePanel } from '../features/learning/components/PlaybookAndPerformancePanel';
import { VideoDecisionLogPanel } from '../features/learning/components/decisionLog/VideoDecisionLogPanel';
import { useAILearningController } from '../features/learning/useAILearningController';

export default function ToolAILearning() {
  const ctrl = useAILearningController();

  return (
    <div style={{ padding: '20px 24px', maxWidth: 1360, margin: '0 auto' }}>
      {/* Header */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 12,
          marginBottom: 18,
          background: '#fff',
          padding: '16px 20px',
          borderRadius: 12,
          border: '1px solid #e2e8f0',
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: 22, display: 'flex', alignItems: 'center', gap: 8, color: '#0f172a' }}>
            <BrainCircuit size={24} color="#7c3aed" />
            AI Agent Tự Học & Tối Ưu Nội Dung (Tất Cả Nguồn)
          </h1>
          <p style={{ margin: '4px 0 0', fontSize: 13, color: '#64748b' }}>
            Tự động kéo chỉ số từ TikTok Analytics (:4000) → Gemini Critic rút kinh nghiệm (chỉ đọc TEXT) → Bơm bài học vào Bài Báo, FB Page, FB Group & TikTok.
            {ctrl.syncedAt ? ` · Đồng bộ gần nhất: ${ctrl.syncedAt}` : ''}
          </p>
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button
            type="button"
            disabled={!!ctrl.busyAction}
            onClick={ctrl.handleSyncMetrics}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '9px 14px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: '#fff',
              color: '#0f172a',
              fontWeight: 600,
              cursor: ctrl.busyAction ? 'wait' : 'pointer',
            }}
          >
            <RefreshCw size={16} />
            {ctrl.busyAction === 'sync' ? 'Đang đồng bộ...' : 'Đồng bộ số liệu (:4000)'}
          </button>

          <button
            type="button"
            disabled={!!ctrl.busyAction}
            onClick={ctrl.handleRunAll}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '9px 16px',
              borderRadius: 8,
              border: 'none',
              background: '#7c3aed',
              color: '#fff',
              fontWeight: 600,
              cursor: ctrl.busyAction ? 'wait' : 'pointer',
            }}
          >
            <Sparkles size={16} />
            {ctrl.busyAction === 'run-all' ? 'Đang phân tích 6 kênh...' : 'Chạy AI Tự Học Toàn Bộ Kênh'}
          </button>
        </div>
      </div>

      {ctrl.notice && (
        <div
          style={{
            marginBottom: 16,
            padding: '10px 14px',
            borderRadius: 8,
            background: ctrl.notice.type === 'ok' ? '#ecfdf5' : '#fef2f2',
            border: `1px solid ${ctrl.notice.type === 'ok' ? '#6ee7b7' : '#fca5a5'}`,
            color: ctrl.notice.type === 'ok' ? '#065f46' : '#991b1b',
            fontSize: 14,
          }}
        >
          {ctrl.notice.text}
        </div>
      )}

      <GeminiKeyPoolPanel />

      <ChannelSelectorGrid
        channels={ctrl.channels}
        selectedChannelId={ctrl.current?.channel_id}
        onSelect={ctrl.setSelectedId}
      />

      {ctrl.loading && !ctrl.current && (
        <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>Đang tải dữ liệu...</div>
      )}

      {ctrl.current && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Sub-Tab Bar */}
          <div
            style={{
              display: 'inline-flex',
              flexWrap: 'wrap',
              gap: 6,
              background: '#fff',
              padding: 6,
              borderRadius: 12,
              border: '1px solid #e2e8f0',
              alignSelf: 'flex-start',
            }}
          >
            <button
              type="button"
              onClick={() => ctrl.setActiveSubTab('playbook')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: ctrl.activeSubTab === 'playbook' ? '#7c3aed' : 'transparent',
                color: ctrl.activeSubTab === 'playbook' ? '#fff' : '#475569',
              }}
            >
              <BrainCircuit size={15} /> Playbook & Hiệu Suất
            </button>
            <button
              type="button"
              onClick={() => ctrl.setActiveSubTab('knowledge')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: ctrl.activeSubTab === 'knowledge' ? '#0284c7' : 'transparent',
                color: ctrl.activeSubTab === 'knowledge' ? '#fff' : '#475569',
              }}
            >
              <BookOpen size={15} /> Kho Tri Thức & Giả Thuyết (RAG)
            </button>
            <button
              type="button"
              onClick={() => ctrl.setActiveSubTab('brain_map')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: ctrl.activeSubTab === 'brain_map' ? '#0f172a' : 'transparent',
                color: ctrl.activeSubTab === 'brain_map' ? '#fff' : '#475569',
              }}
            >
              <Network size={15} /> Bản Đồ Não AI (Brain Map)
            </button>
            <button
              type="button"
              onClick={() => ctrl.setActiveSubTab('decision_logs')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: ctrl.activeSubTab === 'decision_logs' ? '#0f766e' : 'transparent',
                color: ctrl.activeSubTab === 'decision_logs' ? '#fff' : '#475569',
              }}
            >
              <Film size={15} /> Nhật Ký Quyết Định Video
            </button>
            <button
              type="button"
              onClick={() => ctrl.setActiveSubTab('audit')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: ctrl.activeSubTab === 'audit' ? '#2563eb' : 'transparent',
                color: ctrl.activeSubTab === 'audit' ? '#fff' : '#475569',
              }}
            >
              <FileJson size={15} /> Kiểm Tra ChatGPT (Audit)
            </button>
            <button
              type="button"
              onClick={() => ctrl.setActiveSubTab('optimizer')}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                fontSize: 13,
                fontWeight: 700,
                cursor: 'pointer',
                background: ctrl.activeSubTab === 'optimizer' ? '#059669' : 'transparent',
                color: ctrl.activeSubTab === 'optimizer' ? '#fff' : '#475569',
              }}
            >
              <Lock size={15} /> Tối Ưu Prompt (Khóa JSON)
            </button>
          </div>

          {ctrl.activeSubTab === 'knowledge' && (
            <KnowledgeVaultPanel
              channelId={ctrl.current.channel_id}
              channelDisplayName={ctrl.current.display_name}
            />
          )}
          {ctrl.activeSubTab === 'brain_map' && (
            <KnowledgeBrainMapPanel defaultChannelId={ctrl.current.channel_id} />
          )}
          {ctrl.activeSubTab === 'decision_logs' && (
            <VideoDecisionLogPanel
              channelId={ctrl.current.channel_id}
              channelDisplayName={ctrl.current.display_name}
            />
          )}
          {ctrl.activeSubTab === 'audit' && <ChatGPTAuditPanel channelId={ctrl.current.channel_id} />}
          {ctrl.activeSubTab === 'optimizer' && <PromptOptimizerPanel channelId={ctrl.current.channel_id} />}

          {ctrl.activeSubTab === 'playbook' && (
            <PlaybookAndPerformancePanel
              current={ctrl.current}
              busyAction={ctrl.busyAction}
              editedLessonsText={ctrl.editedLessonsText}
              onChangeEditedLessons={ctrl.setEditedLessonsText}
              onToggleMode={ctrl.handleToggleMode}
              onToggleEnabled={ctrl.handleToggleEnabled}
              onRunCritic={ctrl.handleRunChannelCritic}
              onRollback={ctrl.handleRollback}
              onApprove={ctrl.handleApprove}
              onReject={ctrl.handleReject}
            />
          )}
        </div>
      )}
    </div>
  );
}
