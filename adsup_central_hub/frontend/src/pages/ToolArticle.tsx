import { Link } from 'react-router-dom';
import { PlusCircle } from 'lucide-react';
import ImportJsonPanel from '../features/article/components/importJson/ImportJsonPanel';
import { useAuth } from '../context/AuthContext';
import { ArticleChromeTab } from '../features/article/components/ArticleChromeTab';
import {
  ArticleAssetsTab,
  ArticlePromptTab,
  ArticleVisualTab,
} from '../features/article/components/ArticleConfigTabs';
import { ArticleHistoryTab } from '../features/article/components/ArticleHistoryTab';
import { ArticlePipelineTab } from '../features/article/components/ArticlePipelineTab';
import { ArticleProfileTab } from '../features/article/components/ArticleProfileTab';
import { useArticleController } from '../features/article/useArticleController';

export default function ToolArticle() {
  const { isAdmin } = useAuth();
  const ctrl = useArticleController();

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem', flexWrap: 'wrap', gap: '10px' }}>
        <h2 className="page-title" style={{ margin: 0 }}>Tool Video Tin Tức Tự Động</h2>
        {isAdmin && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', background: 'rgba(255,255,255,0.06)', borderRadius: '8px', padding: '4px 10px' }}>
            <span style={{ fontSize: '13px', fontWeight: 600, color: 'var(--text-secondary)' }}>🤖 AI Engine:</span>
            <button
              type="button"
              className={`btn ${ctrl.aiProvider === 'chatgpt' ? 'btn-primary' : 'btn-ghost'}`}
              style={{ padding: '3px 10px', fontSize: '12px', borderRadius: '6px' }}
              onClick={() => ctrl.handleSetAiProvider('chatgpt')}
            >
              ChatGPT
            </button>
            <button
              type="button"
              className={`btn ${ctrl.aiProvider === 'gemini' ? 'btn-primary' : 'btn-ghost'}`}
              style={{ padding: '3px 10px', fontSize: '12px', borderRadius: '6px' }}
              onClick={() => ctrl.handleSetAiProvider('gemini')}
            >
              Gemini (Web)
            </button>
          </div>
        )}
      </div>

      {!isAdmin && !ctrl.sourcesLoading && ctrl.uniqueChannels.length === 0 && (
        <div style={{ background: '#eff6ff', border: '1px solid #bfdbfe', marginBottom: '1rem', padding: '0.85rem 1rem', borderRadius: '10px', color: '#1e40af', fontSize: '0.88rem', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px' }}>
          <span>Bạn chưa có kênh riêng nào. Hãy tạo kênh đầu tiên để bắt đầu quản lý nguồn báo và tự động dựng video.</span>
          <Link to="/channels" className="btn btn-primary" style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '6px', padding: '0.45rem 0.9rem', fontSize: '0.84rem' }}>
            <PlusCircle size={15} /> Đăng Ký Kênh Mới
          </Link>
        </div>
      )}

      <div className="tab-headers">
        <button className={`tab-header ${ctrl.activeTab === 'pipeline' ? 'active' : ''}`} onClick={() => ctrl.setActiveTab('pipeline')}>📰 Pipeline</button>
        <button className={`tab-header ${ctrl.activeTab === 'import' ? 'active' : ''}`} onClick={() => ctrl.setActiveTab('import')}>📥 Import JSON</button>
        <button className={`tab-header ${ctrl.activeTab === 'chrome' ? 'active' : ''}`} onClick={() => ctrl.setActiveTab('chrome')}>🌐 Trình duyệt</button>
        <button className={`tab-header ${ctrl.activeTab === 'history' ? 'active' : ''}`} onClick={() => ctrl.setActiveTab('history')}>🔎 Bài đã làm</button>
        <button className={`tab-header ${ctrl.activeTab === 'visual' ? 'active' : ''}`} onClick={() => ctrl.setActiveTab('visual')}>🎨 Căn chỉnh Text</button>
        <button className={`tab-header ${ctrl.activeTab === 'profile' ? 'active' : ''}`} onClick={() => ctrl.setActiveTab('profile')}>🎯 Chỉ đạo nội dung</button>
        <button className={`tab-header ${ctrl.activeTab === 'assets' ? 'active' : ''}`} onClick={() => ctrl.setActiveTab('assets')}>🖼️ Frame & Logo</button>
        {isAdmin && (
          <button className={`tab-header ${ctrl.activeTab === 'prompt' ? 'active' : ''}`} onClick={() => ctrl.setActiveTab('prompt')}>🧠 Prompt</button>
        )}
      </div>

      <div className="tabs-container">
        {ctrl.activeTab === 'pipeline' && (
          <ArticlePipelineTab
            uniqueChannels={ctrl.uniqueChannels}
            sources={ctrl.sources}
            sourcesLoading={ctrl.sourcesLoading}
            isAdmin={isAdmin}
            newSource={ctrl.newSource}
            setNewSource={ctrl.setNewSource}
            isRunning={ctrl.isRunning}
            logs={ctrl.logs}
            terminalRef={ctrl.terminalRef}
            onAddSource={ctrl.handleAddSource}
            onRefreshSources={() => ctrl.fetchSources()}
            onToggleActive={ctrl.handleToggleSourceActive}
            onToggleHideChrome={ctrl.handleToggleSourceHideChrome}
            onDeleteSource={ctrl.handleDeleteSource}
            onStart={ctrl.handleStart}
            onStop={ctrl.handleStop}
            onStartOnce={ctrl.handleStartOnce}
          />
        )}

        {ctrl.activeTab === 'import' && <ImportJsonPanel channels={ctrl.uniqueChannels} />}

        {ctrl.activeTab === 'history' && (
          <ArticleHistoryTab
            processedLinks={ctrl.processedLinks}
            processedCount={ctrl.processedCount}
            processedSearch={ctrl.processedSearch}
            setProcessedSearch={ctrl.setProcessedSearch}
            processedLoading={ctrl.processedLoading}
            processedDuplicates={ctrl.processedDuplicates}
            onFetchProcessedLinks={() => ctrl.fetchProcessedLinks()}
          />
        )}

        {ctrl.activeTab === 'chrome' && (
          <ArticleChromeTab
            uniqueChannels={ctrl.uniqueChannels}
            onOpenGeminiChrome={ctrl.handleOpenGeminiChrome}
            onOpenChrome={ctrl.handleOpenChrome}
            onImportCookies={ctrl.handleImportArticleCookies}
          />
        )}

        {ctrl.activeTab === 'visual' && (
          <ArticleVisualTab
            selectedChannel={ctrl.selectedChannel}
            uniqueChannels={ctrl.uniqueChannels}
            config={ctrl.config}
            onChannelChange={ctrl.handleChannelChange}
            onConfigUpdate={ctrl.handleConfigUpdate}
            onSaveConfig={ctrl.handleSaveConfig}
          />
        )}

        {ctrl.activeTab === 'profile' && (
          <ArticleProfileTab
            selectedChannel={ctrl.selectedChannel}
            uniqueChannels={ctrl.uniqueChannels}
            contentProfile={ctrl.contentProfile}
            onChannelChange={ctrl.handleChannelChange}
            onProfileUpdate={ctrl.handleProfileUpdate}
            onSaveConfig={ctrl.handleSaveConfig}
          />
        )}

        {ctrl.activeTab === 'assets' && (
          <ArticleAssetsTab
            selectedChannel={ctrl.selectedChannel}
            uniqueChannels={ctrl.uniqueChannels}
            config={ctrl.config}
            library={ctrl.library}
            onChannelChange={ctrl.handleChannelChange}
          />
        )}

        {isAdmin && ctrl.activeTab === 'prompt' && (
          <ArticlePromptTab
            promptContent={ctrl.promptContent}
            setPromptContent={ctrl.setPromptContent}
            onSavePrompt={ctrl.handleSavePrompt}
          />
        )}
      </div>
    </div>
  );
}
