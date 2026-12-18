import { Save, Trash2 } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';

import { articleApi } from '../../../api/articleApi';
import TitlePositionEditor from '../../../components/editors/TitlePositionEditor';
import EditModePreviewStudio from '../../../components/editors/EditModePreviewStudio';
import {
  mapTikTokEditModeToCatalogId,
  type CustomEditModeRecord,
  type EditModeId,
  type EditModeOverrides,
} from '../../../components/editors/editModesCatalog';
import {
  DEFAULT_CONTENT_TEXT_SETTINGS,
  DEFAULT_TITLE_TEXT_SETTINGS,
} from '../contentProfiles';
import type { TikTokController } from '../useTikTokController';

type Props = { controller: TikTokController };

function channelLabel(url: string) {
  const match = String(url || '').match(/@([^/?]+)/);
  return match ? `@${match[1]}` : url || 'Kênh chưa đặt tên';
}

export default function TikTokChannelsTab({ controller }: Props) {
  const [selectedChannelIndex, setSelectedChannelIndex] = useState(0);
  const [activeFrameTab, setActiveFrameTab] = useState<'intro' | 'content'>('intro');
  const [sourceNameDraft, setSourceNameDraft] = useState('');
  const [sourceNameSaveState, setSourceNameSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [sourceNameError, setSourceNameError] = useState('');
  const [studioOverrides, setStudioOverrides] = useState<Record<string, EditModeOverrides>>({});
  const [studioCustomModes, setStudioCustomModes] = useState<CustomEditModeRecord[]>([]);
  const account = useMemo(
    () => controller.accounts.find((item) => item.tiktok_id === controller.selectedAccountId),
    [controller.accounts, controller.selectedAccountId],
  );
  const channels = account?.channels || [];
  const channel = channels[selectedChannelIndex];

  useEffect(() => {
    setSelectedChannelIndex(0);
    if (!controller.selectedAccountId) {
      setStudioOverrides({});
      setStudioCustomModes([]);
      return;
    }
    let active = true;
    articleApi
      .getConfig(controller.selectedAccountId)
      .then((cfg) => {
        if (!active || !cfg) return;
        setStudioOverrides(
          cfg.edit_mode_overrides && typeof cfg.edit_mode_overrides === 'object'
            ? cfg.edit_mode_overrides
            : {},
        );
        setStudioCustomModes(Array.isArray(cfg.custom_edit_modes) ? cfg.custom_edit_modes : []);
      })
      .catch(() => {
        if (!active) return;
        setStudioOverrides({});
        setStudioCustomModes([]);
      });
    return () => {
      active = false;
    };
  }, [controller.selectedAccountId]);
  useEffect(() => {
    if (selectedChannelIndex >= channels.length) setSelectedChannelIndex(Math.max(0, channels.length - 1));
  }, [channels.length, selectedChannelIndex]);
  useEffect(() => {
    setSourceNameDraft(String(channel?.source_name || ''));
    setSourceNameSaveState('idle');
    setSourceNameError('');
  }, [controller.selectedAccountId, selectedChannelIndex, channel?.source_name, channel?.url]);

  const saveSourceName = async () => {
    setSourceNameSaveState('saving');
    setSourceNameError('');
    try {
      const savedName = await controller.handleUpdateChannelSourceName(selectedChannelIndex, sourceNameDraft);
      setSourceNameDraft(savedName);
      setSourceNameSaveState('saved');
    } catch (error) {
      setSourceNameSaveState('error');
      setSourceNameError(error instanceof Error ? error.message : 'Không lưu được tên nguồn.');
    }
  };

  const titleSettings = {
    ...DEFAULT_TITLE_TEXT_SETTINGS,
    ...(channel?.render_settings?.text_overlay_settings || {}),
  };

  const contentSettings = {
    ...DEFAULT_CONTENT_TEXT_SETTINGS,
    ...(channel?.render_settings?.text_content_settings || {}),
  };

  const contentFrameFilename = channel?.render_settings?.assets?.content_frame_filename ?? '';
  const contentFallbackUrl = controller.selectedAccountId
    ? `/api/article/channel-image/${encodeURIComponent(controller.selectedAccountId)}/frame_content.png`
    : '';

  return (
    <section className="tiktok-tab-panel" aria-label="Quản lý kênh nguồn TikTok">
      <article className="tiktok-card">
        <div className="tiktok-card__header"><div><h3>Chọn tài khoản đích và kênh nguồn</h3><p>Mỗi tài khoản có danh sách nguồn và bố cục title riêng.</p></div></div>
        <div className="channel-create-grid">
          <label><span>Tài khoản TikTok đích</span><select className="tiktok-select" value={controller.selectedAccountId} onChange={(event) => controller.setSelectedAccountId(event.target.value)}><option value="">Chọn tài khoản</option>{controller.accounts.map((item) => <option value={item.tiktok_id} key={item.tiktok_id}>{item.tiktok_id}</option>)}</select></label>
          <label><span>Tên nguồn</span><input className="tiktok-input" value={controller.newChannel.source_name} onChange={(event) => controller.setNewChannel({ ...controller.newChannel, source_name: event.target.value })} placeholder="VD: Tin nhanh 3 phút" /></label>
          <label className="channel-url-field"><span>URL kênh nguồn</span><input className="tiktok-input" value={controller.newChannel.url} onChange={(event) => controller.setNewChannel({ ...controller.newChannel, url: event.target.value })} placeholder="https://tiktok.com/@..." /></label>
          <label><span>Limit</span><input className="tiktok-input" type="number" min="1" value={controller.newChannel.limit} onChange={(event) => controller.setNewChannel({ ...controller.newChannel, limit: Number.parseInt(event.target.value) || 0 })} /></label>
          <button className="tiktok-btn tiktok-btn--primary" type="button" onClick={controller.handleAddChannel} disabled={!controller.selectedAccountId}>Thêm kênh</button>
        </div>
      </article>

      {!controller.selectedAccountId ? (
        <div className="tiktok-empty-state"><strong>Chưa chọn tài khoản</strong><span>Chọn một tài khoản TikTok để xem và chỉnh các kênh nguồn.</span></div>
      ) : (
        <div className="channel-workspace">
          <aside className="tiktok-card channel-list" aria-label={`Kênh của ${controller.selectedAccountId}`}>
            <div className="tiktok-card__header"><div><h3>Kênh của {controller.selectedAccountId}</h3><p>{channels.length} nguồn</p></div></div>
            <div className="channel-list__items">
              {channels.map((item: any, index: number) => (
                <button className={`channel-list-item ${selectedChannelIndex === index ? 'is-active' : ''}`} type="button" key={`${item.url}-${index}`} onClick={() => setSelectedChannelIndex(index)}>
                  <strong>{String(item.source_name || '').trim() || channelLabel(item.url)}</strong>
                  <span>{channelLabel(item.url)} · Limit: {item.limit} video</span>
                  {!String(item.source_name || '').trim() && <em className="source-name-missing-badge">Thiếu tên nguồn</em>}
                </button>
              ))}
              {!channels.length && <span className="tiktok-empty-inline">Tài khoản chưa có kênh nguồn.</span>}
            </div>
          </aside>

          {channel && (
            <article className="tiktok-card channel-editor">
              <div className="tiktok-card__header channel-editor__header">
                <div><h3>Chỉnh dạng Edit & bố cục Frame Intro / Frame Content</h3><p>{channelLabel(channel.url)}</p></div>
                <button className="icon-action is-danger" type="button" onClick={() => controller.handleDeleteChannel(selectedChannelIndex)} aria-label="Xóa kênh đang chọn"><Trash2 size={17} /></button>
              </div>

              <div className={`source-name-editor ${String(channel.source_name || '').trim() ? '' : 'is-missing'}`}>
                <div className="source-name-editor__copy">
                  <strong>Tên nguồn hiển thị trên video</strong>
                  <span>
                    {String(channel.source_name || '').trim()
                      ? 'Tên này sẽ được dùng cho dòng “Nguồn: …”.'
                      : 'Nguồn này chưa có source_name. Hãy nhập tên đúng của kênh TikTok.'}
                  </span>
                </div>
                <div className="source-name-editor__controls">
                  <input
                    className="tiktok-input"
                    value={sourceNameDraft}
                    onChange={(event) => {
                      setSourceNameDraft(event.target.value);
                      setSourceNameSaveState('idle');
                      setSourceNameError('');
                    }}
                    placeholder={`Tên của ${channelLabel(channel.url)}`}
                    aria-label={`Tên nguồn cho ${channelLabel(channel.url)}`}
                  />
                  <button
                    className="tiktok-btn tiktok-btn--primary"
                    type="button"
                    disabled={!sourceNameDraft.trim() || sourceNameSaveState === 'saving'}
                    onClick={() => void saveSourceName()}
                  >
                    {sourceNameSaveState === 'saving' ? 'Đang lưu...' : 'Lưu tên nguồn'}
                  </button>
                </div>
                {sourceNameSaveState === 'saved' && <span className="source-name-editor__success" role="status">Đã lưu source_name.</span>}
                {sourceNameSaveState === 'error' && <span className="source-name-editor__error" role="alert">{sourceNameError}</span>}
              </div>

              <div style={{ marginBottom: 16 }}>
                <EditModePreviewStudio
                  selectedMode={mapTikTokEditModeToCatalogId(channel.render_settings?.edit_mode)}
                  onSelectMode={(modeId: EditModeId) => {
                    const nextTikTokMode =
                      modeId === 'hook_then_original'
                        ? 'Frame Intro + Gốc (Giống FB)'
                        : 'Có Frame Full (Tiktok)';
                    controller.handleChannelEditMode(selectedChannelIndex, nextTikTokMode);
                    if (modeId === 'hook_then_original') {
                      setActiveFrameTab('intro');
                    }
                  }}
                  channelId={controller.selectedAccountId}
                  introFrameUrlOverride={
                    channel.render_settings?.assets?.title_frame_filename
                      ? `/api/tiktok/frame-image/${encodeURIComponent(channel.render_settings.assets.title_frame_filename)}`
                      : undefined
                  }
                  contentFrameUrlOverride={
                    contentFrameFilename
                      ? `/api/tiktok/frame-image/${encodeURIComponent(contentFrameFilename)}`
                      : contentFallbackUrl || undefined
                  }
                  config={{
                    text_y1: Number(titleSettings.box_y_start),
                    text_y_content: Number(contentSettings.box_y_start),
                    text_w: Number(titleSettings.box_width_percentage),
                    text_size: Number(titleSettings.font_size),
                    text_color: String(titleSettings.text_color || '#ffffff'),
                    text_align: (titleSettings.text_align as 'left' | 'center' | 'right') || 'left',
                  }}
                  allowedModes={['full_ai_voiceover', 'hook_then_original']}
                  modeOverrides={studioOverrides}
                  customModes={studioCustomModes}
                  compact
                  savedDefaultMode={mapTikTokEditModeToCatalogId(channel.render_settings?.edit_mode)}
                />
              </div>

              <div
                style={{
                  display: 'flex',
                  gap: 8,
                  marginBottom: 14,
                  flexWrap: 'wrap',
                }}
              >
                <button
                  type="button"
                  onClick={() => setActiveFrameTab('intro')}
                  style={{
                    flex: '1 1 200px',
                    padding: '10px 14px',
                    borderRadius: 10,
                    fontSize: 13,
                    fontWeight: 700,
                    cursor: 'pointer',
                    border: activeFrameTab === 'intro' ? '1.5px solid #4f46e5' : '1px solid #cbd5e1',
                    background: activeFrameTab === 'intro' ? '#eef2ff' : '#ffffff',
                    color: activeFrameTab === 'intro' ? '#3730a3' : '#475569',
                  }}
                >
                  🎬 Frame Intro — Tiêu đề mở đầu
                </button>
                <button
                  type="button"
                  onClick={() => setActiveFrameTab('content')}
                  style={{
                    flex: '1 1 200px',
                    padding: '10px 14px',
                    borderRadius: 10,
                    fontSize: 13,
                    fontWeight: 700,
                    cursor: 'pointer',
                    border: activeFrameTab === 'content' ? '1.5px solid #059669' : '1px solid #cbd5e1',
                    background: activeFrameTab === 'content' ? '#ecfdf5' : '#ffffff',
                    color: activeFrameTab === 'content' ? '#047857' : '#475569',
                  }}
                >
                  🎞️ Frame Content — Nội dung chính
                </button>
              </div>

              {activeFrameTab === 'intro' ? (
                <TitlePositionEditor
                  key={`intro-${controller.selectedAccountId}-${selectedChannelIndex}`}
                  channelId={controller.selectedAccountId}
                  label={`🎬 Frame Intro — Căn text Tiêu đề (${channelLabel(channel.url)})`}
                  frameFilename={channel.render_settings?.assets?.title_frame_filename ?? ''}
                  yStart={Number(titleSettings.box_y_start)}
                  yEnd={titleSettings.box_y_end !== undefined ? Number(titleSettings.box_y_end) : undefined}
                  xOffset={Number(titleSettings.box_x_offset)}
                  boxWidth={Number(titleSettings.box_width_percentage)}
                  fontSize={Number(titleSettings.font_size)}
                  color={String(titleSettings.text_color || '#ffffff')}
                  strokeWidth={Number(titleSettings.stroke_width ?? 2)}
                  strokeColor={String(titleSettings.stroke_color || '#000000')}
                  textAlign={(titleSettings.text_align as 'left' | 'center' | 'right') || 'left'}
                  fontFilename={String(titleSettings.font_filename || 'RobotoCondensed-Bold.ttf')}
                  onChange={(updates) => controller.handleChannelTitleSettings(selectedChannelIndex, updates)}
                />
              ) : (
                <TitlePositionEditor
                  key={`content-${controller.selectedAccountId}-${selectedChannelIndex}`}
                  channelId={controller.selectedAccountId}
                  label={`🎞️ Frame Content — Căn text Nội dung (${channelLabel(channel.url)})`}
                  frameFilename={contentFrameFilename}
                  frameUrl={contentFrameFilename ? '' : contentFallbackUrl}
                  sampleText="Tiêu đề gắn cố định trên Frame Content trong suốt phần nội dung"
                  yStart={Number(contentSettings.box_y_start)}
                  yEnd={contentSettings.box_y_end !== undefined ? Number(contentSettings.box_y_end) : undefined}
                  xOffset={Number(contentSettings.box_x_offset ?? 0)}
                  boxWidth={Number(contentSettings.box_width_percentage)}
                  fontSize={Number(contentSettings.font_size)}
                  color={String(contentSettings.text_color || '#ffffff')}
                  strokeWidth={Number(contentSettings.stroke_width ?? 0)}
                  strokeColor={String(contentSettings.stroke_color || '#000000')}
                  textAlign={(contentSettings.text_align as 'left' | 'center' | 'right') || 'left'}
                  fontFilename={String(contentSettings.font_filename || 'Inter_18pt-Bold.ttf')}
                  onChange={(updates) => controller.handleChannelContentSettings(selectedChannelIndex, updates)}
                />
              )}

              <div className="subtitle-lock">
                <div><strong>Subtitle karaoke nguồn TikTok</strong><span>Đang khóa tắt. Video vẫn có title và lời đọc.</span></div>
                <span className="lock-badge">Đang tắt</span>
              </div>

              <div className="channel-editor__actions">
                <button className="tiktok-btn tiktok-btn--outline" type="button" onClick={() => controller.handleApplyTitleToAllChannels(selectedChannelIndex)}>Áp dụng Intro & Content cho tất cả nguồn</button>
                <button className="tiktok-btn tiktok-btn--primary" type="button" onClick={() => controller.handleSaveChannelRenderSettings(selectedChannelIndex)}><Save size={16} /> Lưu bố cục</button>
              </div>
            </article>
          )}
        </div>
      )}
    </section>
  );
}
