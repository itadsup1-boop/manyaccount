import { ShieldAlert } from 'lucide-react';
import FacebookGroupReviewPanel from '../features/facebook/components/FacebookGroupReviewPanel';
import FacebookGroupSourcesPanel from '../features/facebook/components/groupSources/FacebookGroupSourcesPanel';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import ToolTabs from '../components/ui/ToolTabs';
import { useAuth } from '../context/AuthContext';
import {
  FacebookContentTab,
  FacebookDisplayTab,
  FacebookPromptTab,
  FacebookVoiceTab,
} from '../features/facebook/components/FacebookConfigTabs';
import { FacebookPageSourcesTab } from '../features/facebook/components/FacebookPageSourcesTab';
import { FacebookPipelineTab } from '../features/facebook/components/FacebookPipelineTab';
import {
  FacebookViaCookieBox,
  FacebookViaHeaderStatus,
} from '../features/facebook/components/FacebookViaHeaderBar';
import { FACEBOOK_TABS } from '../features/facebook/types';
import { useFacebookController } from '../features/facebook/useFacebookController';
import '../features/facebook/facebook.css';
import '../features/tiktok/tiktok.css';

export default function ToolFacebook() {
  const { isAdmin } = useAuth();
  const ctrl = useFacebookController();

  return (
    <div className="facebook-page">
      <ToolPageHeader
        title="Tool Facebook"
        description="Tự động cào tin bài Facebook Page và Group độc lập"
        status={
          <FacebookViaHeaderStatus
            aiProvider={ctrl.aiProvider}
            onSetAiProvider={ctrl.handleSetAiProvider}
            onOpenGeminiChrome={ctrl.handleOpenGeminiChrome}
            uniqueChannels={ctrl.uniqueChannels}
            facebookAuth={ctrl.facebookAuth}
            selectedViaChannel={ctrl.selectedViaChannel}
            onSelectViaChannel={ctrl.handleSelectViaChannel}
            onFacebookLogin={ctrl.handleFacebookLogin}
            onToggleCookieBox={() => ctrl.setShowViaCookieBox((prev) => !prev)}
          />
        }
      />

      {ctrl.showViaCookieBox && (
        <FacebookViaCookieBox
          selectedViaChannel={ctrl.selectedViaChannel}
          viaCookieText={ctrl.viaCookieText}
          onChangeViaCookieText={ctrl.setViaCookieText}
          onImportCookies={ctrl.handleImportFacebookCookies}
          onClose={() => ctrl.setShowViaCookieBox(false)}
        />
      )}

      {!isAdmin && (
        <div style={{ background: 'rgba(59, 130, 246, 0.1)', border: '1px solid rgba(59, 130, 246, 0.3)', margin: '1rem 0', padding: '0.75rem 1rem', borderRadius: '10px', color: '#93c5fd', fontSize: '0.85rem', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <ShieldAlert size={18} />
          <span>Bạn đang ở chế độ <strong>Người dùng (User Role)</strong>. Các thao tác điều khiển bot, đổi AI Engine hoặc sửa cấu hình chỉ dành cho Admin.</span>
        </div>
      )}

      <ToolTabs
        activeTab={ctrl.activeTab}
        ariaLabel="Các mục Tool Facebook"
        tabs={FACEBOOK_TABS}
        onChange={(tab) => ctrl.setActiveTab(tab)}
      />

      {ctrl.activeTab === 'pipeline' && (
        <FacebookPipelineTab
          uniqueChannels={ctrl.uniqueChannels}
          sources={ctrl.sources}
          groupSources={ctrl.groupSources}
          pageStatus={ctrl.pageStatus}
          groupStatus={ctrl.groupStatus}
          runPageChannels={ctrl.runPageChannels}
          runGroupChannels={ctrl.runGroupChannels}
          pageLogRef={ctrl.pageLogRef}
          groupLogRef={ctrl.groupLogRef}
          onToggleRunChannel={ctrl.toggleRunChannel}
          onSetRunPageChannels={ctrl.setRunPageChannels}
          onSetRunGroupChannels={ctrl.setRunGroupChannels}
          onStart={ctrl.handleStart}
          onStartOnce={ctrl.handleStartOnce}
          onStop={ctrl.handleStop}
        />
      )}

      {ctrl.activeTab === 'sources' && (
        <FacebookPageSourcesTab
          editingSourceId={ctrl.editingSourceId}
          newSource={ctrl.newSource}
          setNewSource={ctrl.setNewSource}
          uniqueChannels={ctrl.uniqueChannels}
          sources={ctrl.sources}
          selectedPageChannels={ctrl.selectedPageChannels}
          pageRows={ctrl.pageRows}
          pageFilterChannel={ctrl.pageFilterChannel}
          setPageFilterChannel={ctrl.setPageFilterChannel}
          onTogglePageTargetChannel={ctrl.togglePageTargetChannel}
          onUpdatePageRow={ctrl.updatePageRow}
          onAddPageRow={ctrl.addPageRow}
          onRemovePageRow={ctrl.removePageRow}
          onSaveOrAddSource={ctrl.handleAddSource}
          onCancelEdit={ctrl.cancelEditSource}
          onRefreshSources={ctrl.fetchSources}
          onEditSource={ctrl.handleEditSource}
          onDeleteSource={ctrl.handleDeleteSource}
        />
      )}

      {ctrl.activeTab === 'groups' && (
        <FacebookGroupSourcesPanel
          sources={ctrl.groupSources}
          channels={ctrl.uniqueChannels}
          auth={ctrl.facebookAuth}
          onRefresh={ctrl.fetchGroupSources}
          onRefreshPages={ctrl.fetchSources}
          onLogin={ctrl.handleFacebookLogin}
        />
      )}

      {ctrl.activeTab === 'group-review' && <FacebookGroupReviewPanel />}

      {ctrl.activeTab === 'content' && (
        <FacebookContentTab
          selectedChannel={ctrl.selectedChannel}
          uniqueChannels={ctrl.uniqueChannels}
          channelProfile={ctrl.channelProfile}
          onChannelSelect={ctrl.handleChannelSelect}
          onProfileUpdate={ctrl.handleProfileUpdate}
          onSaveProfile={ctrl.handleSaveChannelProfile}
        />
      )}

      {ctrl.activeTab === 'display' && (
        <FacebookDisplayTab
          selectedChannel={ctrl.selectedChannel}
          uniqueChannels={ctrl.uniqueChannels}
          channelConfig={ctrl.channelConfig}
          onChannelSelect={ctrl.handleChannelSelect}
          onSaveProfile={ctrl.handleSaveChannelProfile}
          onConfigField={ctrl.handleConfigField}
          onTitleEditorChange={ctrl.handleFacebookTitleEditorChange}
        />
      )}

      {ctrl.activeTab === 'prompt' && (
        <FacebookPromptTab
          promptContent={ctrl.promptContent}
          setPromptContent={ctrl.setPromptContent}
          onSavePrompt={ctrl.handleSavePrompt}
        />
      )}

      {ctrl.activeTab === 'voice' && (
        <FacebookVoiceTab
          voiceConfig={ctrl.voiceConfig}
          onChangeVoice={ctrl.handleVoiceConfigChange}
          onSaveVoice={ctrl.handleSaveVoiceConfig}
        />
      )}
    </div>
  );
}
