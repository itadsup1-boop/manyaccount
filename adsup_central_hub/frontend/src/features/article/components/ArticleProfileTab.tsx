import { Save } from 'lucide-react';

interface ArticleProfileTabProps {
  selectedChannel: string;
  uniqueChannels: string[];
  contentProfile: Record<string, string>;
  onChannelChange: (channel: string) => void;
  onProfileUpdate: (key: string, value: string) => void;
  onSaveConfig: () => void;
}

export function ArticleProfileTab({
  selectedChannel,
  uniqueChannels,
  contentProfile,
  onChannelChange,
  onProfileUpdate,
  onSaveConfig,
}: ArticleProfileTabProps) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h3>🎯 Chỉ đạo nội dung theo ID TikTok</h3>
        <button className="btn btn-success" onClick={onSaveConfig} disabled={selectedChannel === '-- Chọn kênh --'}>
          <Save size={18} /> Lưu chỉ đạo
        </button>
      </div>
      <p style={{ color: 'var(--text-secondary)', marginBottom: '1rem', fontSize: '0.85rem' }}>
        Chỉ đạo này được đồng bộ với Tool TikTok theo cùng ID. Tool Tin tức sẽ gửi bộ chỉ đạo này cho ChatGPT để chọn đúng hook, giọng văn, format và tệp người xem của từng kênh.
      </p>

      <div className="form-group" style={{ marginBottom: '1rem' }}>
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

      {selectedChannel === '-- Chọn kênh --' ? (
        <p style={{ color: 'var(--text-secondary)' }}>
          Chọn một kênh để xem hoặc chỉnh chỉ đạo nội dung đã đồng bộ từ Tool TikTok.
        </p>
      ) : (
        <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))' }}>
          <div className="form-group">
            <label className="form-label">Tên/định vị kênh:</label>
            <input className="form-input" value={contentProfile.channel_name} onChange={(e) => onProfileUpdate('channel_name', e.target.value)} placeholder="VD: Showbiz124h" />
          </div>
          <div className="form-group">
            <label className="form-label">Chủ đề chính:</label>
            <input className="form-input" value={contentProfile.topic} onChange={(e) => onProfileUpdate('topic', e.target.value)} placeholder="VD: showbiz, thẩm mỹ, xe, tài chính" />
          </div>
          <div className="form-group">
            <label className="form-label">Mục tiêu chính:</label>
            <select className="form-select" value={contentProfile.primary_goal} onChange={(e) => onProfileUpdate('primary_goal', e.target.value)}>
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
            <select className="form-select" value={contentProfile.video_length} onChange={(e) => onProfileUpdate('video_length', e.target.value)}>
              <option value="30-45s">30-45s</option>
              <option value="45-60s">45-60s</option>
              <option value="60-90s">60-90s</option>
              <option value="90-120s">90-120s</option>
            </select>
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Tệp người xem:</label>
            <textarea className="form-input" style={{ minHeight: '80px' }} value={contentProfile.audience} onChange={(e) => onProfileUpdate('audience', e.target.value)} placeholder="VD: nữ 25-45 quan tâm làm đẹp, sợ chọn sai dịch vụ thẩm mỹ" />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Lời hứa nội dung:</label>
            <textarea className="form-input" style={{ minHeight: '80px' }} value={contentProfile.content_promise} onChange={(e) => onProfileUpdate('content_promise', e.target.value)} placeholder="Kênh này giúp người xem hiểu/chọn/cảnh giác về điều gì?" />
          </div>
          <div className="form-group">
            <label className="form-label">Giọng văn/phong cách:</label>
            <input className="form-input" value={contentProfile.tone_style} onChange={(e) => onProfileUpdate('tone_style', e.target.value)} placeholder="VD: tin nóng, cảnh báo, chuyên gia, kể chuyện" />
          </div>
          <div className="form-group">
            <label className="form-label">Format lặp lại:</label>
            <input className="form-input" value={contentProfile.format_style} onChange={(e) => onProfileUpdate('format_style', e.target.value)} placeholder="VD: tin nhanh, review, so sánh, cảnh báo, storytelling" />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Kiểu hook phù hợp:</label>
            <textarea className="form-input" style={{ minHeight: '80px' }} value={contentProfile.hook_style} onChange={(e) => onProfileUpdate('hook_style', e.target.value)} placeholder="VD: Chi tiết này mới đáng chú ý..., Nhiều người đang hiểu sai..., Mẫu xe này có đáng mua không?" />
          </div>
          <div className="form-group">
            <label className="form-label">Ưu tiên chọn nguồn/bài:</label>
            <input className="form-input" value={contentProfile.source_preference} onChange={(e) => onProfileUpdate('source_preference', e.target.value)} placeholder="VD: ưu tiên bài có tranh luận, số liệu mới, nhân vật cụ thể" />
          </div>
          <div className="form-group">
            <label className="form-label">Cách kéo bình luận:</label>
            <input className="form-input" value={contentProfile.comment_strategy} onChange={(e) => onProfileUpdate('comment_strategy', e.target.value)} placeholder="VD: kết bằng câu hỏi chọn phe hoặc hỏi trải nghiệm cá nhân" />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Điều cần tránh:</label>
            <textarea className="form-input" style={{ minHeight: '80px' }} value={contentProfile.avoid} onChange={(e) => onProfileUpdate('avoid', e.target.value)} placeholder="VD: không khẳng định y khoa quá mức, không bịa số liệu, không vu khống" />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Ví dụ video từng hiệu quả:</label>
            <textarea className="form-input" style={{ minHeight: '100px' }} value={contentProfile.winning_examples} onChange={(e) => onProfileUpdate('winning_examples', e.target.value)} placeholder="Dán 3-5 hook hoặc mô tả video từng lên view tốt để AI học pattern." />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label className="form-label">Chỉ đạo tùy biến thêm:</label>
            <textarea className="form-input" style={{ minHeight: '110px' }} value={contentProfile.custom_instruction} onChange={(e) => onProfileUpdate('custom_instruction', e.target.value)} placeholder="Quy tắc riêng: từ cấm dùng, cách xưng hô, cấu trúc câu, tiêu chuẩn chọn bài/video..." />
          </div>
        </div>
      )}
    </div>
  );
}
