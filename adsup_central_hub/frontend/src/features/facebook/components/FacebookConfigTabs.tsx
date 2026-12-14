import { Link } from 'react-router-dom';
import { Save, Sliders } from 'lucide-react';
import TitlePositionEditor from '../../../components/editors/TitlePositionEditor';
import EditModePreviewStudio from '../../../components/editors/EditModePreviewStudio';
import { buildResolvedModeSpec, type EditModeId } from '../../../components/editors/editModesCatalog';

interface FacebookContentTabProps {
  selectedChannel: string;
  uniqueChannels: string[];
  channelProfile: Record<string, string>;
  onChannelSelect: (channel: string) => void;
  onProfileUpdate: (key: string, value: string) => void;
  onSaveProfile: () => void;
}

export function FacebookContentTab({
  selectedChannel,
  uniqueChannels,
  channelProfile,
  onChannelSelect,
  onProfileUpdate,
  onSaveProfile,
}: FacebookContentTabProps) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h3>Chỉ đạo nội dung Facebook theo kênh đích</h3>
        <button className="btn btn-success" onClick={onSaveProfile} disabled={!selectedChannel}>
          <Save size={18} /> Lưu chỉ đạo
        </button>
      </div>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '1rem', fontSize: '0.85rem' }}>
        Bộ chỉ đạo này dùng chung với kho chỉ đạo của Tool TikTok theo ID kênh đích. Với Facebook hiện tại, các link tổng hợp sẽ mặc định dùng kênh Adsup News: Adsupnews.
      </p>
      <div className="form-group" style={{ marginBottom: '1rem' }}>
        <label className="form-label">Chọn ID kênh đích:</label>
        <select className="form-select" value={selectedChannel} onChange={(e) => onChannelSelect(e.target.value)}>
          <option value="">-- Chọn kênh --</option>
          {uniqueChannels.map((ch) => (
            <option key={ch} value={ch}>
              {ch}
            </option>
          ))}
        </select>
      </div>
      {selectedChannel && (
        <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))' }}>
          <div className="form-group">
            <label className="form-label">Tên/định vị kênh:</label>
            <input className="form-input" value={channelProfile.channel_name} onChange={(e) => onProfileUpdate('channel_name', e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label">Chủ đề chính:</label>
            <input className="form-input" value={channelProfile.topic} onChange={(e) => onProfileUpdate('topic', e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label">Mục tiêu chính:</label>
            <select className="form-select" value={channelProfile.primary_goal} onChange={(e) => onProfileUpdate('primary_goal', e.target.value)}>
              <option value="view">Tăng view</option>
              <option value="follow">Tăng follow</option>
              <option value="comment">Kéo bình luận</option>
              <option value="share">Kéo chia sẻ</option>
              <option value="lead">Kéo inbox/lead</option>
              <option value="traffic">Kéo traffic</option>
            </select>
          </div>
          <div className="form-group">
            <label className="form-label">Độ dài video:</label>
            <select className="form-select" value={channelProfile.video_length} onChange={(e) => onProfileUpdate('video_length', e.target.value)}>
              <option value="38-42s">38-42s (khoảng 40s)</option>
              <option value="30-45s">30-45s</option>
              <option value="45-60s">45-60s</option>
              <option value="60-90s">60-90s</option>
              <option value="90-120s">90-120s</option>
            </select>
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Tệp người xem:</label>
            <textarea className="form-input" style={{ minHeight: '80px' }} value={channelProfile.audience} onChange={(e) => onProfileUpdate('audience', e.target.value)} />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Lời hứa nội dung:</label>
            <textarea className="form-input" style={{ minHeight: '80px' }} value={channelProfile.content_promise} onChange={(e) => onProfileUpdate('content_promise', e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label">Giọng văn/phong cách:</label>
            <input className="form-input" value={channelProfile.tone_style} onChange={(e) => onProfileUpdate('tone_style', e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label">Format lặp lại:</label>
            <input className="form-input" value={channelProfile.format_style} onChange={(e) => onProfileUpdate('format_style', e.target.value)} />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Kiểu hook phù hợp:</label>
            <textarea className="form-input" style={{ minHeight: '80px' }} value={channelProfile.hook_style} onChange={(e) => onProfileUpdate('hook_style', e.target.value)} />
          </div>
          <div className="form-group">
            <label className="form-label">Ưu tiên chọn nguồn/video:</label>
            <input className="form-input" value={channelProfile.source_preference} onChange={(e) => onProfileUpdate('source_preference', e.target.value)} placeholder="VD: ưu tiên video có conflict, cảm xúc mạnh, hành động rõ" />
          </div>
          <div className="form-group">
            <label className="form-label">Cách kéo bình luận:</label>
            <input className="form-input" value={channelProfile.comment_strategy} onChange={(e) => onProfileUpdate('comment_strategy', e.target.value)} placeholder="VD: kết bằng câu hỏi chọn phe hoặc hỏi trải nghiệm cá nhân" />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Điều cần tránh:</label>
            <textarea className="form-input" style={{ minHeight: '80px' }} value={channelProfile.avoid} onChange={(e) => onProfileUpdate('avoid', e.target.value)} />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Ví dụ từng hiệu quả:</label>
            <textarea className="form-input" style={{ minHeight: '100px' }} value={channelProfile.winning_examples} onChange={(e) => onProfileUpdate('winning_examples', e.target.value)} />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Chỉ đạo tùy biến thêm:</label>
            <textarea className="form-input" style={{ minHeight: '110px' }} value={channelProfile.custom_instruction} onChange={(e) => onProfileUpdate('custom_instruction', e.target.value)} placeholder="Quy tắc riêng: từ cấm dùng, cách xưng hô, cấu trúc câu, tiêu chuẩn chọn video..." />
          </div>
        </div>
      )}
    </div>
  );
}

interface FacebookDisplayTabProps {
  selectedChannel: string;
  uniqueChannels: string[];
  channelConfig: any;
  onChannelSelect: (channel: string) => void;
  onSaveProfile: () => void;
  onConfigField: (key: string, value: string | number) => void;
  onTitleEditorChange: (updates: Record<string, number | string>, mode: 'intro' | 'content') => void;
}

export function FacebookDisplayTab({
  selectedChannel,
  uniqueChannels,
  channelConfig,
  onChannelSelect,
  onSaveProfile,
  onConfigField,
  onTitleEditorChange,
}: FacebookDisplayTabProps) {
  const rawTitleWidth = Number(channelConfig.text_w ?? 0.75);
  const facebookTitleWidth = Number.isFinite(rawTitleWidth)
    ? Math.max(0.25, Math.min(0.98, rawTitleWidth))
    : 0.75;
  const rawIntroY = Number(channelConfig.text_y1 ?? 0.73);
  const facebookIntroY = Number.isFinite(rawIntroY)
    ? Math.max(0, Math.min(0.92, rawIntroY))
    : 0.73;
  const rawContentY = Number(channelConfig.text_y_content ?? 0);
  const facebookContentY =
    Number.isFinite(rawContentY) && rawContentY > 0
      ? Math.max(0, Math.min(0.92, rawContentY))
      : Math.min(0.92, facebookIntroY + 220 / 1920);
  const rawTitleX = Number(channelConfig.text_x ?? 0);
  const facebookTitleXOffset = Number.isFinite(rawTitleX) ? rawTitleX : 0;
  const rawTitleSize = Number(channelConfig.text_size ?? 50);
  const facebookTitleSize = Number.isFinite(rawTitleSize) ? rawTitleSize : 50;
  const fbCustomIds = Array.isArray(channelConfig.custom_edit_modes)
    ? channelConfig.custom_edit_modes.map((m: any) => String(m?.id || ''))
    : [];
  const savedFbMode = String(channelConfig.default_edit_mode || '');
  const activeFbMode = (
    [
      'full_ai_voiceover',
      'hook_then_original',
      'intro_frame_body_clean_ai_voice',
      'edit_title_script',
      ...fbCustomIds,
    ].includes(savedFbMode)
      ? savedFbMode
      : 'full_ai_voiceover'
  ) as EditModeId;
  const activeFbSpec = buildResolvedModeSpec(
    activeFbMode,
    channelConfig.edit_mode_overrides,
    channelConfig.custom_edit_modes,
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.1rem' }}>
      <div className="channel-select-bar" style={{ flexWrap: 'wrap', gap: '0.65rem' }}>
        <label>🎯 Chọn kênh:</label>
        <select className="form-select" value={selectedChannel} onChange={(e) => onChannelSelect(e.target.value)}>
          <option value="">-- Chọn kênh --</option>
          {uniqueChannels.map((ch) => (
            <option key={ch} value={ch}>
              {ch}
            </option>
          ))}
        </select>
        <button className="btn btn-success" onClick={onSaveProfile} disabled={!selectedChannel}>
          <Save size={18} /> Lưu Cấu Hình
        </button>
        <Link
          to="/edit-studio"
          className="btn btn-ghost"
          style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
        >
          <Sliders size={15} /> Studio tất cả dạng Edit
        </Link>
      </div>

      {!selectedChannel ? (
        <div className="card">
          <p style={{ color: 'var(--text-secondary)', margin: 0 }}>
            👆 Hãy chọn kênh để xem trực quan các dạng edit và căn chỉnh chữ trên video Facebook.
          </p>
        </div>
      ) : (
        <>
          <EditModePreviewStudio
            selectedMode={activeFbMode}
            onSelectMode={(next) => onConfigField('default_edit_mode', next)}
            channelId={selectedChannel}
            config={channelConfig}
            modeOverrides={channelConfig.edit_mode_overrides}
            customModes={channelConfig.custom_edit_modes}
            allowedModes={[
              'full_ai_voiceover',
              'hook_then_original',
              'intro_frame_body_clean_ai_voice',
              'edit_title_script',
            ]}
            compact
            savedDefaultMode={String(channelConfig.default_edit_mode || '')}
          />

          <div className="visual-editors-grid">
            <TitlePositionEditor
              channelId={selectedChannel}
              label="🎬 Frame Title — Căn text Tiêu đề (Mở đầu)"
              frameUrl={`/api/article/channel-image/${encodeURIComponent(selectedChannel)}/frame_intro.png`}
              sampleText="Tiêu đề Facebook mẫu nhiều dòng để căn chỉnh đẹp"
              yStart={facebookIntroY}
              yEnd={Number(channelConfig.text_y2 || facebookIntroY + 0.14)}
              xOffset={facebookTitleXOffset}
              boxWidth={facebookTitleWidth}
              fontSize={facebookTitleSize}
              color={String(channelConfig.text_color || '#ffffff')}
              strokeWidth={Number(channelConfig.text_stroke ?? 0)}
              strokeColor={String(channelConfig.text_stroke_color || '#000000')}
              textAlign={(channelConfig.text_align as 'left' | 'center' | 'right') || 'center'}
              fontFilename={String(channelConfig.text_font || 'RobotoCondensed-Bold.ttf')}
              onChange={(updates) => onTitleEditorChange(updates, 'intro')}
            />

            {activeFbSpec.body.hasFrame ? (
              <TitlePositionEditor
                channelId={selectedChannel}
                label="📝 Frame Content — Căn text Tiêu đề (Nội dung)"
                frameUrl={`/api/article/channel-image/${encodeURIComponent(selectedChannel)}/frame_content.png`}
                sampleText="Tiêu đề Facebook mẫu hiển thị ở phần nội dung"
                yStart={facebookContentY}
                xOffset={facebookTitleXOffset}
                boxWidth={facebookTitleWidth}
                fontSize={facebookTitleSize}
                color={String(channelConfig.text_color || '#ffffff')}
                strokeWidth={Number(channelConfig.text_stroke ?? 0)}
                strokeColor={String(channelConfig.text_stroke_color || '#000000')}
                textAlign={(channelConfig.text_align as 'left' | 'center' | 'right') || 'center'}
                fontFilename={String(channelConfig.text_font || 'RobotoCondensed-Bold.ttf')}
                extraHeaderAction={
                  rawContentY > 0 ? (
                    <button
                      type="button"
                      onClick={() => onConfigField('text_y_content', 0)}
                      title="Đặt lại vị trí Y Frame Content về tự động (thấp hơn Frame Title)"
                      style={{
                        padding: '3px 8px',
                        borderRadius: '6px',
                        fontSize: '11px',
                        fontWeight: 600,
                        border: '1px solid #cbd5e1',
                        background: '#ffffff',
                        color: '#334155',
                        cursor: 'pointer',
                      }}
                    >
                      ↺ Tự động Y
                    </button>
                  ) : null
                }
                onChange={(updates) => onTitleEditorChange(updates, 'content')}
              />
            ) : (
              <div
                className="card"
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'center',
                  gap: '0.6rem',
                  background: '#f8fafc',
                  border: '1px dashed #cbd5e1',
                }}
              >
                <strong style={{ color: '#0f172a' }}>
                  Phần Thân Video ở dạng "{activeFbSpec.shortName}" không dùng Frame Content
                </strong>
                <p style={{ margin: 0, fontSize: '0.86rem', color: '#475569', lineHeight: 1.5 }}>
                  {activeFbSpec.body.description}. Bạn chỉ cần căn chỉnh chữ ở khung <strong>Frame Title (Mở đầu)</strong> bên cạnh rồi bấm <strong>Lưu Cấu Hình</strong>.
                </p>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

interface FacebookPromptTabProps {
  promptContent: string;
  setPromptContent: (value: string) => void;
  onSavePrompt: () => void;
}

export function FacebookPromptTab({
  promptContent,
  setPromptContent,
  onSavePrompt,
}: FacebookPromptTabProps) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h3>Chỉnh sửa Prompt Kịch Bản Facebook</h3>
        <button className="btn btn-primary" onClick={onSavePrompt}>
          <Save size={18} /> Lưu Prompt
        </button>
      </div>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '1rem' }}>
        Nội dung này sẽ được gửi kèm bài đăng cho ChatGPT để phân tích kịch bản. Lưu ý: Không thay đổi cấu trúc trả về bắt buộc nếu có định nghĩa JSON.
      </p>
      <textarea
        className="form-input"
        style={{ width: '100%', minHeight: '520px', fontFamily: 'monospace', fontSize: '14px', lineHeight: '1.5', padding: '1rem' }}
        value={promptContent}
        onChange={(e) => setPromptContent(e.target.value)}
        placeholder="Đang tải prompt..."
      />
    </div>
  );
}

interface FacebookVoiceTabProps {
  voiceConfig: Record<string, string>;
  onChangeVoice: (field: string, value: string) => void;
  onSaveVoice: () => void;
}

export function FacebookVoiceTab({
  voiceConfig,
  onChangeVoice,
  onSaveVoice,
}: FacebookVoiceTabProps) {
  return (
    <div className="card">
      <h3>Cài đặt Voice ID mặc định (Toàn cục)</h3>
      <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', marginTop: '1.5rem', gap: '1rem' }}>
        <div className="form-group">
          <label className="form-label">Tích cực:</label>
          <input className="form-input" value={voiceConfig['Tích cực'] || ''} onChange={(e) => onChangeVoice('Tích cực', e.target.value)} />
        </div>
        <div className="form-group">
          <label className="form-label">Trung tính:</label>
          <input className="form-input" value={voiceConfig['Trung tính'] || ''} onChange={(e) => onChangeVoice('Trung tính', e.target.value)} />
        </div>
        <div className="form-group">
          <label className="form-label">Cảnh báo:</label>
          <input className="form-input" value={voiceConfig['Cảnh báo'] || ''} onChange={(e) => onChangeVoice('Cảnh báo', e.target.value)} />
        </div>
        <div className="form-group">
          <label className="form-label">Đồng cảm:</label>
          <input className="form-input" value={voiceConfig['Đồng cảm'] || ''} onChange={(e) => onChangeVoice('Đồng cảm', e.target.value)} />
        </div>
      </div>
      <button
        className="btn btn-primary"
        style={{ background: 'var(--success)', marginTop: '1.5rem', width: '100%', justifyContent: 'center' }}
        onClick={onSaveVoice}
      >
        <Save size={18} /> Lưu Cấu Hình Voice
      </button>
    </div>
  );
}
