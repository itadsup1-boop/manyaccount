import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import {
  ShieldCheck,
  UserCheck,
  RefreshCw,
  KeyRound,
  ArrowLeft,
  UserPlus,
  Edit3,
  Trash2,
  Lock,
  Unlock,
  X,
  CheckCircle2,
  AlertCircle,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import type { UserProfile } from '../context/AuthContext';
import { apiRequestJson } from '../api/http';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import '../features/tiktok/tiktok.css';

interface UsersListResponse {
  users: UserProfile[];
  all_channels: string[];
  channel_owners: Record<string, string>;
}

export default function UserRolesPage() {
  const { user, isAdmin, refreshUser } = useAuth();
  const navigate = useNavigate();

  const [usersList, setUsersList] = useState<UserProfile[]>([]);
  const [allChannels, setAllChannels] = useState<string[]>([]);
  const [channelOwners, setChannelOwners] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Create user form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [createUsername, setCreateUsername] = useState('');
  const [createName, setCreateName] = useState('');
  const [createPassword, setCreatePassword] = useState('');
  const [createRole, setCreateRole] = useState<'user' | 'admin'>('user');
  const [createChannels, setCreateChannels] = useState<string[]>([]);
  const [createDriveId, setCreateDriveId] = useState('');
  const [createSheetId, setCreateSheetId] = useState('');
  const [creating, setCreating] = useState(false);

  // Edit user modal state
  const [editingUser, setEditingUser] = useState<UserProfile | null>(null);
  const [editName, setEditName] = useState('');
  const [editRole, setEditRole] = useState<'user' | 'admin'>('user');
  const [editActive, setEditActive] = useState(true);
  const [editChannels, setEditChannels] = useState<string[]>([]);
  const [editDriveId, setEditDriveId] = useState('');
  const [editSheetId, setEditSheetId] = useState('');
  const [editNewPassword, setEditNewPassword] = useState('');
  const [savingEdit, setSavingEdit] = useState(false);

  const fetchUsers = async () => {
    setLoading(true);
    try {
      const { ok, data } = await apiRequestJson<UsersListResponse>('/api/auth/users', {
        method: 'GET',
      });
      if (ok && data) {
        setUsersList(data.users || []);
        setAllChannels(data.all_channels || []);
        setChannelOwners(data.channel_owners || {});
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isAdmin) {
      void fetchUsers();
    }
  }, [isAdmin]);

  const toggleChannelSelection = (list: string[], setList: (next: string[]) => void, ch: string) => {
    const norm = ch.toLowerCase();
    const exists = list.some((c) => c.toLowerCase() === norm);
    if (exists) {
      setList(list.filter((c) => c.toLowerCase() !== norm));
    } else {
      setList([...list, ch]);
    }
  };

  const handleCreateUser = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setNotice(null);
    setCreating(true);
    try {
      const { ok, data } = await apiRequestJson<{ error?: string; detail?: string }>(
        '/api/auth/users',
        {
          method: 'POST',
          body: JSON.stringify({
            username: createUsername.trim(),
            name: createName.trim(),
            password: createPassword,
            role: createRole,
            channels: createChannels,
            drive_folder_id: createDriveId.trim(),
            sheet_id: createSheetId.trim(),
          }),
        },
      );
      if (!ok) {
        setNotice({ type: 'err', text: data?.error || data?.detail || 'Không tạo được tài khoản.' });
        return;
      }
      setNotice({ type: 'ok', text: `Đã tạo tài khoản @${createUsername.trim().toLowerCase()} thành công.` });
      setCreateUsername('');
      setCreateName('');
      setCreatePassword('');
      setCreateRole('user');
      setCreateChannels([]);
      setCreateDriveId('');
      setCreateSheetId('');
      setShowCreateForm(false);
      await fetchUsers();
    } finally {
      setCreating(false);
    }
  };

  const openEditModal = (u: UserProfile) => {
    setEditingUser(u);
    setEditName(u.name || '');
    setEditRole(u.role);
    setEditActive(u.is_active !== false);
    setEditChannels(u.owned_channels || []);
    setEditDriveId(u.drive_folder_id || '');
    setEditSheetId(u.sheet_id || '');
    setEditNewPassword('');
    setNotice(null);
  };

  const handleSaveEdit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!editingUser) return;
    setSavingEdit(true);
    setNotice(null);
    try {
      const body: Record<string, any> = {
        name: editName.trim(),
        role: editRole,
        is_active: editActive,
        channels: editChannels,
        drive_folder_id: editDriveId.trim(),
        sheet_id: editSheetId.trim(),
      };
      if (editNewPassword.trim()) {
        body.new_password = editNewPassword;
      }
      const { ok, data } = await apiRequestJson<{ error?: string; detail?: string }>(
        `/api/auth/users/${encodeURIComponent(editingUser.username)}`,
        {
          method: 'PUT',
          body: JSON.stringify(body),
        },
      );
      if (!ok) {
        setNotice({ type: 'err', text: data?.error || data?.detail || 'Cập nhật thất bại.' });
        return;
      }
      setNotice({ type: 'ok', text: `Đã cập nhật tài khoản @${editingUser.username}.` });
      setEditingUser(null);
      await fetchUsers();
      await refreshUser();
    } finally {
      setSavingEdit(false);
    }
  };

  const handleToggleLock = async (u: UserProfile) => {
    setNotice(null);
    const nextActive = u.is_active === false;
    const { ok, data } = await apiRequestJson<{ error?: string; detail?: string }>(
      `/api/auth/users/${encodeURIComponent(u.username)}`,
      {
        method: 'PUT',
        body: JSON.stringify({ is_active: nextActive }),
      },
    );
    if (!ok) {
      setNotice({ type: 'err', text: data?.error || data?.detail || 'Không thể đổi trạng thái.' });
      return;
    }
    setNotice({
      type: 'ok',
      text: `${nextActive ? 'Đã mở khóa' : 'Đã khóa'} tài khoản @${u.username}.`,
    });
    await fetchUsers();
  };

  const handleDeleteUser = async (u: UserProfile) => {
    if (
      !window.confirm(
        `Xóa tài khoản @${u.username}? Mọi kênh đang gán cho tài khoản này sẽ tự động chuyển về Admin.`,
      )
    ) {
      return;
    }
    setNotice(null);
    const { ok, data } = await apiRequestJson<{ error?: string; detail?: string }>(
      `/api/auth/users/${encodeURIComponent(u.username)}`,
      { method: 'DELETE' },
    );
    if (!ok) {
      setNotice({ type: 'err', text: data?.error || data?.detail || 'Không thể xóa tài khoản.' });
      return;
    }
    setNotice({ type: 'ok', text: `Đã xóa tài khoản @${u.username}.` });
    await fetchUsers();
  };

  if (!isAdmin) {
    return (
      <div className="card" style={{ padding: '3rem', textAlign: 'center' }}>
        <ShieldCheck size={48} color="#dc2626" style={{ margin: '0 auto 1rem' }} />
        <h2>Quyền truy cập bị từ chối</h2>
        <p style={{ color: '#64748b', margin: '1rem 0' }}>
          Chỉ <strong>Admin</strong> mới có quyền quản lý danh sách tài khoản và phân quyền kênh.
        </p>
        <button className="btn btn-primary" onClick={() => navigate('/article')}>
          Quay lại Trang chính
        </button>
      </div>
    );
  }

  return (
    <div style={{ padding: '0.5rem 0.25rem' }}>
      <div style={{ marginBottom: '0.75rem' }}>
        <button className="btn btn-ghost" onClick={() => navigate('/article')} style={{ gap: '6px' }}>
          <ArrowLeft size={16} /> Quay lại Tool
        </button>
      </div>

      <ToolPageHeader
        title="Quản Lý Tài Khoản & Phân Quyền Kênh"
        description="Toàn bộ kênh hiện có và cấu hình hệ thống thuộc về Admin. Khách hàng tự đăng ký hoặc do Admin tạo chỉ thấy & quản lý các kênh thuộc quyền của họ."
        status={
          <span className="status-pill status-pill--success">
            Admin: @{user?.username}
          </span>
        }
      />

      {notice && (
        <div
          role="alert"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            marginTop: '1rem',
            padding: '0.75rem 1rem',
            borderRadius: '12px',
            background: notice.type === 'ok' ? '#ecfdf5' : '#fef2f2',
            border: `1px solid ${notice.type === 'ok' ? '#a7f3d0' : '#fecaca'}`,
            color: notice.type === 'ok' ? '#047857' : '#b91c1c',
            fontSize: '0.88rem',
            fontWeight: 500,
          }}
        >
          {notice.type === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
          <span>{notice.text}</span>
        </div>
      )}

      {/* CREATE USER PANEL */}
      {showCreateForm && (
        <div className="card" style={{ marginTop: '1.25rem', padding: '1.5rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: '8px' }}>
              <UserPlus size={18} color="#2563eb" /> Tạo Tài Khoản Mới
            </h3>
            <button type="button" className="btn btn-ghost" onClick={() => setShowCreateForm(false)}>
              <X size={16} /> Đóng
            </button>
          </div>

          <form onSubmit={handleCreateUser} style={{ display: 'grid', gap: '1rem' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '0.85rem' }}>
              <div>
                <label htmlFor="new-u-username" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                  Tên tài khoản *
                </label>
                <input
                  id="new-u-username"
                  type="text"
                  required
                  autoComplete="off"
                  placeholder="vd: khachhang1"
                  value={createUsername}
                  onChange={(e) => setCreateUsername(e.target.value)}
                  style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                />
              </div>
              <div>
                <label htmlFor="new-u-name" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                  Tên hiển thị *
                </label>
                <input
                  id="new-u-name"
                  type="text"
                  required
                  placeholder="vd: Khách Hàng A"
                  value={createName}
                  onChange={(e) => setCreateName(e.target.value)}
                  style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                />
              </div>
              <div>
                <label htmlFor="new-u-pwd" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                  Mật khẩu (tối thiểu 6 ký tự) *
                </label>
                <input
                  id="new-u-pwd"
                  type="password"
                  required
                  minLength={6}
                  autoComplete="new-password"
                  value={createPassword}
                  onChange={(e) => setCreatePassword(e.target.value)}
                  style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                />
              </div>
              <div>
                <label htmlFor="new-u-role" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                  Vai trò
                </label>
                <select
                  id="new-u-role"
                  value={createRole}
                  onChange={(e) => setCreateRole(e.target.value as 'user' | 'admin')}
                  style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                >
                  <option value="user">Khách hàng (Chỉ kênh riêng)</option>
                  <option value="admin">Admin (Toàn hệ thống)</option>
                </select>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '0.85rem' }}>
              <div>
                <label htmlFor="new-u-drive" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                  Google Drive Folder ID (tùy chọn)
                </label>
                <input
                  id="new-u-drive"
                  type="text"
                  value={createDriveId}
                  onChange={(e) => setCreateDriveId(e.target.value)}
                  style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                />
              </div>
              <div>
                <label htmlFor="new-u-sheet" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                  Google Sheet ID (tùy chọn)
                </label>
                <input
                  id="new-u-sheet"
                  type="text"
                  value={createSheetId}
                  onChange={(e) => setCreateSheetId(e.target.value)}
                  style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                />
              </div>
            </div>

            {createRole === 'user' && allChannels.length > 0 && (
              <div>
                <div style={{ fontSize: '0.82rem', fontWeight: 600, marginBottom: '6px' }}>
                  Gán kênh cho tài khoản này (để trống nếu khách tự tạo kênh mới):
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                  {allChannels.map((ch) => {
                    const checked = createChannels.some((c) => c.toLowerCase() === ch.toLowerCase());
                    const currentOwner = channelOwners[ch.toLowerCase()] || 'admin';
                    return (
                      <label
                        key={ch}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '6px',
                          padding: '0.35rem 0.7rem',
                          borderRadius: '8px',
                          border: `1px solid ${checked ? '#2563eb' : '#cbd5e1'}`,
                          background: checked ? '#eff6ff' : '#ffffff',
                          fontSize: '0.82rem',
                          cursor: 'pointer',
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleChannelSelection(createChannels, setCreateChannels, ch)}
                        />
                        <span>@{ch}</span>
                        <small style={{ color: '#64748b' }}>({currentOwner})</small>
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            <div>
              <button type="submit" className="btn btn-primary" disabled={creating}>
                {creating ? 'Đang tạo...' : 'Tạo tài khoản'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* USERS TABLE */}
      <div className="card" style={{ marginTop: '1.25rem', padding: '1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1rem' }}>
          <div>
            <h3 style={{ margin: 0 }}>Danh Sách Tài Khoản ({usersList.length})</h3>
            <p style={{ color: '#64748b', fontSize: '0.84rem', margin: '0.25rem 0 0' }}>
              Tổng số kênh trên hệ thống: <strong>{allChannels.length}</strong> (mọi kênh chưa gán riêng đều thuộc về <code>admin</code>).
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setShowCreateForm((prev) => !prev)}
            >
              <UserPlus size={15} /> Tạo tài khoản
            </button>
            <button type="button" className="btn btn-ghost" onClick={fetchUsers} disabled={loading}>
              <RefreshCw size={15} className={loading ? 'animate-spin' : ''} /> Làm mới
            </button>
          </div>
        </div>

        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #e2e8f0', fontSize: '0.82rem', color: '#475569' }}>
                <th style={{ padding: '0.75rem' }}>Tài khoản</th>
                <th style={{ padding: '0.75rem' }}>Vai trò</th>
                <th style={{ padding: '0.75rem' }}>Trạng thái</th>
                <th style={{ padding: '0.75rem' }}>Kênh sở hữu</th>
                <th style={{ padding: '0.75rem' }}>Đăng nhập gần nhất</th>
                <th style={{ padding: '0.75rem', width: '210px' }}>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {usersList.map((u) => {
                const isDefaultAdmin = u.username === 'admin';
                const isSelf = u.username === user?.username;
                const active = u.is_active !== false;
                return (
                  <tr key={u.username} style={{ borderBottom: '1px solid #f1f5f9', fontSize: '0.88rem' }}>
                    <td style={{ padding: '0.75rem' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        <div
                          style={{
                            width: 34,
                            height: 34,
                            borderRadius: '50%',
                            background: u.role === 'admin' ? '#2563eb' : '#0f766e',
                            color: '#fff',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontWeight: 700,
                            flexShrink: 0,
                          }}
                        >
                          {(u.name || u.username).charAt(0).toUpperCase()}
                        </div>
                        <div>
                          <div style={{ fontWeight: 700 }}>{u.name}</div>
                          <div style={{ fontSize: '0.78rem', color: '#64748b' }}>@{u.username}</div>
                        </div>
                      </div>
                    </td>
                    <td style={{ padding: '0.75rem' }}>
                      {u.role === 'admin' ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', padding: '3px 10px', background: '#eff6ff', border: '1px solid #93c5fd', borderRadius: '999px', color: '#1d4ed8', fontSize: '0.78rem', fontWeight: 700 }}>
                          <KeyRound size={12} /> ADMIN
                        </span>
                      ) : (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px', padding: '3px 10px', background: '#ecfdf5', border: '1px solid #6ee7b7', borderRadius: '999px', color: '#047857', fontSize: '0.78rem', fontWeight: 700 }}>
                          <UserCheck size={12} /> KHÁCH HÀNG
                        </span>
                      )}
                    </td>
                    <td style={{ padding: '0.75rem' }}>
                      <span
                        style={{
                          padding: '3px 9px',
                          borderRadius: '999px',
                          fontSize: '0.76rem',
                          fontWeight: 600,
                          background: active ? '#ecfdf5' : '#fef2f2',
                          color: active ? '#047857' : '#b91c1c',
                        }}
                      >
                        {active ? 'Hoạt động' : 'Đã khóa'}
                      </span>
                    </td>
                    <td style={{ padding: '0.75rem' }}>
                      {u.role === 'admin' ? (
                        <span style={{ fontSize: '0.8rem', color: '#2563eb', fontWeight: 600 }}>
                          Toàn bộ kênh hệ thống
                        </span>
                      ) : (u.owned_channels || []).length > 0 ? (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                          {(u.owned_channels || []).map((ch) => (
                            <span
                              key={ch}
                              style={{
                                padding: '2px 8px',
                                borderRadius: '999px',
                                background: '#f1f5f9',
                                fontSize: '0.76rem',
                                fontWeight: 600,
                              }}
                            >
                              @{ch}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span style={{ fontSize: '0.8rem', color: '#94a3b8' }}>Chưa có kênh</span>
                      )}
                    </td>
                    <td style={{ padding: '0.75rem', fontSize: '0.8rem', color: '#64748b' }}>
                      {u.last_login || 'Chưa đăng nhập'}
                    </td>
                    <td style={{ padding: '0.75rem' }}>
                      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          style={{ padding: '0.32rem 0.6rem', fontSize: '0.78rem' }}
                          onClick={() => openEditModal(u)}
                        >
                          <Edit3 size={13} /> Sửa
                        </button>
                        {!isDefaultAdmin && !isSelf && (
                          <>
                            <button
                              type="button"
                              className="btn btn-ghost"
                              style={{ padding: '0.32rem 0.6rem', fontSize: '0.78rem' }}
                              onClick={() => handleToggleLock(u)}
                              title={active ? 'Khóa tài khoản' : 'Mở khóa'}
                            >
                              {active ? <Lock size={13} /> : <Unlock size={13} />}
                            </button>
                            <button
                              type="button"
                              className="btn btn-ghost"
                              style={{ padding: '0.32rem 0.6rem', fontSize: '0.78rem', color: '#dc2626' }}
                              onClick={() => handleDeleteUser(u)}
                              title="Xóa tài khoản"
                            >
                              <Trash2 size={13} />
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
              {usersList.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>
                    {loading ? 'Đang tải danh sách tài khoản...' : 'Chưa có tài khoản nào.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* EDIT USER MODAL */}
      {editingUser && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(15, 23, 42, 0.55)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 200,
            padding: '1rem',
          }}
          onClick={(e) => {
            if (e.target === e.currentTarget) setEditingUser(null);
          }}
        >
          <div
            className="card"
            style={{
              width: '560px',
              maxWidth: '100%',
              maxHeight: '90vh',
              overflowY: 'auto',
              padding: '1.5rem',
              background: '#ffffff',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <h3 style={{ margin: 0 }}>Chỉnh sửa tài khoản @{editingUser.username}</h3>
              <button type="button" className="btn btn-ghost" onClick={() => setEditingUser(null)}>
                <X size={16} />
              </button>
            </div>

            <form onSubmit={handleSaveEdit} style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
              <div>
                <label htmlFor="edit-name" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                  Tên hiển thị
                </label>
                <input
                  id="edit-name"
                  type="text"
                  required
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                />
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.85rem' }}>
                <div>
                  <label htmlFor="edit-role" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                    Vai trò
                  </label>
                  <select
                    id="edit-role"
                    value={editRole}
                    disabled={editingUser.username === 'admin' || editingUser.username === user?.username}
                    onChange={(e) => setEditRole(e.target.value as 'user' | 'admin')}
                    style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                  >
                    <option value="user">Khách hàng (Chỉ kênh riêng)</option>
                    <option value="admin">Admin (Toàn hệ thống)</option>
                  </select>
                </div>

                <div>
                  <label htmlFor="edit-status" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                    Trạng thái
                  </label>
                  <select
                    id="edit-status"
                    value={editActive ? 'active' : 'locked'}
                    disabled={editingUser.username === 'admin' || editingUser.username === user?.username}
                    onChange={(e) => setEditActive(e.target.value === 'active')}
                    style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                  >
                    <option value="active">Đang hoạt động</option>
                    <option value="locked">Khóa tài khoản</option>
                  </select>
                </div>
              </div>

              <div>
                <label htmlFor="edit-pwd" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                  Đặt lại mật khẩu mới (để trống nếu không đổi)
                </label>
                <input
                  id="edit-pwd"
                  type="password"
                  autoComplete="new-password"
                  placeholder="Nhập mật khẩu mới (>= 6 ký tự)..."
                  value={editNewPassword}
                  onChange={(e) => setEditNewPassword(e.target.value)}
                  style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                />
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.85rem' }}>
                <div>
                  <label htmlFor="edit-drive" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                    Drive Folder ID
                  </label>
                  <input
                    id="edit-drive"
                    type="text"
                    value={editDriveId}
                    onChange={(e) => setEditDriveId(e.target.value)}
                    style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                  />
                </div>
                <div>
                  <label htmlFor="edit-sheet" style={{ display: 'block', fontSize: '0.82rem', fontWeight: 600, marginBottom: '4px' }}>
                    Google Sheet ID
                  </label>
                  <input
                    id="edit-sheet"
                    type="text"
                    value={editSheetId}
                    onChange={(e) => setEditSheetId(e.target.value)}
                    style={{ width: '100%', padding: '0.55rem 0.75rem', borderRadius: '8px', border: '1px solid #cbd5e1' }}
                  />
                </div>
              </div>

              {editRole === 'user' && (
                <div>
                  <div style={{ fontSize: '0.82rem', fontWeight: 600, marginBottom: '6px' }}>
                    Gán quyền sở hữu kênh cho @{editingUser.username}:
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
                    {allChannels.map((ch) => {
                      const checked = editChannels.some((c) => c.toLowerCase() === ch.toLowerCase());
                      const owner = channelOwners[ch.toLowerCase()] || 'admin';
                      return (
                        <label
                          key={ch}
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '5px',
                            padding: '0.32rem 0.65rem',
                            borderRadius: '8px',
                            border: `1px solid ${checked ? '#2563eb' : '#cbd5e1'}`,
                            background: checked ? '#eff6ff' : '#ffffff',
                            fontSize: '0.8rem',
                            cursor: 'pointer',
                          }}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleChannelSelection(editChannels, setEditChannels, ch)}
                          />
                          <span>@{ch}</span>
                          {owner !== editingUser.username && (
                            <small style={{ color: '#64748b' }}>({owner})</small>
                          )}
                        </label>
                      );
                    })}
                  </div>
                </div>
              )}

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem', marginTop: '0.5rem' }}>
                <button type="button" className="btn btn-ghost" onClick={() => setEditingUser(null)}>
                  Hủy
                </button>
                <button type="submit" className="btn btn-primary" disabled={savingEdit}>
                  {savingEdit ? 'Đang lưu...' : 'Lưu thay đổi'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
