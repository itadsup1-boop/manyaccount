import { KeyRound, Trash2 } from 'lucide-react';
import type { YouTubeCookieStatus } from '../types';

interface YouTubeCookiesPanelProps {
  cookieStatus: YouTubeCookieStatus | null;
  rawCookieText: string;
  savingCookies: boolean;
  onChangeText: (val: string) => void;
  onSave: () => void;
  onDelete: () => void;
  onClose: () => void;
}

export default function YouTubeCookiesPanel({
  cookieStatus,
  rawCookieText,
  savingCookies,
  onChangeText,
  onSave,
  onDelete,
  onClose,
}: YouTubeCookiesPanelProps) {
  return (
    <section className="yt-card" aria-label="Cấu hình Cookie YouTube chống chặn Bot">
      <div className="yt-card__head">
        <div>
          <h2 className="yt-card__title">
            <KeyRound size={16} color="#b45309" /> Cookie YouTube (Chống lỗi &ldquo;Sign in to confirm you&apos;re not a bot&rdquo;)
          </h2>
          <p className="yt-card__sub">
            Mở <code>youtube.com</code> đã đăng nhập (nên dùng 1 tài khoản phụ ở cửa sổ ẩn danh rồi đóng tab sau khi xuất) → xuất bằng <strong>Cookie-Editor (Export JSON)</strong> hoặc <strong>Get cookies.txt LOCALLY</strong> → dán vào ô bên dưới.
          </p>
        </div>
        {cookieStatus?.has_cookies && (
          <button type="button" className="btn btn-danger" onClick={onDelete}>
            <Trash2 size={14} /> Xóa Cookie cũ
          </button>
        )}
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
        <textarea
          className="form-input"
          rows={5}
          aria-label="Nội dung Cookie YouTube (JSON hoặc Netscape cookies.txt)"
          placeholder='Dán mảng JSON từ Cookie-Editor ([{"domain": ".youtube.com", ...}]) hoặc nội dung file cookies.txt tại đây...'
          value={rawCookieText}
          onChange={(e) => onChangeText(e.target.value)}
          style={{ fontFamily: 'monospace', fontSize: '0.78rem', resize: 'vertical' }}
        />
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
          <span style={{ fontSize: '0.78rem', color: '#475569' }}>
            {cookieStatus?.has_cookies
              ? `Đang lưu ${cookieStatus.cookie_count} cookie (${cookieStatus.has_auth_cookie ? 'có phiên đăng nhập YouTube' : 'chưa thấy cookie đăng nhập'})`
              : 'Chưa có Cookie YouTube — nếu gặp video giới hạn đăng nhập hãy dán vào đây.'}
          </span>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button type="button" className="btn btn-ghost" onClick={onClose}>
              Đóng
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={savingCookies || !rawCookieText.trim()}
              onClick={onSave}
            >
              <KeyRound size={14} /> {savingCookies ? 'Đang lưu...' : 'Lưu Cookie YouTube'}
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}
