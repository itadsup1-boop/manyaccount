import { BrainCircuit, RefreshCw, Save, Shirt, Sparkles } from 'lucide-react';
import type { AffiliateMediaFile } from '../types';

interface AffiliateGrokTabProps {
  selectedVideo: AffiliateMediaFile | null;
  isGrokAnalyzing: boolean;
  motionPrompt: string;
  setMotionPrompt: (val: string) => void;
  isSavingPrompt: boolean;
  promptNotice: string;
  onRunGrokAnalysis: () => void;
  onSaveMotionPrompt: () => void;
}

export function AffiliateGrokTab({
  selectedVideo,
  isGrokAnalyzing,
  motionPrompt,
  setMotionPrompt,
  isSavingPrompt,
  promptNotice,
  onRunGrokAnalysis,
  onSaveMotionPrompt,
}: AffiliateGrokTabProps) {
  return (
    <div className="tab-pane-content">
      <div className="clean-white-card">
        <div className="card-section-header">
          <h3><BrainCircuit size={18} /> Phân Tích Video & Tạo Prompt Chuyển Động (Gemini AI)</h3>
          <p>Trích xuất mô tả chuyển động camera, cử chỉ nhân vật và ánh sáng từ video mẫu để gửi sang Google Flow hoặc Grok AI.</p>
        </div>

        <div className="card-section-body">
          <div className="input-field-group">
            <label>Video Mẫu Đang Chọn:</label>
            <div className="selected-badge-box">
              {selectedVideo ? (
                <span className="badge-selected">🎬 {selectedVideo.name}</span>
              ) : (
                <span className="badge-placeholder">Chưa chọn video (Vui lòng chọn ở tab Kho Media)</span>
              )}
            </div>
          </div>

          <button
            type="button"
            className="btn-grok-trigger"
            onClick={onRunGrokAnalysis}
            disabled={isGrokAnalyzing || !selectedVideo}
            style={{
              backgroundColor: '#d97706',
              color: '#ffffff',
              border: 'none',
              padding: '10px 20px',
              borderRadius: '8px',
              fontWeight: 700,
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              marginTop: '12px',
            }}
          >
            {isGrokAnalyzing ? (
              <>
                <RefreshCw size={16} className="animate-spin" /> Đang Phân Tích Video...
              </>
            ) : (
              <>
                <Sparkles size={16} /> Phân Tích Video → Tạo Prompt (Gemini AI)
              </>
            )}
          </button>

          <div className="input-field-group margin-top-md">
            <label>Kết Quả Prompt Chuyển Động (Motion Prompt):</label>
            <textarea
              className="clean-textarea"
              rows={5}
              value={motionPrompt}
              onChange={(e) => setMotionPrompt(e.target.value)}
              placeholder="Nội dung prompt phân tích từ Grok AI..."
            />
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginTop: '14px' }}>
            <button
              type="button"
              className="btn-main-accent"
              onClick={onSaveMotionPrompt}
              disabled={isSavingPrompt}
              style={{ display: 'flex', alignItems: 'center', gap: '6px' }}
            >
              <Save size={16} /> {isSavingPrompt ? 'Đang Lưu...' : 'Lưu File Prompt'}
            </button>
            {promptNotice && <span style={{ fontSize: '13px', fontWeight: 600 }}>{promptNotice}</span>}
          </div>
        </div>
      </div>
    </div>
  );
}

interface AffiliateOutfitTabProps {
  outfitDescription: string;
  setOutfitDescription: (val: string) => void;
  motionPrompt: string;
  setMotionPrompt: (val: string) => void;
  isSavingPrompt: boolean;
  promptNotice: string;
  onSaveMotionPrompt: () => void;
}

export function AffiliateOutfitTab({
  outfitDescription,
  setOutfitDescription,
  motionPrompt,
  setMotionPrompt,
  isSavingPrompt,
  promptNotice,
  onSaveMotionPrompt,
}: AffiliateOutfitTabProps) {
  return (
    <div className="tab-pane-content">
      <div className="clean-white-card">
        <div className="card-section-header">
          <h3><Shirt size={18} /> Trình Chỉnh Sửa Trang Phục & Prompt Nâng Cao</h3>
          <p>Tùy chỉnh phong cách ăn mặc, phụ kiện và đạo cụ cho nhân vật trong Video Affiliate.</p>
        </div>

        <div className="card-section-body">
          <div className="input-field-group">
            <label>Mô Tả Trang Phục (Outfit Prompt):</label>
            <textarea
              className="clean-textarea"
              rows={4}
              value={outfitDescription}
              onChange={(e) => setOutfitDescription(e.target.value)}
              placeholder="Nhập mô tả chi tiết trang phục nhân vật..."
            />
          </div>

          <div className="preset-suggestions margin-top-sm">
            <label style={{ fontSize: '13px', fontWeight: 600, color: 'var(--text-secondary)', display: 'block', marginBottom: '8px' }}>
              Gợi Ý Mẫu Trang Phục Phổ Biến:
            </label>
            <div className="preset-chips-list" style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="chip-btn"
                style={{ padding: '6px 14px', borderRadius: '20px', border: '1px solid var(--border)', background: '#ffffff', cursor: 'pointer', fontSize: '13px' }}
                onClick={() => setOutfitDescription('Áo phông oversize trẻ trung, quần jogger thể thao, tai nghe bluetooth')}
              >
                👕 Thể Thao Trẻ Trung
              </button>
              <button
                type="button"
                className="chip-btn"
                style={{ padding: '6px 14px', borderRadius: '20px', border: '1px solid var(--border)', background: '#ffffff', cursor: 'pointer', fontSize: '13px' }}
                onClick={() => setOutfitDescription('Vest công sở sang trọng, đồng hồ kim loại, phong cách doanh nhân')}
              >
                👔 Công Sở Sang Trọng
              </button>
              <button
                type="button"
                className="chip-btn"
                style={{ padding: '6px 14px', borderRadius: '20px', border: '1px solid var(--border)', background: '#ffffff', cursor: 'pointer', fontSize: '13px' }}
                onClick={() => setOutfitDescription('Váy dạ hội lộng lẫy, dây chuyền ngọc trai, trang điểm thanh lịch')}
              >
                👗 Dạ Hội Thanh Lịch
              </button>
            </div>
          </div>

          <div className="input-field-group margin-top-md">
            <label>Chỉnh Sửa File Prompt Chuyển Động (`motion_analysis.txt`):</label>
            <textarea
              className="clean-textarea"
              rows={6}
              value={motionPrompt}
              onChange={(e) => setMotionPrompt(e.target.value)}
            />
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginTop: '14px' }}>
            <button
              type="button"
              className="btn-main-accent"
              onClick={onSaveMotionPrompt}
              disabled={isSavingPrompt}
              style={{ display: 'flex', alignItems: 'center', gap: '6px' }}
            >
              <Save size={16} /> {isSavingPrompt ? 'Đang Lưu...' : 'Cập Nhật Cấu Hình Prompt'}
            </button>
            {promptNotice && <span style={{ fontSize: '13px', fontWeight: 600 }}>{promptNotice}</span>}
          </div>
        </div>
      </div>
    </div>
  );
}
