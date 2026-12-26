import { useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import { CheckSquare, Copy, Square, Trash2, X } from 'lucide-react';
import type { ChromeProfile } from '../types';

const formatMb = (bytes: number) => `${(bytes / 1024 ** 2).toFixed(1)} MB`;

interface Props {
  mode: 'clone' | 'delete' | null;
  profile: ChromeProfile | null;
  allProfiles: ChromeProfile[];
  knownChannels: string[];
  busy: boolean;
  onClose: () => void;
  onConfirmClone: (targetKeys: string[], newChannels: string[]) => Promise<boolean>;
  onConfirmDelete: (confirmation: string) => Promise<boolean>;
}

export default function ProfileActionDialog({
  mode,
  profile,
  allProfiles,
  knownChannels,
  busy,
  onClose,
  onConfirmClone,
  onConfirmDelete,
}: Props) {
  const [deleteConfirm, setDeleteConfirm] = useState('');
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [selectedNewChannels, setSelectedNewChannels] = useState<string[]>([]);

  useEffect(() => {
    setDeleteConfirm('');
    setSelectedKeys([]);
    setSelectedNewChannels([]);
  }, [mode, profile?.key]);

  const compatibleTargets = useMemo(() => {
    if (!profile) return [];
    const srcFamily = profile.auth_family || profile.source_id;
    return allProfiles.filter(
      (item) =>
        item.key !== profile.key &&
        item.can_clone &&
        (item.auth_family || item.source_id) === srcFamily,
    );
  }, [allProfiles, profile]);

  const groupedTargets = useMemo(() => {
    const groups = new Map<string, { label: string; items: ChromeProfile[] }>();
    for (const item of compatibleTargets) {
      const existing = groups.get(item.source_id);
      if (existing) {
        existing.items.push(item);
      } else {
        groups.set(item.source_id, { label: item.source_label, items: [item] });
      }
    }
    return Array.from(groups.entries());
  }, [compatibleTargets]);

  const missingChannels = useMemo(() => {
    if (!profile) return [];
    const existingInSameSource = new Set(
      allProfiles
        .filter((p) => p.source_id === profile.source_id && !p.is_shared)
        .map((p) => p.channel.toLowerCase()),
    );
    return knownChannels.filter((ch) => !existingInSameSource.has(ch.toLowerCase()));
  }, [allProfiles, knownChannels, profile]);

  if (!mode || !profile) return null;
  const deleting = mode === 'delete';

  const toggleKey = (key: string) => {
    setSelectedKeys((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key],
    );
  };

  const toggleNewChannel = (ch: string) => {
    setSelectedNewChannels((prev) =>
      prev.includes(ch) ? prev.filter((c) => c !== ch) : [...prev, ch],
    );
  };

  const selectSameSource = () => {
    const targetSource = profile.auth_family === 'chatgpt' ? 'chatgpt_general' : profile.source_id;
    setSelectedKeys(
      compatibleTargets
        .filter((t) => t.source_id === targetSource && !t.is_running)
        .map((t) => t.key),
    );
  };

  const toggleGroup = (groupItems: ChromeProfile[]) => {
    const selectable = groupItems.filter((i) => !i.is_running).map((i) => i.key);
    if (!selectable.length) return;
    const allIn = selectable.every((k) => selectedKeys.includes(k));
    if (allIn) {
      setSelectedKeys((prev) => prev.filter((k) => !selectable.includes(k)));
    } else {
      setSelectedKeys((prev) => Array.from(new Set([...prev, ...selectable])));
    }
  };

  const selectAllCompatible = () => {
    setSelectedKeys(compatibleTargets.filter((t) => !t.is_running).map((t) => t.key));
  };

  const selectWeakProfiles = () => {
    const twentyMb = 20 * 1024 * 1024;
    setSelectedKeys(
      compatibleTargets
        .filter((t) => !t.is_running && (!t.has_session || t.size_bytes < twentyMb))
        .map((t) => t.key),
    );
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (deleting) {
      if (await onConfirmDelete(deleteConfirm.trim())) onClose();
    } else {
      if (await onConfirmClone(selectedKeys, selectedNewChannels)) onClose();
    }
  };

  const totalSelected = selectedKeys.length + selectedNewChannels.length;

  return (
    <div
      className="cpm-modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.currentTarget === event.target && !busy) onClose();
      }}
    >
      <form
        className={`cpm-modal ${deleting ? '' : 'cpm-modal--wide'}`}
        onSubmit={submit}
        role="dialog"
        aria-modal="true"
        aria-labelledby="cpm-dialog-title"
      >
        <button
          type="button"
          className="cpm-modal__close"
          onClick={onClose}
          disabled={busy}
          aria-label="Đóng"
        >
          <X size={18} />
        </button>

        <span className={`cpm-modal__icon ${deleting ? 'is-danger' : ''}`}>
          {deleting ? <Trash2 size={23} /> : <Copy size={23} />}
        </span>

        <h3 id="cpm-dialog-title">
          {deleting ? 'Xóa profile Chrome' : 'Nhân bản phiên đăng nhập sang Profile khác'}
        </h3>

        {deleting ? (
          <>
            <p>
              Thao tác sẽ xóa vĩnh viễn thư mục <strong>{profile.name}</strong>.
            </p>
            <label>
              {`Nhập chính xác “${profile.name}” để xác nhận`}
              <input
                autoFocus
                value={deleteConfirm}
                onChange={(event) => setDeleteConfirm(event.target.value)}
                placeholder={profile.name}
              />
            </label>
          </>
        ) : (
          <>
            <p>
              Nguồn lấy phiên:{' '}
              <strong>
                {profile.name} ({formatMb(profile.size_bytes)})
              </strong>{' '}
              — Tích chọn các profile Chrome đích bên dưới để chép đè toàn bộ cookie & phiên đăng
              nhập sang (không cần nhập tay):
            </p>

            <div className="cpm-preset-bar">
              <button type="button" className="cpm-chip-btn" onClick={selectSameSource}>
                {profile.auth_family === 'chatgpt'
                  ? 'Chọn tất cả nguồn Video (trừ Bài Báo)'
                  : `Chọn tất cả cùng nhóm (${profile.source_label})`}
              </button>
              {groupedTargets.length > 1 && (
                <button type="button" className="cpm-chip-btn" onClick={selectAllCompatible}>
                  Chọn tất cả (cả Video + Bài Báo)
                </button>
              )}
              <button type="button" className="cpm-chip-btn" onClick={selectWeakProfiles}>
                Chỉ chọn profile rỗng / &lt; 20 MB
              </button>
              {totalSelected > 0 && (
                <button
                  type="button"
                  className="cpm-chip-btn"
                  onClick={() => {
                    setSelectedKeys([]);
                    setSelectedNewChannels([]);
                  }}
                >
                  Bỏ chọn hết
                </button>
              )}
            </div>

            <div className="cpm-target-scroll">
              {groupedTargets.map(([groupId, group]) => {
                const selectable = group.items.filter((i) => !i.is_running);
                const allGroupChecked =
                  selectable.length > 0 && selectable.every((i) => selectedKeys.includes(i.key));
                return (
                  <div key={groupId} className="cpm-target-group">
                    <div
                      className="cpm-target-group__title"
                      style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}
                    >
                      <span>
                        {group.label} ({group.items.length})
                      </span>
                      {selectable.length > 0 && (
                        <button
                          type="button"
                          className="cpm-chip-btn"
                          onClick={() => toggleGroup(group.items)}
                        >
                          {allGroupChecked ? 'Bỏ chọn nhóm này' : 'Chọn cả nhóm này'}
                        </button>
                      )}
                    </div>
                    <div className="cpm-target-grid">
                      {group.items.map((item) => {
                        const checked = selectedKeys.includes(item.key);
                        return (
                          <button
                            type="button"
                            key={item.key}
                            disabled={item.is_running}
                            onClick={() => toggleKey(item.key)}
                            className={`cpm-target-item ${checked ? 'is-checked' : ''} ${
                              item.is_running ? 'is-disabled' : ''
                            }`}
                          >
                            {checked ? <CheckSquare size={16} /> : <Square size={16} />}
                            <span className="cpm-target-item__info">
                              <strong>
                                {item.is_shared ? `${item.name} (Gốc)` : `@${item.channel}`}
                              </strong>
                              <span>
                                {item.name} · {formatMb(item.size_bytes)}
                                {item.is_running ? ' · Đang mở (tắt trước khi ghi đè)' : ''}
                              </span>
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}

              {missingChannels.length > 0 && (
                <div className="cpm-target-group">
                  <div className="cpm-target-group__title">
                    Tạo mới cho kênh chưa có profile ở nhóm “{profile.source_label}”
                  </div>
                  <div className="cpm-target-grid">
                    {missingChannels.map((ch) => {
                      const checked = selectedNewChannels.includes(ch);
                      return (
                        <button
                          type="button"
                          key={ch}
                          onClick={() => toggleNewChannel(ch)}
                          className={`cpm-target-item ${checked ? 'is-checked' : ''}`}
                        >
                          {checked ? <CheckSquare size={16} /> : <Square size={16} />}
                          <span className="cpm-target-item__info">
                            <strong>@{ch} (Tạo mới)</strong>
                            <span>Kênh đã đăng ký trên hệ thống</span>
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          </>
        )}

        <div className="cpm-modal__actions">
          <button type="button" className="cpm-btn" onClick={onClose} disabled={busy}>
            Hủy
          </button>
          <button
            type="submit"
            className={`cpm-btn ${deleting ? 'cpm-btn--danger-solid' : 'cpm-btn--primary'}`}
            disabled={busy || (deleting ? deleteConfirm.trim() !== profile.name : totalSelected === 0)}
          >
            {busy
              ? 'Đang xử lý...'
              : deleting
                ? 'Xóa vĩnh viễn'
                : `Nhân bản sang ${totalSelected} profile đã chọn`}
          </button>
        </div>
      </form>
    </div>
  );
}
