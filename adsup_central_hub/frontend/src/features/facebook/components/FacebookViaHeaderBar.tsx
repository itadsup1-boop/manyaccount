import { LogIn } from 'lucide-react';

interface FacebookViaHeaderStatusProps {
  aiProvider: string;
  onSetAiProvider: (provider: string) => void;
  onOpenGeminiChrome: () => void;
  uniqueChannels: string[];
  facebookAuth: any;
  selectedViaChannel: string;
  onSelectViaChannel: (channelId: string) => void;
  onFacebookLogin: () => void;
  onToggleCookieBox: () => void;
}

export function FacebookViaHeaderStatus({
  aiProvider,
  onSetAiProvider,
  onOpenGeminiChrome,
  uniqueChannels,
  facebookAuth,
  selectedViaChannel,
  onSelectViaChannel,
  onFacebookLogin,
  onToggleCookieBox,
}: FacebookViaHeaderStatusProps) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
      <div style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', background: 'rgba(255,255,255,0.06)', borderRadius: '8px', padding: '4px 8px' }}>
        <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-secondary)' }}>🤖 AI Engine:</span>
        <button
          type="button"
          className={`tiktok-btn ${aiProvider === 'chatgpt' ? 'tiktok-btn--primary' : 'tiktok-btn--outline'}`}
          style={{ padding: '3px 10px', fontSize: '12px', borderRadius: '6px' }}
          onClick={() => onSetAiProvider('chatgpt')}
        >
          ChatGPT
        </button>
        <button
          type="button"
          className={`tiktok-btn ${aiProvider === 'gemini' ? 'tiktok-btn--primary' : 'tiktok-btn--outline'}`}
          style={{ padding: '3px 10px', fontSize: '12px', borderRadius: '6px' }}
          onClick={() => onSetAiProvider('gemini')}
        >
          Gemini (Web)
        </button>
      </div>
      <button className="tiktok-btn tiktok-btn--outline" onClick={onOpenGeminiChrome} title="Đăng nhập Gemini Web">
        🌐 Gemini Web
      </button>
      <div style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', background: 'rgba(255,255,255,0.06)', borderRadius: '8px', padding: '4px 8px' }}>
        <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-secondary)' }}>👤 Via Kênh:</span>
        <select
          className="tiktok-select"
          style={{ padding: '3px 8px', fontSize: '12px', borderRadius: '6px', minWidth: '175px', height: '28px' }}
          value={selectedViaChannel}
          onChange={(e) => onSelectViaChannel(e.target.value)}
        >
          <option value="">
            {facebookAuth.channel_vias?.['']?.logged_in ? '🟢' : '⚪'} Via Chung (Mặc định)
          </option>
          {uniqueChannels.map((ch) => {
            const hasOwnVia = facebookAuth.channel_vias?.[ch]?.logged_in;
            const uid = facebookAuth.channel_vias?.[ch]?.c_user;
            return (
              <option key={ch} value={ch}>
                {hasOwnVia ? `🟢 ${ch}${uid ? ` (${uid})` : ''}` : `⚪ ${ch} (Dùng Via chung)`}
              </option>
            );
          })}
        </select>
        <span className={`facebook-auth-badge ${facebookAuth.logged_in ? 'is-logged-in' : 'is-logged-out'}`}>
          {facebookAuth.logged_in
            ? selectedViaChannel && !facebookAuth.has_own_via
              ? `Dùng Via Chung${facebookAuth.c_user ? ` (${facebookAuth.c_user})` : ''}`
              : `Đã login Via${facebookAuth.c_user ? ` (${facebookAuth.c_user})` : ''}`
            : 'Chưa đăng nhập Facebook'}
        </span>
        <button className="tiktok-btn tiktok-btn--outline" style={{ padding: '4px 10px', fontSize: '12px' }} onClick={onFacebookLogin}>
          <LogIn size={14} aria-hidden="true" /> Mở Via
        </button>
        <button
          className="tiktok-btn tiktok-btn--outline"
          style={{ padding: '4px 10px', fontSize: '12px' }}
          onClick={onToggleCookieBox}
        >
          🍪 Dán Cookie Via
        </button>
      </div>
    </div>
  );
}

interface FacebookViaCookieBoxProps {
  selectedViaChannel: string;
  viaCookieText: string;
  onChangeViaCookieText: (value: string) => void;
  onImportCookies: () => void;
  onClose: () => void;
}

export function FacebookViaCookieBox({
  selectedViaChannel,
  viaCookieText,
  onChangeViaCookieText,
  onImportCookies,
  onClose,
}: FacebookViaCookieBoxProps) {
  return (
    <div
      className="tiktok-card"
      style={{
        marginBottom: '1rem',
        padding: '1rem',
        border: '1px solid rgba(24, 119, 242, 0.45)',
        background: 'rgba(24, 119, 242, 0.08)',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem', flexWrap: 'wrap', gap: '8px' }}>
        <div>
          <strong style={{ color: '#60a5fa', fontSize: '0.95rem' }}>
            🍪 Nạp Cookie Via Facebook cho: {selectedViaChannel ? `Kênh [${selectedViaChannel}]` : 'Via Chung (Mặc định)'}
          </strong>
          <p style={{ margin: '2px 0 0', fontSize: '0.8rem', color: 'var(--tiktok-subtle)' }}>
            Hỗ trợ chuỗi <code>c_user=...; xs=...</code>, định dạng mua Via <code>UID|PASS|2FA|c_user=...; xs=...</code>, JSON (J2Team/Cookie-Editor) hoặc Netscape. Mỗi kênh có thể gắn 1 Via riêng để tham gia các Group đúng chủ đề của kênh đó.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button className="tiktok-btn tiktok-btn--primary" onClick={onImportCookies}>
            💾 Lưu Cookie Via
          </button>
          <button className="tiktok-btn tiktok-btn--outline" onClick={onClose}>
            Đóng
          </button>
        </div>
      </div>
      <textarea
        className="tiktok-textarea"
        rows={3}
        placeholder="Dán Cookie Via vào đây (VD: c_user=1000...; xs=...; datr=... hoặc UID|PASS|2FA|c_user=...; xs=...)"
        value={viaCookieText}
        onChange={(e) => onChangeViaCookieText(e.target.value)}
        style={{ fontFamily: 'monospace', fontSize: '0.82rem' }}
      />
    </div>
  );
}
