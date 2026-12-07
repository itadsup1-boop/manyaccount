import { Compass, Copy, Info, Sparkles, UserPlus } from 'lucide-react';
import type { ChannelRegisterController } from '../useChannelRegisterController';

type Props = { controller: ChannelRegisterController };

export default function StepIdentityEditorial({ controller }: Props) {
  const {
    identity,
    setIdentity,
    editorial,
    setEditorial,
    routing,
    setRouting,
    options,
    templateChannel,
    applyTemplateChannel,
    normalizedChannelId,
    isExistingChannel,
  } = controller;

  const existingChannels = options?.existing_channels || [];

  return (
    <div className="ch-step-grid">
      {/* Section A: Clone preset helper (only shown when user owns at least 1 channel) */}
      {existingChannels.length > 0 && (
        <article className="ch-card ch-card--accent">
          <div className="ch-card__header">
            <div>
              <h3><Copy size={18} /> Khởi tạo nhanh từ mẫu kênh có sẵn (tùy chọn)</h3>
              <p>
                Chọn 1 kênh đang chạy ổn định để nạp sẵn bộ thông số nền (khung, chữ, giọng, hồ sơ nội dung),
                sau đó chỉnh kỹ lại toàn bộ theo kênh mới.
              </p>
            </div>
            <div className="ch-template-picker">
              <select
                className="ch-input"
                aria-label="Chọn kênh mẫu"
                value={templateChannel}
                onChange={(e) => applyTemplateChannel(e.target.value)}
              >
                <option value="">-- Nhập mới hoàn toàn --</option>
                {existingChannels.map((ch) => (
                  <option key={ch} value={ch}>
                    Áp mẫu từ: {ch}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </article>
      )}

      {/* Section B: Account Identity (khớp 1-1 bảng accounts) */}
      <article className="ch-card">
        <div className="ch-card__header">
          <div>
            <h3><UserPlus size={18} /> 1.1 Thông tin định danh & Tài khoản kênh</h3>
            <p>Khóa đồng bộ chung cho cả 4 nguồn (TikTok, Facebook, Bài Báo, Video Nhà Báo).</p>
          </div>
        </div>

        <div className="ch-form-grid ch-form-grid--3">
          <label className="ch-field">
            <span>Mã kênh (tiktok_id / channel_id) *</span>
            <input
              className="ch-input"
              value={identity.channel_id}
              onChange={(e) => setIdentity({ ...identity, channel_id: e.target.value })}
              placeholder="vd: congnghe24h hoặc gbn.tech.24h"
              required
            />
            {normalizedChannelId && (
              <small className={isExistingChannel ? 'ch-hint ch-hint--warn' : 'ch-hint'}>
                {isExistingChannel
                  ? `⚠️ Kênh "${normalizedChannelId}" đã tồn tại — bấm khởi tạo sẽ cập nhật & bổ sung thêm nguồn mới.`
                  : `Slug chuẩn: ${normalizedChannelId} · Chrome profile: ${normalizedChannelId.replace(/[^a-zA-Z0-9_-]/g, '')}`}
              </small>
            )}
          </label>

          <label className="ch-field">
            <span>Email tài khoản</span>
            <input
              className="ch-input"
              type="email"
              value={identity.email}
              onChange={(e) => setIdentity({ ...identity, email: e.target.value })}
              placeholder="email_kenh@gmail.com"
            />
          </label>

          <label className="ch-field">
            <span>Machine ID (Máy chạy)</span>
            <input
              className="ch-input"
              value={identity.machine_id}
              onChange={(e) => setIdentity({ ...identity, machine_id: e.target.value })}
              placeholder="1"
            />
          </label>

          <label className="ch-field">
            <span>Giới hạn video mặc định / đợt</span>
            <input
              className="ch-input"
              type="number"
              min={1}
              max={20}
              value={identity.video_limit_per_run}
              onChange={(e) =>
                setIdentity({ ...identity, video_limit_per_run: Math.max(1, Number(e.target.value) || 3) })
              }
            />
          </label>

          <div className="ch-toggle-row">
            <label className="ch-checkbox">
              <input
                type="checkbox"
                checked={identity.active}
                onChange={(e) => setIdentity({ ...identity, active: e.target.checked })}
              />
              <span>Kích hoạt chạy ngay</span>
            </label>
            <label className="ch-checkbox">
              <input
                type="checkbox"
                checked={identity.hide_chrome}
                onChange={(e) => setIdentity({ ...identity, hide_chrome: e.target.checked })}
              />
              <span>Ẩn Chrome khi chạy AI (áp chung cho các nguồn)</span>
            </label>
          </div>
        </div>
      </article>

      {/* Section C: Đúng 14 trường content_profile chuẩn đồng nhất cả TikTok, Facebook, Bài Báo */}
      <article className="ch-card">
        <div className="ch-card__header">
          <div>
            <h3><Sparkles size={18} /> 1.2 Hồ sơ chỉ đạo nội dung (14 trường chuẩn dùng chung)</h3>
            <p>Khớp 1-1 với tab Chỉ đạo nội dung ở TikTok, Facebook và Bài Báo — không dư thừa hay lệch trường.</p>
          </div>
        </div>

        <div className="ch-form-grid ch-form-grid--2">
          <label className="ch-field">
            <span>Tên / định vị kênh (channel_name)</span>
            <input
              className="ch-input"
              value={editorial.channel_name}
              onChange={(e) => setEditorial({ ...editorial, channel_name: e.target.value })}
              placeholder="vd: congnghe24h - tin công nghệ, AI & thiết bị số"
            />
          </label>

          <div className="ch-form-grid ch-form-grid--2">
            <label className="ch-field">
              <span>Mục tiêu ưu tiên (primary_goal)</span>
              <select
                className="ch-input"
                value={editorial.primary_goal}
                onChange={(e) =>
                  setEditorial({
                    ...editorial,
                    primary_goal: e.target.value as 'retention' | 'view' | 'comment',
                  })
                }
              >
                <option value="retention">Giữ chân người xem (retention)</option>
                <option value="view">Lượt xem rộng (view)</option>
                <option value="comment">Kéo bình luận (comment)</option>
              </select>
            </label>

            <label className="ch-field">
              <span>Độ dài video (video_length)</span>
              <input
                className="ch-input"
                value={editorial.video_length}
                onChange={(e) => setEditorial({ ...editorial, video_length: e.target.value })}
                placeholder="50-55 giây"
              />
            </label>
          </div>

          <label className="ch-field">
            <span>Chủ đề chính (topic) *</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.topic}
              onChange={(e) => setEditorial({ ...editorial, topic: e.target.value })}
              placeholder="vd: Tin công nghệ, AI, smartphone, xe công nghệ, ứng dụng hữu ích cho người Việt..."
            />
          </label>

          <label className="ch-field">
            <span>Tệp người xem (audience)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.audience}
              onChange={(e) => setEditorial({ ...editorial, audience: e.target.value })}
              placeholder="vd: Người Việt 20-40 tuổi yêu công nghệ, muốn biết sản phẩm/tính năng mới ảnh hưởng gì tới mình."
            />
          </label>

          <label className="ch-field">
            <span>Lời hứa nội dung (content_promise)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.content_promise}
              onChange={(e) => setEditorial({ ...editorial, content_promise: e.target.value })}
              placeholder="Mỗi video giúp người xem hiểu nhanh 1 điểm đáng giá nhất trong chưa tới 1 phút."
            />
          </label>

          <label className="ch-field">
            <span>Giọng văn / phong cách (tone_style)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.tone_style}
              onChange={(e) => setEditorial({ ...editorial, tone_style: e.target.value })}
            />
          </label>

          <label className="ch-field">
            <span>Format nên dùng (format_style)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.format_style}
              onChange={(e) => setEditorial({ ...editorial, format_style: e.target.value })}
            />
          </label>

          <label className="ch-field">
            <span>Kiểu hook muốn ưu tiên (hook_style)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.hook_style}
              onChange={(e) => setEditorial({ ...editorial, hook_style: e.target.value })}
            />
          </label>

          <label className="ch-field">
            <span>Ưu tiên chọn nguồn / video (source_preference)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.source_preference}
              onChange={(e) => setEditorial({ ...editorial, source_preference: e.target.value })}
            />
          </label>

          <label className="ch-field">
            <span>Cách kéo bình luận (comment_strategy)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.comment_strategy}
              onChange={(e) => setEditorial({ ...editorial, comment_strategy: e.target.value })}
            />
          </label>

          <label className="ch-field">
            <span>Điều cần tránh (avoid)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.avoid}
              onChange={(e) => setEditorial({ ...editorial, avoid: e.target.value })}
            />
          </label>

          <label className="ch-field">
            <span>Ví dụ video / hook hiệu quả (winning_examples)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.winning_examples}
              onChange={(e) => setEditorial({ ...editorial, winning_examples: e.target.value })}
              placeholder="Mẫu câu mở đầu chuẩn để AI học theo..."
            />
          </label>

          <label className="ch-field" style={{ gridColumn: '1 / -1' }}>
            <span>Chỉ đạo tùy biến thêm (custom_instruction)</span>
            <textarea
              className="ch-textarea"
              rows={2}
              value={editorial.custom_instruction}
              onChange={(e) => setEditorial({ ...editorial, custom_instruction: e.target.value })}
              placeholder="Ghi chú biên tập riêng dành cho kênh này..."
            />
          </label>
        </div>
      </article>

      {/* Section D: Auto-Routing Rules */}
      <article className="ch-card">
        <div className="ch-card__header">
          <div>
            <h3><Compass size={18} /> 1.3 Luật định tuyến tự động (Auto-Router cho TikTok & Video Nhà Báo)</h3>
            <p>
              Khi bật, bộ phân loại tự động (<code>channel_router</code>) sẽ nhận diện tin đúng chủ đề
              và tự động chia về kênh này mà không cần sửa code.
            </p>
          </div>
          <label className="ch-switch">
            <input
              type="checkbox"
              checked={routing.enabled}
              onChange={(e) => setRouting({ ...routing, enabled: e.target.checked })}
            />
            <span>{routing.enabled ? 'Đang bật' : 'Tắt'}</span>
          </label>
        </div>

        {routing.enabled && (
          <div className="ch-form-grid ch-form-grid--2">
            <label className="ch-field">
              <span>Nhãn hiển thị trong log định tuyến</span>
              <input
                className="ch-input"
                value={routing.label}
                onChange={(e) => setRouting({ ...routing, label: e.target.value })}
                placeholder="vd: Công nghệ 24h"
              />
            </label>

            <label className="ch-field">
              <span>Chuyên mục báo ưu tiên (cách nhau bởi dấu phẩy)</span>
              <input
                className="ch-input"
                value={routing.categories}
                onChange={(e) => setRouting({ ...routing, categories: e.target.value })}
                placeholder="vd: công nghệ, số hóa, khoa học, ai"
              />
            </label>

            <label className="ch-field">
              <span>Từ khóa mạnh (+3 điểm khi có ở tiêu đề — cách nhau bởi dấu phẩy)</span>
              <textarea
                className="ch-textarea"
                rows={3}
                value={routing.strong_keywords}
                onChange={(e) => setRouting({ ...routing, strong_keywords: e.target.value })}
                placeholder="vd: iphone, samsung, trí tuệ nhân tạo, chatgpt, chip ai, smartphone, apple, nvidia"
              />
            </label>

            <label className="ch-field">
              <span>Từ khóa phụ (+1.2 điểm — cách nhau bởi dấu phẩy)</span>
              <textarea
                className="ch-textarea"
                rows={3}
                value={routing.medium_keywords}
                onChange={(e) => setRouting({ ...routing, medium_keywords: e.target.value })}
                placeholder="vd: ứng dụng, phần mềm, điện thoại, laptop, bảo mật, cập nhật"
              />
            </label>
          </div>
        )}

        <div className="ch-note">
          <Info size={15} />
          <span>Sau khi tạo kênh, bạn vẫn có thể vào từng nguồn (TikTok / Facebook / Bài Báo / VNE-GO) để chỉnh sâu từng thông số riêng biệt.</span>
        </div>
      </article>
    </div>
  );
}
