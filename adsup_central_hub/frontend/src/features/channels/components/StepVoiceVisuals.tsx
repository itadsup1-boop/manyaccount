import { Image as ImageIcon, Mic, Type, Upload } from 'lucide-react';
import type { ChannelRegisterController } from '../useChannelRegisterController';

type Props = { controller: ChannelRegisterController };

const TONES: Array<keyof ChannelRegisterController['voice']> = [
  'Trung tính',
  'Tích cực',
  'Cảnh báo',
  'Đồng cảm',
];

export default function StepVoiceVisuals({ controller }: Props) {
  const {
    voice,
    setVoice,
    applySingleVoiceToAll,
    visual,
    setVisual,
    uploads,
    handleImageFileChange,
    options,
  } = controller;

  return (
    <div className="ch-step-grid">
      {/* Section A: TTS Voice */}
      <article className="ch-card">
        <div className="ch-card__header">
          <div>
            <h3><Mic size={18} /> 2.1 Cấu hình Giọng đọc (TTS Voice theo 4 cảm xúc)</h3>
            <p>Lưu vào <code>voice_config.json</code> và áp dụng đồng bộ cho mọi nguồn dùng giọng đọc AI.</p>
          </div>
          <button
            type="button"
            className="ch-btn ch-btn--outline"
            onClick={() => applySingleVoiceToAll(voice['Trung tính'])}
          >
            Áp Voice "Trung tính" cho cả 4 tone
          </button>
        </div>

        <div className="ch-form-grid ch-form-grid--3">
          {TONES.map((tone) => (
            <label key={tone} className="ch-field">
              <span>Voice ID — {tone}</span>
              <input
                className="ch-input"
                value={voice[tone]}
                onChange={(e) => setVoice({ ...voice, [tone]: e.target.value })}
                placeholder="UUID giọng đọc TTS"
              />
            </label>
          ))}

          <label className="ch-field">
            <span>Tốc độ đọc (Voice Speed)</span>
            <input
              className="ch-input"
              type="number"
              step="0.01"
              min="0.8"
              max="1.4"
              value={visual.voice_speed}
              onChange={(e) => setVisual({ ...visual, voice_speed: Number(e.target.value) || 1.03 })}
            />
            <small className="ch-hint">Mặc định bản tin chuẩn: 1.03</small>
          </label>
        </div>
      </article>

      {/* Section B: Frames & Logo */}
      <article className="ch-card">
        <div className="ch-card__header">
          <div>
            <h3><ImageIcon size={18} /> 2.2 Khung hình (Frame Intro / Content) & Logo kênh</h3>
            <p>
              Có thể tải trực tiếp file PNG mới hoặc chọn sẵn từ thư viện <code>assets/frame/</code>.
              Hệ thống tự sao chép đồng bộ sang cả thư mục kênh và thư viện dùng chung cho TikTok / Facebook / Bài Báo.
            </p>
          </div>
        </div>

        <div className="ch-media-grid">
          {/* Frame Intro */}
          <div className="ch-media-box">
            <div className="ch-media-box__head">
              <strong>Frame Intro (Tiêu đề đầu)</strong>
            </div>
            <label className="ch-field">
              <span>Chọn từ thư viện có sẵn</span>
              <select
                className="ch-input"
                value={visual.frame_intro_name}
                onChange={(e) => setVisual({ ...visual, frame_intro_name: e.target.value })}
              >
                <option value="">-- Không chọn / Dùng mẫu --</option>
                {(options?.available_frames || []).map((f) => (
                  <option key={f} value={f}>{f}</option>
                ))}
              </select>
            </label>
            <label className="ch-upload-btn">
              <Upload size={15} />
              <span>{uploads.frame_intro_base64 ? 'Đã chọn ảnh mới (bấm để đổi)' : 'Tải lên Frame Intro (.png)'}</span>
              <input
                type="file"
                accept="image/png,image/webp,image/jpeg"
                onChange={(e) =>
                  handleImageFileChange('frame_intro_base64', 'frame_intro_name', e.target.files?.[0] || null)
                }
              />
            </label>
            {uploads.frame_intro_base64 && (
              <img className="ch-preview-img" src={uploads.frame_intro_base64} alt="Preview Frame Intro" />
            )}
          </div>

          {/* Frame Content */}
          <div className="ch-media-box">
            <div className="ch-media-box__head">
              <strong>Frame Content (Nội dung thân)</strong>
              <label className="ch-checkbox">
                <input
                  type="checkbox"
                  checked={visual.frame_content_disabled}
                  onChange={(e) => setVisual({ ...visual, frame_content_disabled: e.target.checked })}
                />
                <span>Tắt Frame Content</span>
              </label>
            </div>
            <label className="ch-field">
              <span>Chọn từ thư viện có sẵn</span>
              <select
                className="ch-input"
                disabled={visual.frame_content_disabled}
                value={visual.frame_content_name}
                onChange={(e) => setVisual({ ...visual, frame_content_name: e.target.value })}
              >
                <option value="">-- Không chọn / Dùng mẫu --</option>
                {(options?.available_frames || []).map((f) => (
                  <option key={f} value={f}>{f}</option>
                ))}
              </select>
            </label>
            <label className={`ch-upload-btn ${visual.frame_content_disabled ? 'is-disabled' : ''}`}>
              <Upload size={15} />
              <span>{uploads.frame_content_base64 ? 'Đã chọn ảnh mới (bấm để đổi)' : 'Tải lên Frame Content (.png)'}</span>
              <input
                type="file"
                disabled={visual.frame_content_disabled}
                accept="image/png,image/webp,image/jpeg"
                onChange={(e) =>
                  handleImageFileChange('frame_content_base64', 'frame_content_name', e.target.files?.[0] || null)
                }
              />
            </label>
            {uploads.frame_content_base64 && !visual.frame_content_disabled && (
              <img className="ch-preview-img" src={uploads.frame_content_base64} alt="Preview Frame Content" />
            )}
          </div>

          {/* Logo */}
          <div className="ch-media-box">
            <div className="ch-media-box__head">
              <strong>Logo góc kênh</strong>
              <label className="ch-checkbox">
                <input
                  type="checkbox"
                  checked={visual.logo_disabled}
                  onChange={(e) => setVisual({ ...visual, logo_disabled: e.target.checked })}
                />
                <span>Tắt Logo</span>
              </label>
            </div>
            <label className="ch-field">
              <span>Chọn từ thư viện có sẵn</span>
              <select
                className="ch-input"
                disabled={visual.logo_disabled}
                value={visual.logo_name}
                onChange={(e) => setVisual({ ...visual, logo_name: e.target.value })}
              >
                <option value="">-- Không chọn --</option>
                {(options?.available_logos || []).map((f) => (
                  <option key={f} value={f}>{f}</option>
                ))}
              </select>
            </label>
            <label className={`ch-upload-btn ${visual.logo_disabled ? 'is-disabled' : ''}`}>
              <Upload size={15} />
              <span>{uploads.logo_base64 ? 'Đã chọn logo mới' : 'Tải lên Logo (.png)'}</span>
              <input
                type="file"
                disabled={visual.logo_disabled}
                accept="image/png,image/webp"
                onChange={(e) =>
                  handleImageFileChange('logo_base64', 'logo_name', e.target.files?.[0] || null)
                }
              />
            </label>
            {uploads.logo_base64 && !visual.logo_disabled && (
              <img className="ch-preview-img ch-preview-img--logo" src={uploads.logo_base64} alt="Preview Logo" />
            )}
          </div>
        </div>
      </article>

      {/* Section C: Title & Subtitle Typography */}
      <article className="ch-card">
        <div className="ch-card__header">
          <div>
            <h3><Type size={18} /> 2.3 Bố cục Chữ Tiêu Đề & Phụ Đề (Typography)</h3>
            <p>Các thông số mặc định này sẽ được ghi vào <code>config.json</code> và dùng làm chuẩn ban đầu cho TikTok, Facebook, Bài Báo.</p>
          </div>
        </div>

        <div className="ch-subsection-title">Chữ tiêu đề trên khung</div>
        <div className="ch-form-grid ch-form-grid--4">
          <label className="ch-field">
            <span>Font chữ</span>
            <select
              className="ch-input"
              value={visual.text_font}
              onChange={(e) => setVisual({ ...visual, text_font: e.target.value })}
            >
              {(options?.available_fonts || ['RobotoCondensed-Bold.ttf', 'Inter_18pt-Bold.ttf']).map((font) => (
                <option key={font} value={font}>{font}</option>
              ))}
            </select>
          </label>
          <label className="ch-field">
            <span>Cỡ chữ tiêu đề</span>
            <input
              className="ch-input"
              type="number"
              min={24}
              max={120}
              value={visual.text_size}
              onChange={(e) => setVisual({ ...visual, text_size: Number(e.target.value) || 56 })}
            />
          </label>
          <label className="ch-field">
            <span>Màu chữ tiêu đề</span>
            <div className="ch-color-input">
              <input
                type="color"
                value={visual.text_color}
                onChange={(e) => setVisual({ ...visual, text_color: e.target.value })}
              />
              <input
                className="ch-input"
                value={visual.text_color}
                onChange={(e) => setVisual({ ...visual, text_color: e.target.value })}
              />
            </div>
          </label>
          <label className="ch-field">
            <span>Căn lề tiêu đề</span>
            <select
              className="ch-input"
              value={visual.text_align}
              onChange={(e) => setVisual({ ...visual, text_align: e.target.value })}
            >
              <option value="center">Căn giữa (center)</option>
              <option value="left">Căn trái (left)</option>
              <option value="right">Căn phải (right)</option>
            </select>
          </label>
          <label className="ch-field">
            <span>Vị trí Y trên (text_y1)</span>
            <input
              className="ch-input"
              type="number"
              step="0.01"
              min="0"
              max="1"
              value={visual.text_y1}
              onChange={(e) => setVisual({ ...visual, text_y1: Number(e.target.value) || 0.7 })}
            />
          </label>
          <label className="ch-field">
            <span>Vị trí Y dưới (text_y2)</span>
            <input
              className="ch-input"
              type="number"
              step="0.01"
              min="0"
              max="1"
              value={visual.text_y2}
              onChange={(e) => setVisual({ ...visual, text_y2: Number(e.target.value) || 0.82 })}
            />
          </label>
          <label className="ch-field">
            <span>Độ rộng hộp chữ (text_w)</span>
            <input
              className="ch-input"
              type="number"
              step="0.01"
              min="0.2"
              max="1"
              value={visual.text_w}
              onChange={(e) => setVisual({ ...visual, text_w: Number(e.target.value) || 0.72 })}
            />
          </label>
          <label className="ch-field">
            <span>Độ dày viền chữ (text_stroke)</span>
            <input
              className="ch-input"
              type="number"
              min={0}
              max={12}
              value={visual.text_stroke}
              onChange={(e) => setVisual({ ...visual, text_stroke: Number(e.target.value) || 0 })}
            />
          </label>
        </div>

        <div className="ch-subsection-title">Phụ đề Karaoke / Subtitle</div>
        <div className="ch-form-grid ch-form-grid--4">
          <label className="ch-field">
            <span>Cỡ chữ phụ đề</span>
            <input
              className="ch-input"
              type="number"
              min={32}
              max={100}
              value={visual.sub_font_size}
              onChange={(e) => setVisual({ ...visual, sub_font_size: Number(e.target.value) || 60 })}
            />
          </label>
          <label className="ch-field">
            <span>Khoảng cách đáy (Margin V)</span>
            <input
              className="ch-input"
              type="number"
              min={40}
              max={800}
              value={visual.sub_margin_v}
              onChange={(e) => setVisual({ ...visual, sub_margin_v: Number(e.target.value) || 150 })}
            />
          </label>
          <label className="ch-field">
            <span>Màu chữ phụ đề</span>
            <div className="ch-color-input">
              <input
                type="color"
                value={visual.sub_color}
                onChange={(e) => setVisual({ ...visual, sub_color: e.target.value })}
              />
              <input
                className="ch-input"
                value={visual.sub_color}
                onChange={(e) => setVisual({ ...visual, sub_color: e.target.value })}
              />
            </div>
          </label>
          <label className="ch-field">
            <span>Màu highlight từ khóa</span>
            <div className="ch-color-input">
              <input
                type="color"
                value={visual.sub_highlight_color}
                onChange={(e) => setVisual({ ...visual, sub_highlight_color: e.target.value })}
              />
              <input
                className="ch-input"
                value={visual.sub_highlight_color}
                onChange={(e) => setVisual({ ...visual, sub_highlight_color: e.target.value })}
              />
            </div>
          </label>
        </div>
      </article>
    </div>
  );
}
