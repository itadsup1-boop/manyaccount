import { useEffect, useState } from 'react';
import { Newspaper, Video, Users, BarChart3, Radio, Sparkles, CheckCircle2, LogOut, ShieldCheck, UserCheck, KeyRound } from 'lucide-react';
import { useNavigate, Link } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';

interface SystemStats {
  today_total: number;
  today_article: number;
  today_tiktok: number;
  today_facebook: number;
  all_time_total: number;
  voice_status: string;
}

export default function Header() {
  const { user, isAdmin, logout } = useAuth();
  const navigate = useNavigate();
  const [stats, setStats] = useState<SystemStats>({
    today_total: 0,
    today_article: 0,
    today_tiktok: 0,
    today_facebook: 0,
    all_time_total: 0,
    voice_status: 'hoạt động',
  });

  useEffect(() => {
    const fetchStats = async () => {
      try {
        const res = await fetch('/api/stats/production');
        if (res.ok) {
          const data = await res.json();
          setStats((prev) => ({
            ...prev,
            today_total: data?.today?.total ?? 0,
            today_article: data?.today?.article ?? 0,
            today_tiktok: data?.today?.tiktok ?? 0,
            today_facebook: data?.today?.facebook ?? 0,
            all_time_total: data?.all_time?.total ?? 0,
          }));
        }
      } catch {
        // Ignore transient network errors
      }
    };
    fetchStats();
    const interval = setInterval(fetchStats, 20000);
    return () => clearInterval(interval);
  }, []);

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <header className="header-white">
      <div className="header-white__top">
        <div className="header-white__brand">
          <div className="header-white__logo-badge">
            <Sparkles size={20} />
          </div>
          <div>
            <h1 className="header-white__title">Adsup Central Hub</h1>
            <p className="header-white__subtitle">Hệ Thống Tự Động Dựng Video Tin Tức, Facebook Remix, TikTok & Affiliate</p>
          </div>
        </div>

        <div className="header-white__badges" style={{ alignItems: 'center', gap: '10px' }}>
          <div className="status-pill status-pill--success">
            <CheckCircle2 size={14} />
            <span>Voicebox: {stats.voice_status}</span>
          </div>

          {user && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', background: 'rgba(255, 255, 255, 0.08)', padding: '6px 12px', borderRadius: '20px', border: '1px solid rgba(255, 255, 255, 0.12)' }}>
              {user.picture ? (
                <img src={user.picture} alt={user.name} style={{ width: 26, height: 26, borderRadius: '50%' }} />
              ) : (
                <div style={{ width: 26, height: 26, borderRadius: '50%', background: '#3b82f6', color: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '12px', fontWeight: 'bold' }}>
                  {user.name.charAt(0).toUpperCase()}
                </div>
              )}
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <span style={{ fontSize: '12px', fontWeight: 700, color: '#f8fafc', lineHeight: 1.2 }}>{user.name}</span>
                <span style={{ fontSize: '10px', color: isAdmin ? '#60a5fa' : '#34d399', fontWeight: 600, display: 'flex', alignItems: 'center', gap: '3px' }}>
                  {isAdmin ? <KeyRound size={10} /> : <UserCheck size={10} />}
                  {isAdmin ? 'ADMIN' : 'USER'}
                </span>
              </div>

              {isAdmin && (
                <Link to="/admin/users" className="status-pill status-pill--info" style={{ padding: '4px 8px', fontSize: '11px', textDecoration: 'none' }} title="Quản lý Quyền User">
                  <ShieldCheck size={12} /> Quyền
                </Link>
              )}

              <button
                type="button"
                onClick={handleLogout}
                style={{ background: 'transparent', border: 'none', color: '#ef4444', cursor: 'pointer', padding: '4px', display: 'flex', alignItems: 'center' }}
                title="Đăng xuất"
              >
                <LogOut size={16} />
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Live Status Ticker Bar */}
      <div className="ticker-white">
        <div className="ticker-white__label">
          <Radio size={14} />
          <span>TRẠNG THÁI</span>
        </div>
        <div className="ticker-white__wrapper">
          <div className="ticker-white__track">
            <Link to="/stats" className="ticker-item" style={{ textDecoration: 'none', color: 'inherit' }}>
              <BarChart3 size={14} /> Hôm nay: <strong>{stats.today_total.toLocaleString('vi-VN')}</strong> bài • Lũy kế:{' '}
              <strong>{stats.all_time_total.toLocaleString('vi-VN')}</strong>
            </Link>
            <span className="ticker-divider">•</span>
            <Link to="/stats" className="ticker-item" style={{ textDecoration: 'none', color: 'inherit' }}>
              <Video size={14} /> TikTok hôm nay: <strong>{stats.today_tiktok.toLocaleString('vi-VN')}</strong>
            </Link>
            <span className="ticker-divider">•</span>
            <Link to="/stats" className="ticker-item" style={{ textDecoration: 'none', color: 'inherit' }}>
              <Users size={14} /> Facebook hôm nay: <strong>{stats.today_facebook.toLocaleString('vi-VN')}</strong>
            </Link>
            <span className="ticker-divider">•</span>
            <Link to="/stats" className="ticker-item" style={{ textDecoration: 'none', color: 'inherit' }}>
              <Newspaper size={14} /> Bài Báo hôm nay: <strong>{stats.today_article.toLocaleString('vi-VN')}</strong>
            </Link>
          </div>
        </div>
      </div>
    </header>
  );
}
