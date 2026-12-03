import { CheckCircle2, Save } from 'lucide-react';
import { getSourceStyle, type CategoryOption, type NewsSourceOption, type VneGoConfig } from '../types';

interface Props {
  config: VneGoConfig;
  setConfig: (next: VneGoConfig) => void;
  allSources: NewsSourceOption[];
  allCategories: CategoryOption[];
  allChannels: string[];
  saving: boolean;
  onSave: () => void;
  onToggleSource: (sourceId: string) => void;
  onToggleCategory: (slug: string) => void;
  onToggleChannel: (ch: string) => void;
}

export default function NewsVideosConfigTab({
  config,
  setConfig,
  allSources,
  allCategories,
  allChannels,
  saving,
  onSave,
  onToggleSource,
  onToggleCategory,
  onToggleChannel,
}: Props) {
  return (
    <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h3 style={{ margin: 0 }}>Cấu hình Nguồn Báo & Bộ định tuyến 6 kênh</h3>
          <p style={{ margin: '4px 0 0', fontSize: 13, color: 'var(--text-secondary)' }}>
            Bật/tắt từng tòa soạn báo điện tử, chọn chuyên mục, bộ lọc thời gian/độ dài và danh sách kênh nhận video tự động.
          </p>
        </div>
        <button type="button" className="btn btn-success" onClick={onSave} disabled={saving}>
          <Save size={16} /> {saving ? 'Đang lưu...' : 'Lưu Cấu Hình'}
        </button>
      </div>

      <div>
        <label className="form-label" style={{ display: 'block', marginBottom: 8 }}>
          0. Nguồn báo điện tử đang bật:
        </label>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {allSources.map((src) => {
            const active = (config.enabled_sources || []).includes(src.id);
            const st = getSourceStyle(src.id);
            return (
              <button
                key={src.id}
                type="button"
                onClick={() => onToggleSource(src.id)}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '8px 14px',
                  borderRadius: 8,
                  border: active ? `1px solid ${st.strongBorder}` : '1px solid #cbd5e1',
                  background: active ? st.bg : '#ffffff',
                  color: active ? st.color : '#475569',
                  fontWeight: active ? 700 : 500,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                {active && <CheckCircle2 size={14} />} {src.label}
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <label className="form-label" style={{ display: 'block', marginBottom: 8 }}>
          1. Chuyên mục VNE-GO được quét (bỏ qua Podcast):
        </label>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {allCategories.map((cat) => {
            const active = config.enabled_categories.includes(cat.slug);
            return (
              <button
                key={cat.slug}
                type="button"
                onClick={() => onToggleCategory(cat.slug)}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '7px 12px',
                  borderRadius: 8,
                  border: active ? '1px solid #4f46e5' : '1px solid #cbd5e1',
                  background: active ? '#eef2ff' : '#ffffff',
                  color: active ? '#4338ca' : '#475569',
                  fontWeight: active ? 700 : 500,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                {active && <CheckCircle2 size={14} />} {cat.label}
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <label className="form-label" style={{ display: 'block', marginBottom: 8 }}>
          2. Các kênh đích cho phép tự động phân luồng nội dung:
        </label>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {allChannels.map((ch) => {
            const active = config.enabled_channels.includes(ch);
            return (
              <button
                key={ch}
                type="button"
                onClick={() => onToggleChannel(ch)}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '7px 12px',
                  borderRadius: 8,
                  border: active ? '1px solid #059669' : '1px solid #cbd5e1',
                  background: active ? '#ecfdf5' : '#ffffff',
                  color: active ? '#047857' : '#475569',
                  fontWeight: active ? 700 : 500,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                {active && <CheckCircle2 size={14} />} {ch}
              </button>
            );
          })}
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 14 }}>
        <div className="form-group">
          <label className="form-label">Chế độ dựng video:</label>
          <select
            className="form-select"
            value={config.edit_mode}
            onChange={(e) => setConfig({ ...config, edit_mode: e.target.value as VneGoConfig['edit_mode'] })}
          >
            <option value="intro_frame_body_clean_ai_voice">
              Intro có Frame + Body video gốc sạch ghép Voice Script AI
            </option>
            <option value="auto">Tự động như Facebook (Voice AI + Full Frame, tự fallback Hook + Tiếng gốc)</option>
            <option value="full_ai_voiceover">Luôn Voice AI viết lại bản tin + Full Frame</option>
            <option value="hook_then_original">Luôn Hook AI + Giữ nguyên tiếng gốc VnExpress</option>
          </select>
        </div>

        <div className="form-group">
          <label className="form-label">Độ dài tối thiểu (giây):</label>
          <input
            type="number"
            className="form-input"
            min={5}
            max={120}
            value={config.min_duration_sec}
            onChange={(e) => setConfig({ ...config, min_duration_sec: parseInt(e.target.value, 10) || 12 })}
          />
        </div>

        <div className="form-group">
          <label className="form-label">Độ dài tối đa (giây):</label>
          <input
            type="number"
            className="form-input"
            min={30}
            max={900}
            value={config.max_duration_sec}
            onChange={(e) => setConfig({ ...config, max_duration_sec: parseInt(e.target.value, 10) || 240 })}
          />
        </div>

        <div className="form-group">
          <label className="form-label">Số video tối đa mỗi lượt:</label>
          <input
            type="number"
            className="form-input"
            min={1}
            max={30}
            value={config.max_videos_per_run}
            onChange={(e) => setConfig({ ...config, max_videos_per_run: parseInt(e.target.value, 10) || 5 })}
          />
        </div>

        <div className="form-group">
          <label className="form-label">Số lần cuộn mỗi chuyên mục:</label>
          <input
            type="number"
            className="form-input"
            min={2}
            max={25}
            value={config.max_scrolls_per_feed}
            onChange={(e) => setConfig({ ...config, max_scrolls_per_feed: parseInt(e.target.value, 10) || 8 })}
          />
        </div>

        <div className="form-group">
          <label className="form-label">Phạm vi thời gian lấy video:</label>
          <select
            className="form-select"
            value={config.max_age_days || 0}
            onChange={(e) => {
              const days = parseInt(e.target.value, 10) || 0;
              setConfig({ ...config, max_age_days: days, only_today: days === 0 });
            }}
          >
            <option value={0}>Chỉ lấy video trong ngày hôm nay</option>
            <option value={2}>2 ngày gần nhất</option>
            <option value={3}>3 ngày gần nhất</option>
            <option value={5}>5 ngày gần nhất</option>
            <option value={7}>7 ngày gần nhất</option>
          </select>
        </div>

        <div className="form-group">
          <label className="form-label">Chu kỳ chạy tự động (phút):</label>
          <input
            type="number"
            className="form-input"
            min={10}
            max={720}
            value={config.interval_minutes}
            onChange={(e) => setConfig({ ...config, interval_minutes: parseInt(e.target.value, 10) || 45 })}
          />
        </div>
      </div>

      <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={config.only_today}
            onChange={(e) => setConfig({ ...config, only_today: e.target.checked })}
          />
          Chỉ lấy video đăng trong ngày hôm nay (bỏ qua tin cũ hôm qua trở về trước)
        </label>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, fontWeight: 600, cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={config.use_ai_router}
            onChange={(e) => setConfig({ ...config, use_ai_router: e.target.checked })}
          />
          Dùng Gemini AI hỗ trợ phân loại kênh đối với video đa chủ đề
        </label>
      </div>
    </div>
  );
}
