import { Save, Trash2 } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';

import TitlePositionEditor from '../../../components/editors/TitlePositionEditor';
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
  const account = useMemo(
    () => controller.accounts.find((item) => item.tiktok_id === controller.selectedAccountId),
    [controller.accounts, controller.selectedAccountId],
  );
  const channels = account?.channels || [];
  const channel = channels[selectedChannelIndex];

  useEffect(() => setSelectedChannelIndex(0), [controller.selectedAccountId]);
  useEffect(() => {
    if (selectedChannelIndex >= channels.length) setSelectedChannelIndex(Math.max(0, channels.length - 1));
  }, [channels.length, selectedChannelIndex]);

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
                  <strong>{channelLabel(item.url)}</strong><span>Limit: {item.limit} video</span>
                </button>
              ))}
              {!channels.length && <span className="tiktok-empty-inline">Tài khoản chưa có kênh nguồn.</span>}
            </div>
          </aside>

          {channel && (
            <article className="tiktok-card channel-editor">
              <div className="tiktok-card__header channel-editor__header">
                <div><h3>Chỉnh bố cục Frame Intro & Frame Content</h3><p>{channelLabel(channel.url)}</p></div>
                <button className="icon-action is-danger" type="button" onClick={() => controller.handleDeleteChannel(selectedChannelIndex)} aria-label="Xóa kênh đang chọn"><Trash2 size={17} /></button>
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
