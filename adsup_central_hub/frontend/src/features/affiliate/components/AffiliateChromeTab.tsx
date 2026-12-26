import { useState } from 'react';
import {
  CheckCircle2,
  Clock,
  Cookie,
  ExternalLink,
  HardDrive,
  MonitorPlay,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
} from 'lucide-react';
import type { AffiliateChromeProfile } from '../types';

interface AffiliateChromeTabProps {
  profiles: AffiliateChromeProfile[];
  isLoading: boolean;
  notice: string;
  onRefresh: () => void;
  onOpenProfile: (profileId: string, url?: string) => void;
  onImportCookies: (profileId: string, cookiesJson: string) => Promise<boolean>;
  onResetProfile: (profileId: string) => void;
}

export function AffiliateChromeTab({
  profiles,
  isLoading,
  notice,
  onRefresh,
  onOpenProfile,
  onImportCookies,
  onResetProfile,
}: AffiliateChromeTabProps) {
  const [cookieOpenFor, setCookieOpenFor] = useState<string | null>(null);
  const [cookieDraft, setCookieDraft] = useState<string>('');
  const [isImporting, setIsImporting] = useState<boolean>(false);
  const [confirmResetId, setConfirmResetId] = useState<string | null>(null);

  const handleSubmitCookie = async (profileId: string) => {
    if (!cookieDraft.trim()) return;
    setIsImporting(true);
    try {
      const ok = await onImportCookies(profileId, cookieDraft);
      if (ok) {
        setCookieDraft('');
        setCookieOpenFor(null);
      }
    } finally {
      setIsImporting(false);
    }
  };

  return (
    <div className="tab-pane-content">
      <div className="clean-white-card" style={{ padding: '18px' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '12px',
            paddingBottom: '14px',
            borderBottom: '1px solid var(--border)',
          }}
        >
          <div>
            <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px' }}>
              <MonitorPlay size={18} /> Quản Lý Phiên Chrome Affiliate (Google Flow & Grok AI)
            </h3>
            <p style={{ margin: '4px 0 0', fontSize: '13px', color: 'var(--text-secondary)' }}>
              Đăng nhập trực tiếp trên Chrome thật hoặc dán Cookie JSON cho từng nền tảng. Google Flow dùng profile riêng, không phụ thuộc Nano Banana.
            </p>
          </div>
          <button
            type="button"
            onClick={onRefresh}
            disabled={isLoading}
            style={{
              padding: '8px 14px',
              borderRadius: '6px',
              border: '1px solid var(--border)',
              background: '#ffffff',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              fontSize: '13px',
              fontWeight: 600,
            }}
          >
            <RefreshCw size={14} className={isLoading ? 'animate-spin' : ''} /> Quét Lại Trạng Thái
          </button>
        </div>

        {notice && (
          <div
            style={{
              marginTop: '12px',
              padding: '8px 12px',
              borderRadius: '6px',
              backgroundColor: '#fef3c7',
              color: '#92400e',
              fontSize: '13px',
              fontWeight: 600,
            }}
          >
            ⚡ {notice}
          </div>
        )}

        <div
          style={{
            marginTop: '16px',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))',
            gap: '16px',
          }}
        >
          {profiles.map((prof) => {
            const isFlow = prof.id === 'google_flow';
            const badgeStyle =
              prof.status === 'ready'
                ? { bg: '#dcfce7', color: '#166534', text: 'Đã đăng nhập' }
                : prof.status === 'in_use'
                  ? { bg: '#ede9fe', color: '#5b21b6', text: 'Đang mở Chrome' }
                  : { bg: '#fef3c7', color: '#92400e', text: 'Chưa đăng nhập' };

            return (
              <div
                key={prof.id}
                style={{
                  border: '1px solid var(--border)',
                  borderRadius: '10px',
                  padding: '16px',
                  backgroundColor: '#ffffff',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '12px',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '10px' }}>
                  <div>
                    <div style={{ fontSize: '15px', fontWeight: 700, color: 'var(--text-primary)' }}>
                      {prof.label}
                    </div>
                    <div style={{ fontSize: '12px', color: 'var(--text-secondary)', marginTop: '3px' }}>
                      {prof.subtitle}
                    </div>
                  </div>
                  <span
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '5px',
                      padding: '4px 10px',
                      borderRadius: '999px',
                      fontSize: '12px',
                      fontWeight: 700,
                      whiteSpace: 'nowrap',
                      backgroundColor: badgeStyle.bg,
                      color: badgeStyle.color,
                    }}
                  >
                    {prof.status === 'ready' ? (
                      <CheckCircle2 size={13} />
                    ) : prof.status === 'in_use' ? (
                      <Clock size={13} />
                    ) : (
                      <ShieldAlert size={13} />
                    )}
                    {badgeStyle.text}
                  </span>
                </div>

                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: '1fr 1fr',
                    gap: '8px',
                    padding: '10px',
                    borderRadius: '8px',
                    backgroundColor: '#f8fafc',
                    fontSize: '12px',
                    color: 'var(--text-secondary)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <HardDrive size={13} />
                    <span>Dung lượng: <strong>{prof.size_mb} MB</strong></span>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <Clock size={13} />
                    <span>Gần nhất: <strong>{prof.last_used || 'Chưa dùng'}</strong></span>
                  </div>
                  <div style={{ gridColumn: '1 / -1', wordBreak: 'break-all' }}>
                    URL: <code style={{ fontSize: '11px' }}>{prof.login_url}</code>
                  </div>
                  <div style={{ gridColumn: '1 / -1', wordBreak: 'break-all', opacity: 0.8 }}>
                    Thư mục: <code style={{ fontSize: '11px' }}>{prof.path}</code>
                  </div>
                </div>

                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                  <button
                    type="button"
                    disabled={prof.in_use}
                    onClick={() => onOpenProfile(prof.id, prof.login_url)}
                    style={{
                      padding: '8px 14px',
                      borderRadius: '6px',
                      border: 'none',
                      backgroundColor: isFlow ? '#0f766e' : '#2563eb',
                      color: '#ffffff',
                      fontWeight: 600,
                      fontSize: '13px',
                      cursor: prof.in_use ? 'not-allowed' : 'pointer',
                      opacity: prof.in_use ? 0.55 : 1,
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '6px',
                    }}
                  >
                    <ExternalLink size={14} /> {prof.in_use ? 'Đang mở...' : 'Mở Chrome & Đăng nhập'}
                  </button>

                  <button
                    type="button"
                    disabled={prof.in_use}
                    onClick={() => {
                      setCookieOpenFor(cookieOpenFor === prof.id ? null : prof.id);
                      setCookieDraft('');
                    }}
                    style={{
                      padding: '8px 12px',
                      borderRadius: '6px',
                      border: '1px solid var(--border)',
                      backgroundColor: '#ffffff',
                      color: 'var(--text-primary)',
                      fontWeight: 600,
                      fontSize: '13px',
                      cursor: prof.in_use ? 'not-allowed' : 'pointer',
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '6px',
                    }}
                  >
                    <Cookie size={14} /> Dán Cookie JSON
                  </button>

                  {confirmResetId === prof.id ? (
                    <button
                      type="button"
                      onClick={() => {
                        onResetProfile(prof.id);
                        setConfirmResetId(null);
                      }}
                      style={{
                        padding: '8px 12px',
                        borderRadius: '6px',
                        border: 'none',
                        backgroundColor: '#dc2626',
                        color: '#ffffff',
                        fontWeight: 700,
                        fontSize: '12px',
                        cursor: 'pointer',
                      }}
                    >
                      Xác nhận xóa phiên?
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={prof.in_use}
                      onClick={() => setConfirmResetId(prof.id)}
                      style={{
                        padding: '8px 12px',
                        borderRadius: '6px',
                        border: '1px solid #fecaca',
                        backgroundColor: '#fef2f2',
                        color: '#dc2626',
                        fontWeight: 600,
                        fontSize: '13px',
                        cursor: prof.in_use ? 'not-allowed' : 'pointer',
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '5px',
                      }}
                    >
                      <RotateCcw size={13} /> Reset phiên
                    </button>
                  )}
                </div>

                {cookieOpenFor === prof.id && (
                  <div
                    style={{
                      marginTop: '4px',
                      padding: '12px',
                      borderRadius: '8px',
                      backgroundColor: '#f8fafc',
                      border: '1px solid var(--border)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '8px',
                    }}
                  >
                    <label style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-secondary)' }}>
                      Dán mảng Cookie JSON (export từ Cookie-Editor / EditThisCookie cho {prof.label}):
                    </label>
                    <textarea
                      rows={4}
                      value={cookieDraft}
                      onChange={(e) => setCookieDraft(e.target.value)}
                      placeholder='[{"domain": ".google.com", "name": "SID", "value": "..."}]'
                      style={{
                        width: '100%',
                        padding: '8px',
                        borderRadius: '6px',
                        border: '1px solid var(--border)',
                        fontSize: '12px',
                        fontFamily: 'monospace',
                      }}
                    />
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button
                        type="button"
                        disabled={isImporting || !cookieDraft.trim()}
                        onClick={() => handleSubmitCookie(prof.id)}
                        style={{
                          padding: '7px 14px',
                          borderRadius: '6px',
                          border: 'none',
                          backgroundColor: '#0f766e',
                          color: '#ffffff',
                          fontWeight: 600,
                          fontSize: '13px',
                          cursor: 'pointer',
                        }}
                      >
                        {isImporting ? 'Đang nạp Cookie...' : 'Nạp Cookie Vào Profile'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setCookieOpenFor(null)}
                        style={{
                          padding: '7px 12px',
                          borderRadius: '6px',
                          border: '1px solid var(--border)',
                          backgroundColor: '#ffffff',
                          fontSize: '13px',
                          cursor: 'pointer',
                        }}
                      >
                        Hủy
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
