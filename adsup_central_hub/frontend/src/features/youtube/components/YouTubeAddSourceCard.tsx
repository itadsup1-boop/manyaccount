import { Check, Clock, Plus } from 'lucide-react';
import { EDIT_MODES_CATALOG } from '../../../components/editors/editModesCatalog';
import { LOOKBACK_PRESETS } from '../types';
import type { YouTubeController } from '../useYouTubeController';

interface YouTubeAddSourceCardProps {
  ctrl: YouTubeController;
}

export default function YouTubeAddSourceCard({ ctrl }: YouTubeAddSourceCardProps) {
  return (
    <section className="yt-card" aria-labelledby="yt-add-heading">
      <div className="yt-card__head">
        <div>
          <h2 id="yt-add-heading" className="yt-card__title">
            <Plus size={17} color="#dc2626" /> Thêm kênh YouTube nguồn (tự vào tab /shorts)
          </h2>
          <p className="yt-card__sub">
            Dán link kênh bất kỳ (VD <code>https://www.youtube.com/@TenKenh</code>) — mặc định quét <strong>thuần theo số lượng</strong> và <strong>chia đều cho tất cả {ctrl.allChannels.length} kênh</strong>. Sau này có nhiều nguồn chỉ cần tick phân chia lại từng kênh.
          </p>
        </div>
      </div>

      <form onSubmit={(e) => void ctrl.handleAddSource(e)}>
        <div className="yt-form-grid">
          <div className="yt-field">
            <label htmlFor="yt-url-input">Link kênh YouTube *</label>
            <input
              id="yt-url-input"
              type="text"
              className="form-input"
              required
              placeholder="https://www.youtube.com/@TenKenh hoặc @TenKenh"
              value={ctrl.channelUrl}
              onChange={(e) => ctrl.setChannelUrl(e.target.value)}
            />
          </div>

          <div className="yt-field">
            <label htmlFor="yt-name-input">Tên gợi nhớ (tùy chọn)</label>
            <input
              id="yt-name-input"
              type="text"
              className="form-input"
              placeholder="Tự lấy theo tên kênh YT"
              value={ctrl.sourceName}
              onChange={(e) => ctrl.setSourceName(e.target.value)}
            />
          </div>

          <div className="yt-field">
            <label htmlFor="yt-limit-input">Số video MỚI / lượt</label>
            <input
              id="yt-limit-input"
              type="number"
              min={1}
              max={200}
              className="form-input"
              value={ctrl.maxVideosPerRun}
              onChange={(e) =>
                ctrl.setMaxVideosPerRun(Math.max(1, Math.min(200, Number(e.target.value) || 10)))
              }
            />
          </div>

          <div className="yt-field">
            <label htmlFor="yt-mode-select">Dạng Edit video</label>
            <select
              id="yt-mode-select"
              className="form-select"
              value={ctrl.editMode}
              onChange={(e) => ctrl.setEditMode(e.target.value)}
            >
              <option value="hook_then_original">Hook + Tiếng gốc (Mặc định YouTube)</option>
              {EDIT_MODES_CATALOG.filter(
                (m) => m.id !== 'article_news' && m.id !== 'hook_then_original',
              ).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.shortName}
                </option>
              ))}
              <option value="auto">Theo Studio của từng kênh</option>
            </select>
          </div>
        </div>

        <div className="yt-options-row">
          <div className="yt-pill-group" role="group" aria-label="Phạm vi thời gian quét">
            <span className="yt-pill-label">
              <Clock size={13} style={{ verticalAlign: '-2px' }} /> Quét Shorts trong:
            </span>
            {LOOKBACK_PRESETS.map((p) => (
              <button
                key={p.days}
                type="button"
                className={`yt-choice-pill ${ctrl.lookbackDays === p.days ? 'active' : ''}`}
                onClick={() => ctrl.setLookbackDays(p.days)}
              >
                {p.label}
              </button>
            ))}
          </div>

          <div className="yt-pill-group" role="group" aria-label="Cách chia video cho các kênh">
            <span className="yt-pill-label">Cách chia:</span>
            <button
              type="button"
              className={`yt-choice-pill ${ctrl.distributionMode === 'round_robin' ? 'active' : ''}`}
              onClick={() => ctrl.setDistributionMode('round_robin')}
            >
              Chia đều luân phiên (mỗi kênh video khác nhau)
            </button>
            <button
              type="button"
              className={`yt-choice-pill ${ctrl.distributionMode === 'auto_route' ? 'active' : ''}`}
              onClick={() => ctrl.setDistributionMode('auto_route')}
              title="Tự động phân tích nội dung video để đẩy vào đúng kênh chuyên ngành (tin thời sự/tổng hợp vào Adsupnews)"
            >
              Tự chia theo đúng chủ đề kênh (tránh lệch chủ đề)
            </button>
            <button
              type="button"
              className={`yt-choice-pill ${ctrl.distributionMode === 'broadcast' ? 'active' : ''}`}
              onClick={() => ctrl.setDistributionMode('broadcast')}
            >
              Up cùng 1 video lên tất cả kênh (riêng Frame/Voice)
            </button>
          </div>
        </div>

        <div className="yt-options-row" style={{ marginTop: '0.65rem', paddingTop: '0.65rem' }}>
          <div className="yt-pill-group">
            <span className="yt-pill-label">Kênh đích nhận bài:</span>
            <button
              type="button"
              className={`yt-choice-pill ${ctrl.targetScope === 'all' ? 'active' : ''}`}
              onClick={() => ctrl.setTargetScope('all')}
            >
              Tất cả các kênh ({ctrl.allChannels.length} kênh)
            </button>
            <button
              type="button"
              className={`yt-choice-pill ${ctrl.targetScope === 'custom' ? 'active' : ''}`}
              onClick={() => ctrl.setTargetScope('custom')}
            >
              Chọn riêng từng kênh
            </button>
          </div>

          <button type="submit" className="btn btn-primary" disabled={ctrl.submitting}>
            <Plus size={16} />
            {ctrl.submitting ? 'Đang thêm...' : 'Thêm nguồn YouTube Shorts'}
          </button>
        </div>

        {ctrl.targetScope === 'custom' && (
          <div className="yt-channel-picker" role="group" aria-label="Chọn kênh nhận bài">
            {ctrl.allChannels.map((ch) => {
              const isSel = ctrl.selectedChannels.includes(ch);
              return (
                <button
                  key={ch}
                  type="button"
                  className={`yt-ch-chip ${isSel ? 'selected' : ''}`}
                  onClick={() =>
                    ctrl.setSelectedChannels((prev) =>
                      prev.includes(ch) ? prev.filter((x) => x !== ch) : [...prev, ch],
                    )
                  }
                >
                  {isSel && <Check size={12} />} @{ch}
                </button>
              );
            })}
          </div>
        )}
      </form>
    </section>
  );
}
