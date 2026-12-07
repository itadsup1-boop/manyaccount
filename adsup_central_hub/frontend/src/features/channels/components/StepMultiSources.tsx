import { Newspaper, PlayCircle, Users, Video } from 'lucide-react';
import { useAuth } from '../../../context/AuthContext';
import {
  classifyFacebookUrls,
  splitUrlLines,
  type ChannelRegisterController,
} from '../useChannelRegisterController';

type Props = { controller: ChannelRegisterController };

export default function StepMultiSources({ controller }: Props) {
  const { isAdmin } = useAuth();
  const { sources, setSources } = controller;
  const tiktokUrls = splitUrlLines(sources.tiktok.urls);
  const fbSplit = classifyFacebookUrls(sources.facebook.urls);
  const articleUrls = splitUrlLines(sources.article.urls);

  return (
    <div className="ch-sources-grid">
      {/* 1. TikTok Matrix — đúng trường thật: limit + urls (khung/chữ kế thừa từ Bước 2) */}
      <article className={`ch-source-card ${sources.tiktok.enabled ? 'is-enabled' : ''}`}>
        <div className="ch-source-card__head">
          <div className="ch-source-title">
            <span className="ch-source-icon ch-source-icon--tiktok"><Video size={18} /></span>
            <div>
              <h3>Nguồn TikTok (Matrix Bot)</h3>
              <p>Gắn kênh TikTok nguồn vào <code>accounts.channels</code> (tự áp khung & bố cục chữ từ Bước 2).</p>
            </div>
          </div>
          <label className="ch-switch">
            <input
              type="checkbox"
              checked={sources.tiktok.enabled}
              onChange={(e) =>
                setSources({ ...sources, tiktok: { ...sources.tiktok, enabled: e.target.checked } })
              }
            />
            <span>{sources.tiktok.enabled ? 'Bật' : 'Tắt'}</span>
          </label>
        </div>

        {sources.tiktok.enabled && (
          <div className="ch-source-card__body">
            <label className="ch-field">
              <span>Giới hạn video / kênh nguồn (limit)</span>
              <input
                className="ch-input"
                type="number"
                min={1}
                max={20}
                value={sources.tiktok.limit_per_channel}
                onChange={(e) =>
                  setSources({
                    ...sources,
                    tiktok: { ...sources.tiktok, limit_per_channel: Math.max(1, Number(e.target.value) || 3) },
                  })
                }
              />
            </label>
            <label className="ch-field">
              <span>Danh sách link kênh TikTok nguồn (mỗi dòng 1 link)</span>
              <textarea
                className="ch-textarea"
                rows={4}
                value={sources.tiktok.urls}
                onChange={(e) =>
                  setSources({ ...sources, tiktok: { ...sources.tiktok, urls: e.target.value } })
                }
                placeholder={'https://www.tiktok.com/@kenh_nguon_1\nhttps://www.tiktok.com/@kenh_nguon_2'}
              />
              <small className="ch-hint">Đã nhận diện: <strong>{tiktokUrls.length}</strong> kênh TikTok nguồn</small>
            </label>
          </div>
        )}
      </article>

      {/* 2. Facebook Page & Group — đúng trường thật: max_video_age_hours + delogo + urls */}
      <article className={`ch-source-card ${sources.facebook.enabled ? 'is-enabled' : ''}`}>
        <div className="ch-source-card__head">
          <div className="ch-source-title">
            <span className="ch-source-icon ch-source-icon--fb"><Users size={18} /></span>
            <div>
              <h3>Nguồn Facebook (Page & Group)</h3>
              <p>Dán chung link Page hoặc Group — tự tách vào <code>facebook_sources</code> / <code>facebook_group_sources</code>.</p>
            </div>
          </div>
          <label className="ch-switch">
            <input
              type="checkbox"
              checked={sources.facebook.enabled}
              onChange={(e) =>
                setSources({ ...sources, facebook: { ...sources.facebook, enabled: e.target.checked } })
              }
            />
            <span>{sources.facebook.enabled ? 'Bật' : 'Tắt'}</span>
          </label>
        </div>

        {sources.facebook.enabled && (
          <div className="ch-source-card__body">
            <div className="ch-form-grid ch-form-grid--2">
              <label className="ch-field">
                <span>Tuổi video tối đa (max_video_age_hours)</span>
                <input
                  className="ch-input"
                  type="number"
                  min={1}
                  max={720}
                  value={sources.facebook.max_video_age_hours}
                  onChange={(e) =>
                    setSources({
                      ...sources,
                      facebook: {
                        ...sources.facebook,
                        max_video_age_hours: Math.max(1, Number(e.target.value) || 24),
                      },
                    })
                  }
                />
              </label>
              <label className="ch-field">
                <span>Xóa logo (delogo — để trống nếu tự động)</span>
                <input
                  className="ch-input"
                  value={sources.facebook.delogo}
                  onChange={(e) =>
                    setSources({ ...sources, facebook: { ...sources.facebook, delogo: e.target.value } })
                  }
                  placeholder="vd: x=10:y=10:w=120:h=40"
                />
              </label>
            </div>
            <label className="ch-field">
              <span>Danh sách URL Facebook Page / Group (mỗi dòng 1 link)</span>
              <textarea
                className="ch-textarea"
                rows={4}
                value={sources.facebook.urls}
                onChange={(e) =>
                  setSources({ ...sources, facebook: { ...sources.facebook, urls: e.target.value } })
                }
                placeholder={'https://www.facebook.com/tenpage/reels\nhttps://www.facebook.com/groups/tennhom'}
              />
              <div className="ch-badges-row">
                <span className="ch-badge ch-badge--blue">Page: {fbSplit.pages.length}</span>
                <span className="ch-badge ch-badge--purple">Group: {fbSplit.groups.length}</span>
              </div>
            </label>
          </div>
        )}
      </article>

      {/* 3. Article News — đúng trường thật: video_limit + urls */}
      <article className={`ch-source-card ${sources.article.enabled ? 'is-enabled' : ''}`}>
        <div className="ch-source-card__head">
          <div className="ch-source-title">
            <span className="ch-source-icon ch-source-icon--article"><Newspaper size={18} /></span>
            <div>
              <h3>Nguồn Bài Báo (Article)</h3>
              <p>Gắn URL chuyên mục báo (VnExpress, Dân Trí, Tuổi Trẻ...) vào bảng <code>article_sources</code>.</p>
            </div>
          </div>
          <label className="ch-switch">
            <input
              type="checkbox"
              checked={sources.article.enabled}
              onChange={(e) =>
                setSources({ ...sources, article: { ...sources.article, enabled: e.target.checked } })
              }
            />
            <span>{sources.article.enabled ? 'Bật' : 'Tắt'}</span>
          </label>
        </div>

        {sources.article.enabled && (
          <div className="ch-source-card__body">
            <label className="ch-field">
              <span>Giới hạn bài / chuyên mục (video_limit)</span>
              <input
                className="ch-input"
                type="number"
                min={1}
                max={20}
                value={sources.article.video_limit}
                onChange={(e) =>
                  setSources({
                    ...sources,
                    article: { ...sources.article, video_limit: Math.max(1, Number(e.target.value) || 3) },
                  })
                }
              />
            </label>
            <label className="ch-field">
              <span>Danh sách URL chuyên mục báo (mỗi dòng 1 link)</span>
              <textarea
                className="ch-textarea"
                rows={4}
                value={sources.article.urls}
                onChange={(e) =>
                  setSources({ ...sources, article: { ...sources.article, urls: e.target.value } })
                }
                placeholder={'https://vnexpress.net/so-hoa\nhttps://dantri.com.vn/suc-manh-so.htm'}
              />
              <small className="ch-hint">Đã nhận diện: <strong>{articleUrls.length}</strong> chuyên mục báo</small>
            </label>
          </div>
        )}
      </article>

      {/* 4. News Videos (VNE-GO / DT360 / Tuoi Tre Video) — Admin only */}
      {isAdmin && (
        <article className={`ch-source-card ${sources.vnego.enabled ? 'is-enabled' : ''}`}>
          <div className="ch-source-card__head">
            <div className="ch-source-title">
              <span className="ch-source-icon ch-source-icon--vnego"><PlayCircle size={18} /></span>
              <div>
                <h3>Video Nhà Báo (VNE-GO / Dân Trí DT360 / Tuổi Trẻ Video)</h3>
                <p>Tự động phân luồng video thời sự từ các báo lớn về kênh mới theo Luật định tuyến ở Bước 1.</p>
              </div>
            </div>
            <label className="ch-switch">
              <input
                type="checkbox"
                checked={sources.vnego.enabled}
                onChange={(e) =>
                  setSources({ ...sources, vnego: { enabled: e.target.checked } })
                }
              />
              <span>{sources.vnego.enabled ? 'Bật' : 'Tắt'}</span>
            </label>
          </div>

          {sources.vnego.enabled && (
            <div className="ch-source-card__body">
              <p className="ch-vnego-info">
                Khi bấm khởi tạo, kênh này sẽ tự động được thêm vào <code>enabled_channels</code> của{' '}
                <strong>Video Nhà Báo</strong> và nhận video khớp với danh mục / từ khóa mạnh đã khai báo ở Bước 1.3.
              </p>
            </div>
          )}
        </article>
      )}
    </div>
  );
}
