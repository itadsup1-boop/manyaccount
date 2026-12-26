import { useState } from 'react';
import { Monitor, Copy, Cookie, FolderOpen, HardDrive, Layers, LogIn, Trash2 } from 'lucide-react';
import type { ChromeProfile } from '../types';
import ProfileStatusBadge from './ProfileStatusBadge';

const formatSize = (bytes: number) => `${(bytes / 1024 ** 2).toFixed(1)} MB`;
const formatDate = (value: string | null) =>
  value
    ? new Intl.DateTimeFormat('vi-VN', { dateStyle: 'medium', timeStyle: 'short' }).format(
        new Date(value),
      )
    : 'Chưa xác định';

interface Props {
  profile: ChromeProfile | null;
  busy: boolean;
  onOpen: () => void;
  onClone: () => void;
  onQuickCloneNonArticle?: () => void;
  onImportCookies?: (rawCookies: string, syncNonArticle: boolean) => Promise<boolean>;
  onDelete: () => void;
}

export default function ChromeProfileDetails({
  profile,
  busy,
  onOpen,
  onClone,
  onQuickCloneNonArticle,
  onImportCookies,
  onDelete,
}: Props) {
  const [showCookieBox, setShowCookieBox] = useState(false);
  const [cookieText, setCookieText] = useState('');
  const [syncNonArticleOnImport, setSyncNonArticleOnImport] = useState(true);
  if (!profile) {
    return (
      <section className="cpm-details cpm-details--empty">
        <Monitor size={34} />
        <h3>Chọn một profile</h3>
        <p>Thông tin nguồn sử dụng và thao tác nhân bản sẽ hiển thị tại đây.</p>
      </section>
    );
  }

  return (
    <section className="cpm-details">
      <div className="cpm-details__heading">
        <span className="cpm-details__icon">
          <Monitor size={26} />
        </span>
        <div>
          <span>{profile.source_label}</span>
          <h3>
            {profile.is_shared
              ? `${profile.name} (Profile Gốc)`
              : `@${profile.channel || profile.name}`}
          </h3>
        </div>
        <ProfileStatusBadge status={profile.status} />
      </div>

      {/* Explicit Tool / Source Usage Box */}
      <div className="cpm-usage-box">
        <div className="cpm-usage-box__header">
          <Layers size={15} />
          <strong>Profile Chrome này phục vụ các Tool / Nguồn nào?</strong>
        </div>
        {profile.used_by_tools && profile.used_by_tools.length > 0 && (
          <div className="cpm-tool-tags cpm-tool-tags--lg">
            {profile.used_by_tools.map((tool) => (
              <span key={tool} className="cpm-tool-tag cpm-tool-tag--lg">
                {tool}
              </span>
            ))}
          </div>
        )}
        {profile.role_description && (
          <p className="cpm-usage-box__desc">{profile.role_description}</p>
        )}
      </div>

      <div className="cpm-details__grid">
        <div>
          <span>Tên thư mục</span>
          <strong>{profile.name}</strong>
        </div>
        <div>
          <span>Dung lượng (càng lớn càng đủ cookie đã đăng nhập)</span>
          <strong>
            <HardDrive size={15} />
            {formatSize(profile.size_bytes)}
          </strong>
        </div>
        <div>
          <span>Phiên đăng nhập</span>
          <strong>
            {profile.has_session ? 'Có dữ liệu phiên' : 'Chưa có dữ liệu phiên'}
          </strong>
        </div>
        <div>
          <span>Lần dùng gần nhất</span>
          <strong>{formatDate(profile.last_used_at)}</strong>
        </div>
      </div>

      <div className="cpm-path">
        <FolderOpen size={15} />
        <code>{profile.path}</code>
      </div>

      <div className="cpm-note">
        <strong>Mẹo nhân bản nhanh:</strong> Chọn bất kỳ profile nào đã đăng nhập sẵn (ví dụ các
        profile ~150–190 MB) rồi bấm <strong>“Nhân bản sang profile khác”</strong> để tích chọn
        ghi đè sang 1 hoặc toàn bộ các kênh/nguồn còn lại (kể cả từ luồng Video sang Bài Báo AI).
      </div>

      <div className="cpm-actions">
        <button
          type="button"
          className="cpm-btn cpm-btn--primary"
          onClick={onOpen}
          disabled={busy || profile.is_running}
        >
          <LogIn size={16} />
          Mở và đăng nhập (Chromium chuẩn)
        </button>
        {onImportCookies && profile.auth_family === 'chatgpt' && (
          <button
            type="button"
            className="cpm-btn"
            onClick={() => setShowCookieBox((v) => !v)}
            disabled={busy || profile.is_running}
          >
            <Cookie size={16} />
            Dán Cookie JSON
          </button>
        )}
        <button
          type="button"
          className="cpm-btn"
          onClick={onClone}
          disabled={busy || profile.is_running || !profile.can_clone}
          title={
            profile.is_running
              ? 'Hãy đóng trình duyệt đang chạy trên profile này trước khi nhân bản'
              : !profile.can_clone
                ? 'Nguồn này dùng profile cố định'
                : undefined
          }
        >
          <Copy size={16} />
          Chọn profile để nhân bản...
        </button>
        {onQuickCloneNonArticle && profile.auth_family === 'chatgpt' && (
          <button
            type="button"
            className="cpm-btn"
            onClick={onQuickCloneNonArticle}
            disabled={busy || profile.is_running || !profile.can_clone}
            title="Chép phiên đăng nhập của profile này sang toàn bộ kênh của FB, YouTube Shorts, TikTok, Nhà Báo & TeleBot (giữ nguyên không đụng tới Tool Bài Báo AI)"
          >
            <Copy size={16} />
            Nhân bản tất cả nguồn (trừ Bài Báo)
          </button>
        )}
        <button
          type="button"
          className="cpm-btn cpm-btn--danger"
          onClick={onDelete}
          disabled={busy || profile.is_running}
        >
          <Trash2 size={16} />
          Xóa profile
        </button>
      </div>

      {showCookieBox && onImportCookies && profile.auth_family === 'chatgpt' && (
        <div className="cpm-usage-box" style={{ marginTop: 14 }}>
          <div className="cpm-usage-box__header">
            <Cookie size={15} />
            <strong>Dán Cookie ChatGPT (JSON từ Cookie-Editor hoặc Netscape)</strong>
          </div>
          <textarea
            rows={4}
            value={cookieText}
            onChange={(e) => setCookieText(e.target.value)}
            placeholder='[{"domain": ".chatgpt.com", "name": "__Secure-next-auth.session-token.0", ...}]'
            style={{
              width: '100%',
              marginTop: 8,
              padding: '8px 10px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              fontFamily: 'monospace',
              fontSize: 12,
              boxSizing: 'border-box',
            }}
          />
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 10,
              marginTop: 8,
            }}
          >
            <label
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                fontSize: 12,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              <input
                type="checkbox"
                checked={syncNonArticleOnImport}
                onChange={(e) => setSyncNonArticleOnImport(e.target.checked)}
              />
              Nhân bản luôn sang tất cả nguồn Video (trừ Bài Báo)
            </label>
            <button
              type="button"
              className="cpm-btn cpm-btn--primary"
              disabled={busy || !cookieText.trim()}
              onClick={async () => {
                const ok = await onImportCookies(cookieText, syncNonArticleOnImport);
                if (ok) {
                  setCookieText('');
                  setShowCookieBox(false);
                }
              }}
            >
              Nạp Cookie chuẩn Playwright
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
