import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Loader2,
  MinusCircle,
  Rocket,
  RotateCcw,
  XCircle,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import {
  classifyFacebookUrls,
  splitUrlLines,
  type ChannelRegisterController,
} from '../useChannelRegisterController';

type Props = { controller: ChannelRegisterController };

export default function StepReviewAndResult({ controller }: Props) {
  const navigate = useNavigate();
  const {
    normalizedChannelId,
    identity,
    editorial,
    routing,
    voice,
    visual,
    sources,
    validationIssues,
    submitting,
    errorMessage,
    result,
    handleSubmit,
    resetForm,
  } = controller;

  const tiktokCount = sources.tiktok.enabled ? splitUrlLines(sources.tiktok.urls).length : 0;
  const fbSplit = sources.facebook.enabled
    ? classifyFacebookUrls(sources.facebook.urls)
    : { pages: [], groups: [] };
  const articleCount = sources.article.enabled ? splitUrlLines(sources.article.urls).length : 0;

  return (
    <div className="ch-step-grid">
      <article className="ch-card">
        <div className="ch-card__header">
          <div>
            <h3><Rocket size={18} /> 4. Kiểm tra tổng thể & Khởi tạo kênh đa nguồn</h3>
            <p>
              Toàn bộ tài nguyên local (<code>config.json</code>, <code>voice_config.json</code>, frame, editorial profile, auto-router)
              và các bảng Supabase của từng nguồn đã bật sẽ được khởi tạo đồng bộ trong 1 lần bấm.
            </p>
          </div>
        </div>

        <div className="ch-summary-grid">
          <div className="ch-summary-box">
            <h4>Danh tính & Biên tập</h4>
            <ul>
              <li><strong>Mã kênh:</strong> <code>{normalizedChannelId || '(chưa nhập)'}</code></li>
              <li><strong>Tên hiển thị:</strong> {editorial.channel_name || normalizedChannelId || '-'}</li>
              <li><strong>Email / Máy:</strong> {identity.email || '-'} · Máy {identity.machine_id}</li>
              <li><strong>Chủ đề:</strong> {editorial.topic || '(chưa nhập)'}</li>
              <li><strong>Định tuyến tự động:</strong> {routing.enabled ? `Bật (${routing.label || normalizedChannelId})` : 'Tắt'}</li>
            </ul>
          </div>

          <div className="ch-summary-box">
            <h4>Voice & Khung hình</h4>
            <ul>
              <li><strong>Voice Trung tính:</strong> <code>{voice['Trung tính']}</code></li>
              <li><strong>Tốc độ đọc:</strong> {visual.voice_speed}x</li>
              <li><strong>Font / Cỡ tiêu đề:</strong> {visual.text_font} ({visual.text_size}px)</li>
              <li><strong>Frame Intro:</strong> {visual.frame_intro_name || '(theo mẫu / chưa chọn)'}</li>
              <li><strong>Frame Content:</strong> {visual.frame_content_disabled ? 'Đã tắt' : (visual.frame_content_name || '(theo mẫu / chưa chọn)')}</li>
            </ul>
          </div>

          <div className="ch-summary-box">
            <h4>Phân bổ các Nguồn đã bật</h4>
            <ul>
              <li><strong>TikTok:</strong> {sources.tiktok.enabled ? `Bật · ${tiktokCount} kênh nguồn` : 'Tắt'}</li>
              <li><strong>Facebook:</strong> {sources.facebook.enabled ? `Bật · ${fbSplit.pages.length} Page, ${fbSplit.groups.length} Group` : 'Tắt'}</li>
              <li><strong>Bài Báo:</strong> {sources.article.enabled ? `Bật · ${articleCount} chuyên mục báo` : 'Tắt'}</li>
              <li><strong>Video Nhà Báo (VNE-GO):</strong> {sources.vnego.enabled ? 'Bật tự động nhận tin' : 'Tắt'}</li>
            </ul>
          </div>
        </div>

        {validationIssues.length > 0 && (
          <div className="ch-alert ch-alert--warn">
            <AlertTriangle size={16} />
            <div>
              <strong>Kiểm tra trước khi khởi tạo:</strong>
              <ul>
                {validationIssues.map((msg) => (
                  <li key={msg}>{msg}</li>
                ))}
              </ul>
            </div>
          </div>
        )}

        {errorMessage && (
          <div className="ch-alert ch-alert--error">
            <XCircle size={16} />
            <span>{errorMessage}</span>
          </div>
        )}

        <div className="ch-submit-bar">
          <button
            type="button"
            className="ch-btn ch-btn--primary ch-btn--lg"
            disabled={submitting || !normalizedChannelId}
            onClick={() => void handleSubmit()}
          >
            {submitting ? (
              <><Loader2 size={18} className="ch-spin" /> Đang khởi tạo đồng bộ...</>
            ) : (
              <><Rocket size={18} /> Khởi tạo kênh & đồng bộ tất cả nguồn</>
            )}
          </button>
          <button type="button" className="ch-btn ch-btn--outline" onClick={resetForm} disabled={submitting}>
            <RotateCcw size={16} /> Nhập kênh mới khác
          </button>
        </div>
      </article>

      {result && (
        <article className="ch-card ch-card--result">
          <div className="ch-card__header">
            <div>
              <h3>
                {result.status === 'success' ? (
                  <CheckCircle2 size={20} className="ch-text-ok" />
                ) : (
                  <AlertTriangle size={20} className="ch-text-warn" />
                )}{' '}
                Kết quả khởi tạo kênh <code>{result.channel_id}</code>
              </h3>
              <p>
                Kênh đã sẵn sàng trên hệ thống. Khi cần tinh chỉnh chi tiết sâu hơn cho từng nguồn, bấm mở thẳng nguồn tương ứng bên dưới:
              </p>
            </div>
          </div>

          <ul className="ch-result-list">
            {result.steps.map((st) => (
              <li key={st.key} className={`ch-result-item is-${st.status}`}>
                {st.status === 'ok' && <CheckCircle2 size={16} />}
                {st.status === 'skipped' && <MinusCircle size={16} />}
                {st.status === 'warning' && <AlertTriangle size={16} />}
                {st.status === 'error' && <XCircle size={16} />}
                <div>
                  <strong>{st.label}</strong>
                  <span>{st.detail}</span>
                </div>
              </li>
            ))}
          </ul>

          <div className="ch-deep-links">
            <button type="button" className="ch-btn ch-btn--outline" onClick={() => navigate('/tiktok?tab=accounts')}>
              <ExternalLink size={15} /> Tinh chỉnh sâu ở Tool TikTok
            </button>
            <button type="button" className="ch-btn ch-btn--outline" onClick={() => navigate('/facebook?tab=sources')}>
              <ExternalLink size={15} /> Tinh chỉnh sâu ở Tool Facebook
            </button>
            <button type="button" className="ch-btn ch-btn--outline" onClick={() => navigate('/article?tab=sources')}>
              <ExternalLink size={15} /> Tinh chỉnh sâu ở Tool Bài Báo
            </button>
            <button type="button" className="ch-btn ch-btn--outline" onClick={() => navigate('/news-videos?tab=config')}>
              <ExternalLink size={15} /> Tinh chỉnh sâu ở Video Nhà Báo
            </button>
          </div>
        </article>
      )}
    </div>
  );
}
