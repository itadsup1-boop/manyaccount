import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  Sparkles,
  ShieldCheck,
  Newspaper,
  Video,
  Layers,
  Cpu,
  TrendingUp,
  Zap,
  CheckCircle2,
  Eye,
  EyeOff,
  UserPlus,
  LogIn,
  Lock,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import './LoginPage.css';

type AuthMode = 'login' | 'register';

export default function LoginPage({ initialMode }: { initialMode?: AuthMode }) {
  const { login, register, isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const resolvedInitial: AuthMode =
    initialMode || (location.pathname === '/register' ? 'register' : 'login');

  const [mode, setMode] = useState<AuthMode>(resolvedInitial);
  const [selectedEngine, setSelectedEngine] = useState<'article' | 'facebook' | 'tiktok' | 'learning'>('article');

  // Login fields
  const [loginUsername, setLoginUsername] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [showLoginPassword, setShowLoginPassword] = useState(false);

  // Register fields
  const [regName, setRegName] = useState('');
  const [regUsername, setRegUsername] = useState('');
  const [regPassword, setRegPassword] = useState('');
  const [showRegPassword, setShowRegPassword] = useState(false);

  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const authCardRef = useRef<HTMLElement | null>(null);
  const loginUsernameRef = useRef<HTMLInputElement | null>(null);
  const regNameRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setMode(initialMode || (location.pathname === '/register' ? 'register' : 'login'));
    setErrorMsg('');
  }, [initialMode, location.pathname]);

  useEffect(() => {
    if (isAuthenticated) {
      navigate('/article', { replace: true });
    }
  }, [isAuthenticated, navigate]);

  const switchMode = (nextMode: AuthMode, focusInput = false) => {
    setMode(nextMode);
    setErrorMsg('');
    if (nextMode === 'register' && location.pathname !== '/register') {
      navigate('/register', { replace: true });
    } else if (nextMode === 'login' && location.pathname !== '/login') {
      navigate('/login', { replace: true });
    }
    if (focusInput) {
      window.setTimeout(() => {
        authCardRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        if (nextMode === 'login') {
          loginUsernameRef.current?.focus();
        } else {
          regNameRef.current?.focus();
        }
      }, 40);
    }
  };

  const handleLoginSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setErrorMsg('');
    if (!loginUsername.trim() || !loginPassword) {
      setErrorMsg('Vui lòng nhập đầy đủ tên tài khoản và mật khẩu.');
      return;
    }
    try {
      setLoading(true);
      const loggedIn = await login(loginUsername, loginPassword);
      navigate(loggedIn.role === 'admin' ? '/article' : '/channels', { replace: true });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Đăng nhập thất bại. Vui lòng thử lại.');
    } finally {
      setLoading(false);
    }
  };

  const handleRegisterSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setErrorMsg('');
    if (!regName.trim() || !regUsername.trim() || !regPassword) {
      setErrorMsg('Vui lòng điền đầy đủ họ tên, tên tài khoản và mật khẩu.');
      return;
    }
    if (regPassword.length < 6) {
      setErrorMsg('Mật khẩu phải có ít nhất 6 ký tự.');
      return;
    }
    try {
      setLoading(true);
      await register(regUsername, regName, regPassword);
      navigate('/channels', { replace: true });
    } catch (err: any) {
      setErrorMsg(err?.message || 'Đăng ký tài khoản thất bại.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="hub-login-page">
      {/* NAVBAR */}
      <nav className="hub-navbar">
        <div className="hub-navbar__brand">
          <div className="hub-navbar__logo">
            <Sparkles size={24} />
          </div>
          <div className="hub-navbar__title-group">
            <h1>
              Adsup <span>Central Hub</span>
            </h1>
            <p>Hệ Thống Tự Động Dựng Video Tin Tức & Social Media Automation</p>
          </div>
        </div>

        <div className="hub-navbar__right-actions">
          <div className="hub-navbar__status-pill">
            <div className="hub-navbar__dot"></div>
            <span>AI Pipeline: Sẵn sàng 24/7</span>
          </div>

          <button
            type="button"
            className="hub-nav-ghost-btn"
            onClick={() => switchMode('register', true)}
          >
            <UserPlus size={16} /> Đăng ký
          </button>

          <button
            type="button"
            className="hub-nav-login-btn"
            onClick={() => switchMode('login', true)}
          >
            <LogIn size={16} /> Đăng nhập
          </button>
        </div>
      </nav>

      {/* MAIN TWO-COLUMN HERO + AUTH CARD */}
      <main className="hub-hero-container hub-hero-split">
        <section className="hub-showcase">
          <div className="hub-badge">
            <Cpu size={14} /> AI MEDIA AUTOMATION ENGINE V3.5
          </div>

          <h2 className="hub-hero-title">
            Quản lý & sản xuất <br />
            <span className="highlight">Video Ngắn AI Tự Động</span>
          </h2>

          <p className="hub-hero-subtitle">
            Mỗi tài khoản sở hữu không gian kênh, cấu hình dựng video, thư mục lưu trữ và thống kê sản lượng
            tách biệt hoàn toàn. Tự đăng ký tài khoản mới chỉ trong 10 giây.
          </p>

          {/* Core Engines 2x2 Grid */}
          <div className="hub-engines-grid hub-engines-grid--two">
            <div
              className={`hub-engine-card ${selectedEngine === 'article' ? 'active' : ''}`}
              onClick={() => setSelectedEngine('article')}
            >
              <div className="hub-engine-icon article">
                <Newspaper size={22} />
              </div>
              <h3>
                Bài Báo AI <span className="hub-engine-tag">Báo chí</span>
              </h3>
              <p>Tự động quét nguồn báo, biên tập kịch bản AI, tìm tư liệu và dựng video tin tức.</p>
            </div>

            <div
              className={`hub-engine-card ${selectedEngine === 'facebook' ? 'active' : ''}`}
              onClick={() => setSelectedEngine('facebook')}
            >
              <div className="hub-engine-icon facebook">
                <Video size={22} />
              </div>
              <h3>
                Facebook Remix <span className="hub-engine-tag">Reels Bot</span>
              </h3>
              <p>Theo dõi Fanpage & Group riêng của bạn, tự động remix video theo bộ nhận diện kênh.</p>
            </div>

            <div
              className={`hub-engine-card ${selectedEngine === 'tiktok' ? 'active' : ''}`}
              onClick={() => setSelectedEngine('tiktok')}
            >
              <div className="hub-engine-icon tiktok">
                <Layers size={22} />
              </div>
              <h3>
                Quản Lý Kênh <span className="hub-engine-tag">Đa nguồn</span>
              </h3>
              <p>Tùy chỉnh phong cách chữ, frame, logo, chỉ đạo nội dung riêng cho từng kênh TikTok.</p>
            </div>

            <div
              className={`hub-engine-card ${selectedEngine === 'learning' ? 'active' : ''}`}
              onClick={() => setSelectedEngine('learning')}
            >
              <div className="hub-engine-icon affiliate">
                <TrendingUp size={22} />
              </div>
              <h3>
                Thống Kê & AI Tự Học <span className="hub-engine-tag">Riêng biệt</span>
              </h3>
              <p>Theo dõi sản lượng realtime và tối ưu hiệu suất riêng theo dữ liệu các kênh của bạn.</p>
            </div>
          </div>

          <div className="hub-preview-box">
            <div className="hub-preview-header">
              <h4>
                <ShieldCheck size={16} color="#2563eb" /> Không gian làm việc tách biệt theo tài khoản
              </h4>
              <span className="hub-preview-status">
                <CheckCircle2 size={13} /> Bảo mật phiên đăng nhập
              </span>
            </div>

            <div className="hub-metrics-row">
              <div className="hub-metric-item">
                <div className="hub-metric-num">100%</div>
                <div className="hub-metric-label">Kênh & Cấu Hình Riêng</div>
              </div>
              <div className="hub-metric-item">
                <div className="hub-metric-num">24/7</div>
                <div className="hub-metric-label">Dựng Video Tự Động</div>
              </div>
              <div className="hub-metric-item">
                <div className="hub-metric-num">10s</div>
                <div className="hub-metric-label">Đăng Ký Tài Khoản</div>
              </div>
            </div>
          </div>
        </section>

        {/* RIGHT COLUMN: INLINE LOGIN / REGISTER CARD */}
        <section
          ref={authCardRef}
          className="hub-auth-card"
          aria-label={mode === 'login' ? 'Đăng nhập tài khoản' : 'Đăng ký tài khoản mới'}
        >
          <div className="hub-auth-header">
            <div className="hub-auth-icon">
              {mode === 'login' ? <Zap size={24} /> : <UserPlus size={24} />}
            </div>
            <h2>{mode === 'login' ? 'Đăng nhập Adsup Hub' : 'Tạo tài khoản khách hàng'}</h2>
            <p>
              {mode === 'login'
                ? 'Nhập tên tài khoản và mật khẩu để vào hệ thống'
                : 'Đăng ký miễn phí để tạo và quản lý các kênh của riêng bạn'}
            </p>
          </div>

          {/* Mode Tabs */}
          <div className="hub-auth-tabs" role="tablist" aria-label="Chế độ xác thực">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'login'}
              className={`hub-auth-tab ${mode === 'login' ? 'active' : ''}`}
              onClick={() => switchMode('login', false)}
            >
              <LogIn size={15} /> Đăng nhập
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'register'}
              className={`hub-auth-tab ${mode === 'register' ? 'active' : ''}`}
              onClick={() => switchMode('register', false)}
            >
              <UserPlus size={15} /> Đăng ký mới
            </button>
          </div>

          {errorMsg && (
            <div className="hub-auth-alert" role="alert" aria-live="polite">
              {errorMsg}
            </div>
          )}

          {mode === 'login' ? (
            <form
              method="post"
              className="hub-auth-form"
              onSubmit={handleLoginSubmit}
              noValidate
            >
              <div className="hub-field">
                <label htmlFor="login-username">Tên tài khoản</label>
                <input
                  ref={loginUsernameRef}
                  id="login-username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  enterKeyHint="next"
                  placeholder="Nhập tên tài khoản..."
                  value={loginUsername}
                  onChange={(e) => setLoginUsername(e.target.value)}
                  required
                />
              </div>

              <div className="hub-field">
                <label htmlFor="login-password">Mật khẩu</label>
                <div className="hub-password-wrap">
                  <input
                    id="login-password"
                    name="password"
                    type={showLoginPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    enterKeyHint="done"
                    placeholder="Nhập mật khẩu..."
                    value={loginPassword}
                    onChange={(e) => setLoginPassword(e.target.value)}
                    required
                  />
                  <button
                    type="button"
                    className="hub-password-toggle"
                    onClick={() => setShowLoginPassword((prev) => !prev)}
                    aria-pressed={showLoginPassword}
                    aria-label={showLoginPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                  >
                    {showLoginPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                className="hub-submit-btn"
                disabled={loading}
              >
                <Lock size={16} />
                {loading ? 'Đang đăng nhập...' : 'Đăng nhập'}
              </button>

              <p className="hub-auth-switch-hint">
                Chưa có tài khoản?{' '}
                <button
                  type="button"
                  className="hub-text-link"
                  onClick={() => switchMode('register', true)}
                >
                  Đăng ký tài khoản mới
                </button>
              </p>
            </form>
          ) : (
            <form
              method="post"
              className="hub-auth-form"
              onSubmit={handleRegisterSubmit}
              noValidate
            >
              <div className="hub-field">
                <label htmlFor="register-name">Họ và tên / Tên hiển thị</label>
                <input
                  ref={regNameRef}
                  id="register-name"
                  name="name"
                  type="text"
                  autoComplete="name"
                  enterKeyHint="next"
                  placeholder="VD: Nguyễn Văn A"
                  value={regName}
                  onChange={(e) => setRegName(e.target.value)}
                  required
                />
              </div>

              <div className="hub-field">
                <label htmlFor="register-username">Tên tài khoản</label>
                <input
                  id="register-username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  enterKeyHint="next"
                  aria-describedby="register-username-hint"
                  placeholder="VD: nguyenvana"
                  value={regUsername}
                  onChange={(e) => setRegUsername(e.target.value)}
                  required
                />
                <small id="register-username-hint" className="hub-field-hint">
                  3–32 ký tự: chữ thường, số, dấu chấm (.), gạch dưới (_) hoặc (-).
                </small>
              </div>

              <div className="hub-field">
                <label htmlFor="register-password">Mật khẩu</label>
                <div className="hub-password-wrap">
                  <input
                    id="register-password"
                    name="password"
                    type={showRegPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    minLength={6}
                    enterKeyHint="done"
                    aria-describedby="register-password-hint"
                    placeholder="Tối thiểu 6 ký tự..."
                    value={regPassword}
                    onChange={(e) => setRegPassword(e.target.value)}
                    required
                  />
                  <button
                    type="button"
                    className="hub-password-toggle"
                    onClick={() => setShowRegPassword((prev) => !prev)}
                    aria-pressed={showRegPassword}
                    aria-label={showRegPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                  >
                    {showRegPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                  </button>
                </div>
                <small id="register-password-hint" className="hub-field-hint">
                  Tối thiểu 6 ký tự. Bạn có thể dán mật khẩu từ trình quản lý mật khẩu.
                </small>
              </div>

              <button
                type="submit"
                className="hub-submit-btn"
                disabled={loading}
              >
                <UserPlus size={16} />
                {loading ? 'Đang tạo tài khoản...' : 'Tạo tài khoản & Bắt đầu'}
              </button>

              <p className="hub-auth-switch-hint">
                Đã có tài khoản?{' '}
                <button
                  type="button"
                  className="hub-text-link"
                  onClick={() => switchMode('login', true)}
                >
                  Đăng nhập ngay
                </button>
              </p>
            </form>
          )}

          <div className="hub-auth-footer">
            <ShieldCheck size={14} /> Dữ liệu kênh và thống kê được cách ly riêng theo từng tài khoản
          </div>
        </section>
      </main>

      {/* FOOTER */}
      <footer className="hub-footer">
        © 2026 Adsup Central Hub — AI Media Automation Platform. All Rights Reserved.
      </footer>
    </div>
  );
}
