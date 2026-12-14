import { Monitor, Copy, FolderOpen, HardDrive, LogIn, Trash2 } from 'lucide-react';
import type { ChromeProfile } from '../types';
import ProfileStatusBadge from './ProfileStatusBadge';

const formatSize = (bytes: number) => `${(bytes / 1024 ** 2).toFixed(1)} MB`;
const formatDate = (value: string | null) => value ? new Intl.DateTimeFormat('vi-VN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)) : 'Chưa xác định';

interface Props {
  profile: ChromeProfile | null;
  busy: boolean;
  onOpen: () => void;
  onClone: () => void;
  onDelete: () => void;
}

export default function ChromeProfileDetails({ profile, busy, onOpen, onClone, onDelete }: Props) {
  if (!profile) return <section className="cpm-details cpm-details--empty"><Monitor size={34} /><h3>Chọn một profile</h3><p>Thông tin và thao tác an toàn sẽ hiển thị tại đây.</p></section>;
  return (
    <section className="cpm-details">
      <div className="cpm-details__heading">
        <span className="cpm-details__icon"><Monitor size={26} /></span>
        <div><span>{profile.source_label}</span><h3>{profile.channel || profile.name}</h3></div>
        <ProfileStatusBadge status={profile.status} />
      </div>
      <div className="cpm-details__grid">
        <div><span>Tên thư mục</span><strong>{profile.name}</strong></div>
        <div><span>Dung lượng</span><strong><HardDrive size={15} />{formatSize(profile.size_bytes)}</strong></div>
        <div><span>Phiên đăng nhập</span><strong>{profile.has_session ? 'Có dữ liệu phiên' : 'Chưa có dữ liệu phiên'}</strong></div>
        <div><span>Lần dùng gần nhất</span><strong>{formatDate(profile.last_used_at)}</strong></div>
      </div>
      <div className="cpm-path"><FolderOpen size={15} /><code>{profile.path}</code></div>
      <div className="cpm-note"><strong>Lưu ý:</strong> trạng thái “Sẵn sàng” dựa trên dữ liệu phiên lưu trên máy, không cam kết cookie bên thứ ba còn hiệu lực.</div>
      <div className="cpm-actions">
        <button type="button" className="cpm-btn cpm-btn--primary" onClick={onOpen} disabled={busy || profile.is_running}><LogIn size={16} />Mở và đăng nhập</button>
        <button type="button" className="cpm-btn" onClick={onClone} disabled={busy || profile.is_running || !profile.can_clone} title={!profile.can_clone ? 'Nguồn này dùng profile cố định' : undefined}><Copy size={16} />Nhân bản</button>
        <button type="button" className="cpm-btn cpm-btn--danger" onClick={onDelete} disabled={busy || profile.is_running}><Trash2 size={16} />Xóa profile</button>
      </div>
    </section>
  );
}
