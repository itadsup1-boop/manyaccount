import { CheckCircle2, ExternalLink, RefreshCw, XCircle } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import type { ChannelRegisterController } from '../useChannelRegisterController';

type Props = {
  controller: ChannelRegisterController;
  onSelectForEdit: (channelId: string) => void;
};

export default function RegisteredChannelsTab({ controller, onSelectForEdit }: Props) {
  const navigate = useNavigate();
  const { registered, loading, reload } = controller;

  return (
    <article className="ch-card">
      <div className="ch-card__header">
        <div>
          <h3>Danh sách toàn bộ Kênh đã đăng ký ({registered.length})</h3>
          <p>
            Theo dõi nhanh mức độ đồng bộ của từng kênh trên cả 4 nguồn. Bấm vào nguồn bất kỳ để mở màn hình sửa chi tiết nhất.
          </p>
        </div>
        <button type="button" className="ch-btn ch-btn--outline" onClick={() => void reload()} disabled={loading}>
          <RefreshCw size={15} /> Làm mới
        </button>
      </div>

      <div className="ch-table-wrap">
        <table className="ch-table">
          <thead>
            <tr>
              <th>Kênh</th>
              <th>Tài nguyên nền</th>
              <th>TikTok</th>
              <th>Facebook</th>
              <th>Bài Báo</th>
              <th>VNE-GO</th>
              <th>Mở sửa sâu / Nạp lại mẫu</th>
            </tr>
          </thead>
          <tbody>
            {registered.map((ch) => (
              <tr key={ch.channel_id}>
                <td>
                  <div className="ch-cell-main">
                    <strong>{ch.channel_id}</strong>
                    <small>{ch.label !== ch.channel_id ? ch.label : (ch.email || 'Chưa có email')}</small>
                  </div>
                </td>
                <td>
                  <div className="ch-badges-row">
                    <span className={`ch-badge ${ch.has_config ? 'ch-badge--ok' : 'ch-badge--muted'}`}>Config</span>
                    <span className={`ch-badge ${ch.has_voice ? 'ch-badge--ok' : 'ch-badge--muted'}`}>Voice</span>
                    <span className={`ch-badge ${ch.has_frame_intro ? 'ch-badge--ok' : 'ch-badge--muted'}`}>Frame</span>
                    <span className={`ch-badge ${ch.has_editorial ? 'ch-badge--ok' : 'ch-badge--muted'}`}>Editorial</span>
                    <span className={`ch-badge ${ch.has_routing ? 'ch-badge--ok' : 'ch-badge--muted'}`}>Router</span>
                  </div>
                </td>
                <td>
                  {ch.has_account ? (
                    <span className="ch-badge ch-badge--green">
                      {ch.account_active ? 'Bật' : 'Tắt'} · {ch.tiktok_source_count} nguồn
                    </span>
                  ) : (
                    <span className="ch-badge ch-badge--muted">Chưa tạo</span>
                  )}
                </td>
                <td>
                  <span className="ch-badge ch-badge--blue">
                    {ch.fb_page_count} Page / {ch.fb_group_count} Group
                  </span>
                </td>
                <td>
                  <span className="ch-badge ch-badge--purple">{ch.article_source_count} chuyên mục</span>
                </td>
                <td>
                  {ch.vnego_enabled ? (
                    <span className="ch-inline-ok"><CheckCircle2 size={15} /> Bật</span>
                  ) : (
                    <span className="ch-inline-muted"><XCircle size={15} /> Tắt</span>
                  )}
                </td>
                <td>
                  <div className="ch-action-links">
                    <button type="button" className="ch-link-btn" onClick={() => onSelectForEdit(ch.channel_id)}>
                      Cập nhật đa nguồn
                    </button>
                    <button type="button" className="ch-link-btn" onClick={() => navigate('/tiktok?tab=channels')}>
                      TikTok <ExternalLink size={12} />
                    </button>
                    <button type="button" className="ch-link-btn" onClick={() => navigate('/facebook?tab=sources')}>
                      FB <ExternalLink size={12} />
                    </button>
                    <button type="button" className="ch-link-btn" onClick={() => navigate('/article?tab=sources')}>
                      Báo <ExternalLink size={12} />
                    </button>
                    <button type="button" className="ch-link-btn" onClick={() => navigate('/news-videos?tab=config')}>
                      VNE <ExternalLink size={12} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
            {!registered.length && (
              <tr>
                <td colSpan={7} className="ch-table-empty">Chưa có kênh nào được đăng ký.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </article>
  );
}
