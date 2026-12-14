import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { Copy, Trash2, X } from 'lucide-react';
import type { ChromeProfile } from '../types';

interface Props {
  mode: 'clone' | 'delete' | null;
  profile: ChromeProfile | null;
  busy: boolean;
  onClose: () => void;
  onSubmit: (value: string) => Promise<boolean>;
}

export default function ProfileActionDialog({ mode, profile, busy, onClose, onSubmit }: Props) {
  const [value, setValue] = useState('');
  useEffect(() => setValue(''), [mode, profile?.key]);
  if (!mode || !profile) return null;
  const deleting = mode === 'delete';
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (await onSubmit(value.trim())) onClose();
  };
  return (
    <div className="cpm-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.currentTarget === event.target && !busy) onClose(); }}>
      <form className="cpm-modal" onSubmit={submit} role="dialog" aria-modal="true" aria-labelledby="cpm-dialog-title">
        <button type="button" className="cpm-modal__close" onClick={onClose} disabled={busy} aria-label="Đóng"><X size={18} /></button>
        <span className={`cpm-modal__icon ${deleting ? 'is-danger' : ''}`}>{deleting ? <Trash2 size={23} /> : <Copy size={23} />}</span>
        <h3 id="cpm-dialog-title">{deleting ? 'Xóa profile Chrome' : 'Nhân bản profile'}</h3>
        <p>{deleting ? <>Thao tác sẽ xóa vĩnh viễn thư mục <strong>{profile.name}</strong>.</> : <>Tạo một bản sao từ <strong>{profile.name}</strong> cho kênh khác.</>}</p>
        <label>{deleting ? `Nhập chính xác “${profile.name}” để xác nhận` : 'Tên kênh đích'}<input autoFocus value={value} onChange={(event) => setValue(event.target.value)} placeholder={deleting ? profile.name : 'Ví dụ: showbiz124h'} /></label>
        <div className="cpm-modal__actions">
          <button type="button" className="cpm-btn" onClick={onClose} disabled={busy}>Hủy</button>
          <button type="submit" className={`cpm-btn ${deleting ? 'cpm-btn--danger-solid' : 'cpm-btn--primary'}`} disabled={busy || !value.trim()}>{busy ? 'Đang xử lý...' : deleting ? 'Xóa vĩnh viễn' : 'Tạo bản sao'}</button>
        </div>
      </form>
    </div>
  );
}

