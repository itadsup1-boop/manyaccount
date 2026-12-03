import { useState } from 'react';
import { Key } from 'lucide-react';

interface ArticleChromeTabProps {
  uniqueChannels: string[];
  onOpenGeminiChrome: () => void;
  onOpenChrome: (channel: string) => void;
  onImportCookies: (channel: string, rawCookies: string) => void;
}

export function ArticleChromeTab({
  uniqueChannels,
  onOpenGeminiChrome,
  onOpenChrome,
  onImportCookies,
}: ArticleChromeTabProps) {
  const [chromeChannel, setChromeChannel] = useState('-- Chọn kênh để đăng nhập ChatGPT --');
  const [cookieText, setCookieText] = useState('');

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      <div className="card">
        <h3>🌐 Quản lý Trình duyệt Gemini Web (Dùng chung)</h3>
        <p style={{ color: 'var(--text-secondary)', marginTop: '0.5rem', fontSize: '0.85rem' }}>
          Đăng nhập tài khoản Google trên Gemini Web 1 lần duy nhất cho toàn hệ thống.
        </p>
        <div style={{ marginTop: '1rem' }}>
          <button className="btn btn-primary" onClick={onOpenGeminiChrome}>
            <Key size={18} /> Mở Gemini Web Đăng Nhập
          </button>
        </div>
      </div>

      <div className="card">
        <h3>🌐 Quản lý Trình duyệt ChatGPT cho Article</h3>
        <p style={{ color: 'var(--text-secondary)', marginTop: '0.5rem', fontSize: '0.85rem' }}>
          Profile Chrome Article riêng theo từng kênh, không dùng chung với Facebook hoặc TikTok.
        </p>
        <div className="form-row" style={{ marginTop: '1.5rem' }}>
          <div className="form-group" style={{ flex: 1 }}>
            <select
              id="chromeChannelSelect"
              className="form-select"
              value={chromeChannel}
              onChange={(e) => setChromeChannel(e.target.value)}
            >
              <option>-- Chọn kênh để đăng nhập ChatGPT --</option>
              {uniqueChannels.map((ch) => (
                <option key={ch} value={ch}>
                  {ch}
                </option>
              ))}
            </select>
          </div>
          <div className="form-group">
            <button className="btn btn-success" onClick={() => onOpenChrome(chromeChannel)}>
              <Key size={18} /> Mở Chrome Article
            </button>
          </div>
        </div>
        <div style={{ marginTop: '1.25rem', borderTop: '1px solid var(--border)', paddingTop: '1rem' }}>
          <label className="form-label" style={{ display: 'block', marginBottom: '0.5rem' }}>
            🍪 Hoặc dán trực tiếp Cookie ChatGPT cho kênh đang chọn (JSON từ Cookie-Editor / J2Team / EditThisCookie — không cần cài extension):
          </label>
          <textarea
            id="articleCookieTextarea"
            className="form-input"
            rows={5}
            value={cookieText}
            onChange={(e) => setCookieText(e.target.value)}
            placeholder='[{"domain": ".chatgpt.com", "name": "__Secure-next-auth.session-token", "value": "..."}]'
            style={{ width: '100%', fontFamily: 'monospace', fontSize: '0.8rem' }}
          />
          <div style={{ marginTop: '0.75rem', display: 'flex', justifyContent: 'flex-end' }}>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => onImportCookies(chromeChannel, cookieText)}
            >
              🍪 Nạp Cookie trực tiếp vào Kênh
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
