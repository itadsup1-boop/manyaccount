import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  UserCog,
  KeyRound,
  FolderOpen,
  CheckCircle2,
  AlertCircle,
  Eye,
  EyeOff,
  Tv,
  PlusCircle,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import ToolPageHeader from '../components/ui/ToolPageHeader';

export default function AccountSettingsPage() {
  const { user, isAdmin, updateProfile, changePassword, refreshUser } = useAuth();

  const [name, setName] = useState(user?.name || '');
  const [driveFolderId, setDriveFolderId] = useState(user?.drive_folder_id || '');
  const [sheetId, setSheetId] = useState(user?.sheet_id || '');
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileMsg, setProfileMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [showCurrentPwd, setShowCurrentPwd] = useState(false);
  const [showNewPwd, setShowNewPwd] = useState(false);
  const [pwdSaving, setPwdSaving] = useState(false);
  const [pwdMsg, setPwdMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  useEffect(() => {
    if (user) {
      setName(user.name || '');
      setDriveFolderId(user.drive_folder_id || '');
      setSheetId(user.sheet_id || '');
    }
  }, [user]);

  const handleSaveProfile = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setProfileMsg(null);
    if (!name.trim()) {
      setProfileMsg({ type: 'err', text: 'Tên hiển thị không được để trống.' });
      return;
    }
    try {
      setProfileSaving(true);
      await updateProfile({
        name: name.trim(),
        drive_folder_id: driveFolderId.trim(),
        sheet_id: sheetId.trim(),
      });
      setProfileMsg({ type: 'ok', text: 'Đã lưu thông tin tài khoản và cấu hình lưu trữ.' });
    } catch (err: any) {
      setProfileMsg({ type: 'err', text: err?.message || 'Lỗi lưu thông tin.' });
    } finally {
      setProfileSaving(false);
    }
  };

  const handleChangePassword = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setPwdMsg(null);
    if (!currentPassword || !newPassword) {
      setPwdMsg({ type: 'err', text: 'Vui lòng nhập đầy đủ mật khẩu hiện tại và mật khẩu mới.' });
      return;
    }
    if (newPassword.length < 6) {
      setPwdMsg({ type: 'err', text: 'Mật khẩu mới phải có ít nhất 6 ký tự.' });
      return;
    }
    try {
      setPwdSaving(true);
      await changePassword(currentPassword, newPassword);
      setCurrentPassword('');
      setNewPassword('');
      setPwdMsg({ type: 'ok', text: 'Đổi mật khẩu thành công.' });
    } catch (err: any) {
      setPwdMsg({ type: 'err', text: err?.message || 'Không thể đổi mật khẩu.' });
    } finally {
      setPwdSaving(false);
    }
  };

  const ownedChannels = user?.owned_channels || [];

  return (
    <div style={{ padding: '0.5rem 0.25rem' }}>
      <ToolPageHeader
        title="Tài Khoản & Cấu Hình Riêng"
        description="Quản lý thông tin tài khoản, thư mục xuất video riêng (Google Drive / Sheet) và đổi mật khẩu"
        status={
          <span className={`status-pill ${isAdmin ? 'status-pill--info' : 'status-pill--success'}`}>
            @{user?.username} • {isAdmin ? 'ADMIN' : 'KHÁCH HÀNG'}
          </span>
        }
      />

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))',
          gap: '1.25rem',
          marginTop: '1.25rem',
        }}
      >
        {/* CARD 1: Profile & Storage */}
        <section className="card" style={{ padding: '1.5rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '1rem' }}>
            <UserCog size={20} color="#2563eb" />
            <h3 style={{ margin: 0, fontSize: '1.05rem' }}>Thông Tin & Lưu Trữ Cá Nhân</h3>
          </div>

          {profileMsg && (
            <div
              role="alert"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                padding: '0.7rem 0.9rem',
                borderRadius: '10px',
                marginBottom: '1rem',
                fontSize: '0.86rem',
                background: profileMsg.type === 'ok' ? '#ecfdf5' : '#fef2f2',
                border: `1px solid ${profileMsg.type === 'ok' ? '#a7f3d0' : '#fecaca'}`,
                color: profileMsg.type === 'ok' ? '#047857' : '#b91c1c',
              }}
            >
              {profileMsg.type === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
              <span>{profileMsg.text}</span>
            </div>
          )}

          <form onSubmit={handleSaveProfile} style={{ display: 'flex', flexDirection: 'column', gap: '0.95rem' }}>
            <div>
              <label htmlFor="acc-username" style={{ display: 'block', fontWeight: 600, fontSize: '0.85rem', marginBottom: '0.35rem' }}>
                Tên tài khoản
              </label>
              <input
                id="acc-username"
                type="text"
                value={user?.username || ''}
                disabled
                style={{ width: '100%', padding: '0.62rem 0.85rem', borderRadius: '10px', border: '1px solid #e2e8f0', background: '#f8fafc', color: '#64748b' }}
              />
            </div>

            <div>
              <label htmlFor="acc-name" style={{ display: 'block', fontWeight: 600, fontSize: '0.85rem', marginBottom: '0.35rem' }}>
                Tên hiển thị
              </label>
              <input
                id="acc-name"
                name="name"
                type="text"
                autoComplete="name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                style={{ width: '100%', padding: '0.62rem 0.85rem', borderRadius: '10px', border: '1px solid #cbd5e1' }}
              />
            </div>

            <div>
              <label htmlFor="acc-drive" style={{ display: 'flex', alignItems: 'center', gap: '6px', fontWeight: 600, fontSize: '0.85rem', marginBottom: '0.35rem' }}>
                <FolderOpen size={15} /> Google Drive Folder ID (tùy chọn)
              </label>
              <input
                id="acc-drive"
                name="drive_folder_id"
                type="text"
                placeholder="VD: 1AbCdEfGhIjKlMnOpQrStUvWxYz"
                value={driveFolderId}
                onChange={(e) => setDriveFolderId(e.target.value)}
                style={{ width: '100%', padding: '0.62rem 0.85rem', borderRadius: '10px', border: '1px solid #cbd5e1' }}
              />
              <small style={{ color: '#64748b', fontSize: '0.78rem' }}>
                Khi bạn chạy pipeline cho các kênh của mình, video thành phẩm sẽ ưu tiên đẩy vào thư mục này.
              </small>
            </div>

            <div>
              <label htmlFor="acc-sheet" style={{ display: 'block', fontWeight: 600, fontSize: '0.85rem', marginBottom: '0.35rem' }}>
                Google Sheet ID (tùy chọn)
              </label>
              <input
                id="acc-sheet"
                name="sheet_id"
                type="text"
                placeholder="ID bảng tính theo dõi video riêng của bạn..."
                value={sheetId}
                onChange={(e) => setSheetId(e.target.value)}
                style={{ width: '100%', padding: '0.62rem 0.85rem', borderRadius: '10px', border: '1px solid #cbd5e1' }}
              />
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={profileSaving}
              style={{ alignSelf: 'flex-start', padding: '0.65rem 1.25rem' }}
            >
              {profileSaving ? 'Đang lưu...' : 'Lưu thông tin'}
            </button>
          </form>
        </section>

        {/* CARD 2: Change Password */}
        <section className="card" style={{ padding: '1.5rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '1rem' }}>
            <KeyRound size={20} color="#0284c7" />
            <h3 style={{ margin: 0, fontSize: '1.05rem' }}>Đổi Mật Khẩu</h3>
          </div>

          {pwdMsg && (
            <div
              role="alert"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                padding: '0.7rem 0.9rem',
                borderRadius: '10px',
                marginBottom: '1rem',
                fontSize: '0.86rem',
                background: pwdMsg.type === 'ok' ? '#ecfdf5' : '#fef2f2',
                border: `1px solid ${pwdMsg.type === 'ok' ? '#a7f3d0' : '#fecaca'}`,
                color: pwdMsg.type === 'ok' ? '#047857' : '#b91c1c',
              }}
            >
              {pwdMsg.type === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
              <span>{pwdMsg.text}</span>
            </div>
          )}

          <form onSubmit={handleChangePassword} style={{ display: 'flex', flexDirection: 'column', gap: '0.95rem' }}>
            <input type="text" name="username" autoComplete="username" value={user?.username || ''} readOnly hidden />

            <div>
              <label htmlFor="pwd-current" style={{ display: 'block', fontWeight: 600, fontSize: '0.85rem', marginBottom: '0.35rem' }}>
                Mật khẩu hiện tại
              </label>
              <div style={{ position: 'relative' }}>
                <input
                  id="pwd-current"
                  name="current_password"
                  type={showCurrentPwd ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  required
                  style={{ width: '100%', padding: '0.62rem 2.6rem 0.62rem 0.85rem', borderRadius: '10px', border: '1px solid #cbd5e1' }}
                />
                <button
                  type="button"
                  onClick={() => setShowCurrentPwd((p) => !p)}
                  aria-pressed={showCurrentPwd}
                  aria-label={showCurrentPwd ? 'Ẩn mật khẩu hiện tại' : 'Hiện mật khẩu hiện tại'}
                  style={{ position: 'absolute', right: 6, top: '50%', transform: 'translateY(-50%)', border: 'none', background: 'transparent', cursor: 'pointer', color: '#64748b' }}
                >
                  {showCurrentPwd ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div>
              <label htmlFor="pwd-new" style={{ display: 'block', fontWeight: 600, fontSize: '0.85rem', marginBottom: '0.35rem' }}>
                Mật khẩu mới (tối thiểu 6 ký tự)
              </label>
              <div style={{ position: 'relative' }}>
                <input
                  id="pwd-new"
                  name="new_password"
                  type={showNewPwd ? 'text' : 'password'}
                  autoComplete="new-password"
                  minLength={6}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  required
                  style={{ width: '100%', padding: '0.62rem 2.6rem 0.62rem 0.85rem', borderRadius: '10px', border: '1px solid #cbd5e1' }}
                />
                <button
                  type="button"
                  onClick={() => setShowNewPwd((p) => !p)}
                  aria-pressed={showNewPwd}
                  aria-label={showNewPwd ? 'Ẩn mật khẩu mới' : 'Hiện mật khẩu mới'}
                  style={{ position: 'absolute', right: 6, top: '50%', transform: 'translateY(-50%)', border: 'none', background: 'transparent', cursor: 'pointer', color: '#64748b' }}
                >
                  {showNewPwd ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={pwdSaving}
              style={{ alignSelf: 'flex-start', padding: '0.65rem 1.25rem' }}
            >
              {pwdSaving ? 'Đang cập nhật...' : 'Cập nhật mật khẩu'}
            </button>
          </form>
        </section>
      </div>

      {/* CARD 3: Owned Channels Overview */}
      <section className="card" style={{ padding: '1.5rem', marginTop: '1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Tv size={20} color="#0f766e" />
            <h3 style={{ margin: 0, fontSize: '1.05rem' }}>
              {isAdmin ? 'Phạm Vi Quản Lý Của Admin' : `Các Kênh Thuộc Quyền Của Bạn (${ownedChannels.length})`}
            </h3>
          </div>
          <Link to="/channels" className="btn btn-primary" style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
            <PlusCircle size={16} /> Đăng Ký Kênh Mới
          </Link>
        </div>

        {isAdmin ? (
          <p style={{ margin: 0, color: '#475569', fontSize: '0.9rem' }}>
            Tài khoản <strong>Admin</strong> sở hữu mặc định toàn bộ các kênh hiện có trên hệ thống và có thể gán quyền kênh cho từng tài khoản khách hàng trong mục{' '}
            <Link to="/admin/users" style={{ color: '#2563eb', fontWeight: 600 }}>Quản lý tài khoản</Link>.
          </p>
        ) : ownedChannels.length > 0 ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.55rem' }}>
            {ownedChannels.map((ch) => (
              <span
                key={ch}
                style={{
                  padding: '0.4rem 0.85rem',
                  borderRadius: '999px',
                  background: '#eff6ff',
                  border: '1px solid #bfdbfe',
                  color: '#1d4ed8',
                  fontWeight: 700,
                  fontSize: '0.85rem',
                }}
              >
                @{ch}
              </span>
            ))}
          </div>
        ) : (
          <p style={{ margin: 0, color: '#64748b', fontSize: '0.9rem' }}>
            Bạn chưa có kênh nào. Bấm <strong>Đăng Ký Kênh Mới</strong> để khởi tạo kênh đầu tiên của riêng bạn — hệ thống sẽ tự động gắn quyền sở hữu kênh đó cho tài khoản <code>@{user?.username}</code>.
          </p>
        )}
      </section>
    </div>
  );
}
