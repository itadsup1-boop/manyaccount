import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Save, Sliders, Trash2, Upload } from 'lucide-react';
import VisualTextEditor from '../../../components/editors/VisualTextEditor';
import EditModePreviewStudio from '../../../components/editors/EditModePreviewStudio';
import type { EditModeId } from '../../../components/editors/editModesCatalog';
import type { ArticleConfig, ArticleLibrary } from '../types';

interface ArticleVisualTabProps {
  selectedChannel: string;
  uniqueChannels: string[];
  config: ArticleConfig;
  onChannelChange: (channel: string) => void;
  onConfigUpdate: (updates: Record<string, any>) => void;
  onSaveConfig: () => void;
}

export function ArticleVisualTab({
  selectedChannel,
  uniqueChannels,
  config,
  onChannelChange,
  onConfigUpdate,
  onSaveConfig,
}: ArticleVisualTabProps) {
  const [previewMode, setPreviewMode] = useState<EditModeId>('article_news');

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.1rem' }}>
      <div className="channel-select-bar" style={{ flexWrap: 'wrap', gap: '0.65rem' }}>
        <label>🎯 Chọn kênh:</label>
        <select className="form-select" value={selectedChannel} onChange={(e) => onChannelChange(e.target.value)}>
          <option>-- Chọn kênh --</option>
          {uniqueChannels.map((ch) => (
            <option key={ch} value={ch}>
              {ch}
            </option>
          ))}
        </select>
        <button className="btn btn-success" onClick={onSaveConfig} disabled={selectedChannel === '-- Chọn kênh --'}>
          <Save size={18} /> Lưu Cấu Hình
        </button>
        <Link
          to="/edit-studio"
          className="btn btn-ghost"
          style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
        >
          <Sliders size={15} /> Mở Studio tất cả dạng Edit
        </Link>
      </div>

      <EditModePreviewStudio
        selectedMode={previewMode}
        onSelectMode={(modeId) => {
          setPreviewMode(modeId);
          onConfigUpdate({ default_edit_mode: modeId });
        }}
        channelId={selectedChannel}
        config={config}
        modeOverrides={(config as any)?.edit_mode_overrides}
        customModes={(config as any)?.custom_edit_modes}
        allowedModes={['article_news', 'full_ai_voiceover', 'intro_frame_body_clean_ai_voice']}
        compact
        savedDefaultMode={(config as any)?.default_edit_mode || 'article_news'}
      />

      <div className="visual-editors-grid">
        <VisualTextEditor
          channelId={selectedChannel}
          frameType="intro"
          config={config}
          hasFrame={config.has_frame_intro}
          onConfigChange={onConfigUpdate}
          label="🎬 Frame Intro — Căn text Tiêu đề (Hook)"
        />
        <VisualTextEditor
          channelId={selectedChannel}
          frameType="content"
          config={config}
          hasFrame={config.has_frame_content}
          onConfigChange={onConfigUpdate}
          label="📝 Frame Content — Căn text Phụ đề (Nội dung)"
        />
      </div>
    </div>
  );
}

interface ArticleAssetsTabProps {
  selectedChannel: string;
  uniqueChannels: string[];
  config: ArticleConfig;
  library: ArticleLibrary;
  onChannelChange: (channel: string) => void;
}

export function ArticleAssetsTab({
  selectedChannel,
  uniqueChannels,
  config,
  library,
  onChannelChange,
}: ArticleAssetsTabProps) {
  return (
    <div className="grid">
      <div className="card">
        <h3>🖼️ Quản lý Frame & Logo</h3>
        <div className="form-group" style={{ marginTop: '1rem' }}>
          <label className="form-label">Chọn ID kênh/TikTok:</label>
          <select className="form-select" value={selectedChannel} onChange={(e) => onChannelChange(e.target.value)}>
            <option>-- Chọn kênh --</option>
            {uniqueChannels.map((ch) => (
              <option key={ch} value={ch}>
                {ch}
              </option>
            ))}
          </select>
        </div>

        <div className="asset-section">
          <p className="asset-label">Khung Intro:</p>
          <p style={{ color: config.has_frame_intro ? 'var(--success)' : 'var(--danger)', fontSize: '0.85rem' }}>
            {config.has_frame_intro ? `✅ Có file (${config.frame_intro_name})` : '❌ Chưa có / Đã tắt'}
          </p>
          <div className="asset-controls">
            <select className="form-select" style={{ flex: 1, padding: '0.5rem' }}>
              <option>-- Chọn từ thư viện --</option>
              {library.frames.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
            <button className="btn btn-primary" style={{ padding: '0.5rem 0.75rem' }}>
              <Upload size={16} />
            </button>
            <button className="btn btn-danger" style={{ padding: '0.5rem 0.75rem' }}>
              <Trash2 size={16} />
            </button>
          </div>
        </div>

        <div className="asset-section">
          <p className="asset-label">Khung Content:</p>
          <p style={{ color: config.has_frame_content ? 'var(--success)' : 'var(--danger)', fontSize: '0.85rem' }}>
            {config.has_frame_content ? `✅ Có file (${config.frame_content_name})` : '❌ Chưa có / Đã tắt'}
          </p>
          <div className="asset-controls">
            <select className="form-select" style={{ flex: 1, padding: '0.5rem' }}>
              <option>-- Chọn từ thư viện --</option>
              {library.frames.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
            <button className="btn btn-primary" style={{ padding: '0.5rem 0.75rem' }}>
              <Upload size={16} />
            </button>
            <button className="btn btn-danger" style={{ padding: '0.5rem 0.75rem' }}>
              <Trash2 size={16} />
            </button>
          </div>
        </div>

        <div className="asset-section">
          <p className="asset-label">Logo:</p>
          <p style={{ color: config.has_logo ? 'var(--success)' : 'var(--danger)', fontSize: '0.85rem' }}>
            {config.has_logo ? `✅ Có file (${config.logo_name})` : '❌ Chưa có / Đã tắt'}
          </p>
          <div className="asset-controls">
            <select className="form-select" style={{ flex: 1, padding: '0.5rem' }}>
              <option>-- Chọn từ thư viện --</option>
              {library.logos.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
            <button className="btn btn-primary" style={{ padding: '0.5rem 0.75rem' }}>
              <Upload size={16} />
            </button>
            <button className="btn btn-danger" style={{ padding: '0.5rem 0.75rem' }}>
              <Trash2 size={16} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

interface ArticlePromptTabProps {
  promptContent: string;
  setPromptContent: (value: string) => void;
  onSavePrompt: () => void;
}

export function ArticlePromptTab({
  promptContent,
  setPromptContent,
  onSavePrompt,
}: ArticlePromptTabProps) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h3>🧠 Chỉnh sửa Prompt Bài Báo</h3>
        <button className="btn btn-success" onClick={onSavePrompt}>
          <Save size={18} /> Lưu Prompt
        </button>
      </div>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '1rem', fontSize: '0.85rem' }}>
        Nội dung này sẽ được gửi kèm bài báo cho ChatGPT để phân tích hình ảnh và bóc tách kịch bản.
      </p>
      <textarea
        className="form-input"
        style={{
          width: '100%',
          minHeight: '500px',
          fontFamily: 'monospace',
          fontSize: '0.82rem',
          lineHeight: '1.6',
          padding: '1rem',
          resize: 'vertical',
        }}
        value={promptContent}
        onChange={(e) => setPromptContent(e.target.value)}
        placeholder="Đang tải prompt..."
      />
    </div>
  );
}
