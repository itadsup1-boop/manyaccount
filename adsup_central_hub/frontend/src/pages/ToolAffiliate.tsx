import {
  BrainCircuit,
  Film,
  FolderOpen,
  MonitorPlay,
  PlayCircle,
  Shirt,
  Sparkles,
  Workflow,
} from 'lucide-react';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import { AffiliateChromeTab } from '../features/affiliate/components/AffiliateChromeTab';
import { AffiliateMediaTab } from '../features/affiliate/components/AffiliateMediaTab';
import {
  AffiliateGrokTab,
  AffiliateOutfitTab,
} from '../features/affiliate/components/AffiliatePromptTabs';
import {
  AffiliateOutputsTab,
  AffiliatePreviewModal,
  AffiliateQueueTab,
} from '../features/affiliate/components/AffiliateQueueAndOutputsTabs';
import type { AffiliateAspectRatio, AffiliateFlowMode } from '../features/affiliate/types';
import { useAffiliateController } from '../features/affiliate/useAffiliateController';

export default function ToolAffiliate() {
  const ctrl = useAffiliateController();
  const isFlow = ctrl.settings.video_engine === 'flow';

  return (
    <div className="affiliate-page-container">
      <ToolPageHeader
        title="Tool Làm Video Affiliate (Flow & Grok Hub)"
        description="Chọn tạo video bằng Google Flow (tool tạo sẵn / Veo) hoặc Grok AI — đẩy ảnh, điền prompt, render và tải về tự động"
        status={
          <div className="tool-page-header__status" style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <span className={`status-badge-pill ${ctrl.isRendering ? 'is-running' : 'is-stopped'}`}>
              <span className="dot-indicator" />
              {ctrl.isRendering ? 'Đang Render Queue' : 'Hàng Chờ Dừng'}
            </span>
          </div>
        }
      />

      {/* Engine Selector + Browser Controls */}
      <div
        className="clean-white-card"
        style={{
          padding: '14px 18px',
          marginBottom: '16px',
          display: 'flex',
          flexDirection: 'column',
          gap: '12px',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '12px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <span style={{ fontSize: '13px', fontWeight: 700, color: 'var(--text-primary)' }}>
              Engine Tạo Video:
            </span>
            <div
              role="radiogroup"
              aria-label="Chọn nền tảng tạo video Affiliate"
              style={{
                display: 'inline-flex',
                padding: '3px',
                borderRadius: '8px',
                border: '1px solid var(--border)',
                backgroundColor: '#f8fafc',
                gap: '4px',
              }}
            >
              <button
                type="button"
                role="radio"
                aria-checked={isFlow}
                onClick={() => ctrl.handleUpdateSettings({ video_engine: 'flow' })}
                style={{
                  padding: '6px 14px',
                  borderRadius: '6px',
                  border: 'none',
                  cursor: 'pointer',
                  fontSize: '13px',
                  fontWeight: 700,
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  backgroundColor: isFlow ? '#0f766e' : 'transparent',
                  color: isFlow ? '#ffffff' : 'var(--text-secondary)',
                }}
              >
                <Workflow size={15} /> Google Flow
              </button>
              <button
                type="button"
                role="radio"
                aria-checked={!isFlow}
                onClick={() => ctrl.handleUpdateSettings({ video_engine: 'grok' })}
                style={{
                  padding: '6px 14px',
                  borderRadius: '6px',
                  border: 'none',
                  cursor: 'pointer',
                  fontSize: '13px',
                  fontWeight: 700,
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                  backgroundColor: !isFlow ? '#2563eb' : 'transparent',
                  color: !isFlow ? '#ffffff' : 'var(--text-secondary)',
                }}
              >
                <Sparkles size={15} /> Grok AI
              </button>
            </div>

            {!isFlow && (
              <label
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '6px',
                  fontSize: '13px',
                  color: 'var(--text-secondary)',
                  cursor: 'pointer',
                  marginLeft: '6px',
                }}
              >
                <input
                  type="checkbox"
                  checked={ctrl.settings.use_nano_banana}
                  onChange={(e) => ctrl.handleUpdateSettings({ use_nano_banana: e.target.checked })}
                />
                Chạy Nano Banana ghép dáng từ video mẫu trước
              </label>
            )}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn-upload-subtle"
              style={{
                backgroundColor: '#0f766e',
                color: '#ffffff',
                border: 'none',
                padding: '6px 12px',
                borderRadius: '6px',
                fontWeight: 600,
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                fontSize: '13px',
              }}
              onClick={ctrl.handleOpenFlowChrome}
            >
              <MonitorPlay size={14} /> Mở Chrome Google Flow
            </button>
            <button
              type="button"
              className="btn-upload-subtle"
              style={{
                backgroundColor: '#2563eb',
                color: '#ffffff',
                border: 'none',
                padding: '6px 12px',
                borderRadius: '6px',
                fontWeight: 600,
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                gap: '6px',
                fontSize: '13px',
              }}
              onClick={ctrl.handleOpenGrokChrome}
            >
              <MonitorPlay size={14} /> Mở Chrome Grok AI
            </button>
          </div>
        </div>

        {/* Google Flow specific config row */}
        {isFlow && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
              flexWrap: 'wrap',
              paddingTop: '10px',
              borderTop: '1px solid var(--border)',
            }}
          >
            <div style={{ flex: '1 1 320px', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <label
                htmlFor="affiliate-flow-url"
                style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}
              >
                Link Tool / Project Google Flow:
              </label>
              <input
                id="affiliate-flow-url"
                type="url"
                value={ctrl.settings.flow_url}
                onChange={(e) => ctrl.handleUpdateSettings({ flow_url: e.target.value })}
                placeholder="https://flow.google.com/shared/tool/..."
                style={{
                  flex: 1,
                  padding: '6px 10px',
                  borderRadius: '6px',
                  border: '1px solid var(--border)',
                  fontSize: '13px',
                  backgroundColor: '#ffffff',
                  color: 'var(--text-primary)',
                }}
              />
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <label
                htmlFor="affiliate-flow-mode"
                style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-secondary)' }}
              >
                Chế độ:
              </label>
              <select
                id="affiliate-flow-mode"
                value={ctrl.settings.flow_mode}
                onChange={(e) =>
                  ctrl.handleUpdateSettings({ flow_mode: e.target.value as AffiliateFlowMode })
                }
                style={{
                  padding: '6px 10px',
                  borderRadius: '6px',
                  border: '1px solid var(--border)',
                  fontSize: '13px',
                  backgroundColor: '#ffffff',
                }}
              >
                <option value="custom_project">Tool / Project đã tạo sẵn</option>
                <option value="frames_to_video">Frames to Video</option>
                <option value="ingredients_to_video">Ingredients to Video</option>
              </select>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <label
                htmlFor="affiliate-flow-ratio"
                style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-secondary)' }}
              >
                Tỉ lệ:
              </label>
              <select
                id="affiliate-flow-ratio"
                value={ctrl.settings.flow_aspect_ratio}
                onChange={(e) =>
                  ctrl.handleUpdateSettings({
                    flow_aspect_ratio: e.target.value as AffiliateAspectRatio,
                  })
                }
                style={{
                  padding: '6px 10px',
                  borderRadius: '6px',
                  border: '1px solid var(--border)',
                  fontSize: '13px',
                  backgroundColor: '#ffffff',
                }}
              >
                <option value="9:16">9:16 (Dọc TikTok)</option>
                <option value="16:9">16:9 (Ngang)</option>
              </select>
            </div>
          </div>
        )}

        {ctrl.chromeNotice && (
          <div
            style={{
              fontSize: '13px',
              color: '#92400e',
              fontWeight: 600,
              backgroundColor: '#fef3c7',
              padding: '6px 12px',
              borderRadius: '6px',
            }}
          >
            ⚡ {ctrl.chromeNotice}
          </div>
        )}
      </div>

      <div className="tool-tabs">
        <button type="button" className={`tool-tab ${ctrl.activeTab === 'media' ? 'is-active' : ''}`} onClick={() => ctrl.setActiveTab('media')}>
          <FolderOpen size={16} />
          <span>Quản Lý Kho Media</span>
        </button>
        <button type="button" className={`tool-tab ${ctrl.activeTab === 'grok' ? 'is-active' : ''}`} onClick={() => ctrl.setActiveTab('grok')}>
          <BrainCircuit size={16} />
          <span>Phân Tích Video & Prompt</span>
        </button>
        <button type="button" className={`tool-tab ${ctrl.activeTab === 'outfit' ? 'is-active' : ''}`} onClick={() => ctrl.setActiveTab('outfit')}>
          <Shirt size={16} />
          <span>Outfit & Prompt Editor</span>
        </button>
        <button type="button" className={`tool-tab ${ctrl.activeTab === 'queue' ? 'is-active' : ''}`} onClick={() => ctrl.setActiveTab('queue')}>
          <PlayCircle size={16} />
          <span>Hàng Chờ Render ({ctrl.queue.length})</span>
        </button>
        <button
          type="button"
          className={`tool-tab ${ctrl.activeTab === 'outputs' ? 'is-active' : ''}`}
          onClick={() => {
            ctrl.setActiveTab('outputs');
            ctrl.fetchOutputs();
          }}
        >
          <Film size={16} />
          <span>Video Thành Phẩm ({ctrl.outputs.length})</span>
        </button>
        <button
          type="button"
          className={`tool-tab ${ctrl.activeTab === 'chrome' ? 'is-active' : ''}`}
          onClick={() => {
            ctrl.setActiveTab('chrome');
            ctrl.fetchChromeProfiles();
          }}
        >
          <MonitorPlay size={16} />
          <span>Quản Lý Chrome ({ctrl.chromeProfiles.length})</span>
        </button>
      </div>

      {ctrl.activeTab === 'media' && (
        <AffiliateMediaTab
          images={ctrl.images}
          videos={ctrl.videos}
          audios={ctrl.audios}
          selectedImage={ctrl.selectedImage}
          selectedVideo={ctrl.selectedVideo}
          selectedAudio={ctrl.selectedAudio}
          onSelectImage={ctrl.setSelectedImage}
          onSelectVideo={ctrl.setSelectedVideo}
          onSelectAudio={ctrl.setSelectedAudio}
          onPreview={ctrl.setPreviewMedia}
          onFileUpload={ctrl.handleFileUpload}
          onAddToQueue={ctrl.handleAddToQueue}
        />
      )}

      {ctrl.activeTab === 'grok' && (
        <AffiliateGrokTab
          selectedVideo={ctrl.selectedVideo}
          isGrokAnalyzing={ctrl.isGrokAnalyzing}
          motionPrompt={ctrl.motionPrompt}
          setMotionPrompt={ctrl.setMotionPrompt}
          isSavingPrompt={ctrl.isSavingPrompt}
          promptNotice={ctrl.promptNotice}
          onRunGrokAnalysis={ctrl.handleRunGrokAnalysis}
          onSaveMotionPrompt={ctrl.handleSaveMotionPrompt}
        />
      )}

      {ctrl.activeTab === 'outfit' && (
        <AffiliateOutfitTab
          outfitDescription={ctrl.outfitDescription}
          setOutfitDescription={ctrl.setOutfitDescription}
          motionPrompt={ctrl.motionPrompt}
          setMotionPrompt={ctrl.setMotionPrompt}
          isSavingPrompt={ctrl.isSavingPrompt}
          promptNotice={ctrl.promptNotice}
          onSaveMotionPrompt={ctrl.handleSaveMotionPrompt}
        />
      )}

      {ctrl.activeTab === 'queue' && (
        <AffiliateQueueTab
          queue={ctrl.queue}
          isRendering={ctrl.isRendering}
          onToggleRender={ctrl.handleToggleRenderQueue}
          onRefreshQueue={ctrl.fetchQueueStatus}
          onRemoveItem={ctrl.handleRemoveQueueItem}
          onClearFinished={ctrl.handleClearFinishedQueue}
        />
      )}

      {ctrl.activeTab === 'outputs' && (
        <AffiliateOutputsTab
          outputs={ctrl.outputs}
          onRefreshOutputs={ctrl.fetchOutputs}
          onDeleteOutput={ctrl.handleDeleteOutput}
        />
      )}

      {ctrl.activeTab === 'chrome' && (
        <AffiliateChromeTab
          profiles={ctrl.chromeProfiles}
          isLoading={ctrl.isLoadingChrome}
          notice={ctrl.chromeNotice}
          onRefresh={ctrl.fetchChromeProfiles}
          onOpenProfile={ctrl.handleOpenChromeProfile}
          onImportCookies={ctrl.handleImportChromeCookies}
          onResetProfile={ctrl.handleResetChromeProfile}
        />
      )}

      {ctrl.previewMedia && (
        <AffiliatePreviewModal media={ctrl.previewMedia} onClose={() => ctrl.setPreviewMedia(null)} />
      )}
    </div>
  );
}
