import {
  BrainCircuit,
  Film,
  FolderOpen,
  MonitorPlay,
  PlayCircle,
  Shirt,
} from 'lucide-react';
import ToolPageHeader from '../components/ui/ToolPageHeader';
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
import { useAffiliateController } from '../features/affiliate/useAffiliateController';

export default function ToolAffiliate() {
  const ctrl = useAffiliateController();

  return (
    <div className="affiliate-page-container">
      <ToolPageHeader
        title="Tool Làm Video Affiliate (Veo Auto Hub)"
        description="Tự động phân tích Motion (Grok AI), quản lý Chrome Profile, ghép Video sản phẩm & xuất hàng loạt"
        status={
          <div className="tool-page-header__status" style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <span className={`status-badge-pill ${ctrl.isRendering ? 'is-running' : 'is-stopped'}`}>
              <span className="dot-indicator" />
              {ctrl.isRendering ? 'Đang Render Queue' : 'Hàng Chờ Dừng'}
            </span>
          </div>
        }
      />

      <div className="clean-white-card" style={{ padding: '12px 18px', marginBottom: '16px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--text-secondary)' }}>Quản Lý Trình Duyệt AI:</span>
          <button
            type="button"
            className="btn-upload-subtle"
            style={{ backgroundColor: '#2563eb', color: '#ffffff', border: 'none', padding: '6px 14px', borderRadius: '6px', fontWeight: 600, cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '6px' }}
            onClick={ctrl.handleOpenGrokChrome}
          >
            <MonitorPlay size={15} /> 🌐 Quản Lý Grok AI
          </button>
          <button
            type="button"
            className="btn-upload-subtle"
            style={{ backgroundColor: '#0284c7', color: '#ffffff', border: 'none', padding: '6px 14px', borderRadius: '6px', fontWeight: 600, cursor: 'pointer', display: 'flex', alignItems: 'center', gap: '6px' }}
            onClick={ctrl.handleOpenNanoChrome}
          >
            <MonitorPlay size={15} /> 🌐 Quản Lý Nano Banana
          </button>
        </div>

        {ctrl.chromeNotice && (
          <span style={{ fontSize: '13px', color: '#d97706', fontWeight: 600, backgroundColor: '#fef3c7', padding: '4px 10px', borderRadius: '6px' }}>
            ⚡ {ctrl.chromeNotice}
          </span>
        )}
      </div>

      <div className="tool-tabs">
        <button type="button" className={`tool-tab ${ctrl.activeTab === 'media' ? 'is-active' : ''}`} onClick={() => ctrl.setActiveTab('media')}>
          <FolderOpen size={16} />
          <span>Quản Lý Kho Media</span>
        </button>
        <button type="button" className={`tool-tab ${ctrl.activeTab === 'grok' ? 'is-active' : ''}`} onClick={() => ctrl.setActiveTab('grok')}>
          <BrainCircuit size={16} />
          <span>Phân Tích Motion (Grok AI)</span>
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
        />
      )}

      {ctrl.activeTab === 'outputs' && (
        <AffiliateOutputsTab outputs={ctrl.outputs} onRefreshOutputs={ctrl.fetchOutputs} />
      )}

      {ctrl.previewMedia && (
        <AffiliatePreviewModal media={ctrl.previewMedia} onClose={() => ctrl.setPreviewMedia(null)} />
      )}
    </div>
  );
}
