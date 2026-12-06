import { KeyRound, Layers, ListPlus, Plus, Save, Trash2, X } from 'lucide-react';
import type { FormEvent } from 'react';
import {
  DEFAULT_CHANNEL,
  FACEBOOK_GROUP_EDIT_MODE_FULL_AI,
  FACEBOOK_GROUP_EDIT_MODE_HOOK,
  detectFacebookUrlType,
  type GroupRowInput,
  type GroupSource,
  type GroupSourceForm,
} from '../../facebookUrlUtils';

interface FacebookGroupSourceFormProps {
  form: GroupSourceForm;
  setForm: React.Dispatch<React.SetStateAction<GroupSourceForm>>;
  editingId: number | null;
  submitting: boolean;
  auth: { logged_in?: boolean; login_running?: boolean };
  allChannels: string[];
  sourcesByChannel: Record<string, GroupSource[]>;
  selectedChannels: string[];
  setSelectedChannels: React.Dispatch<React.SetStateAction<string[]>>;
  customChannelInput: string;
  setCustomChannelInput: (v: string) => void;
  groupRows: GroupRowInput[];
  bulkMode: boolean;
  setBulkMode: (v: boolean) => void;
  bulkText: string;
  setBulkText: (v: string) => void;
  onLogin: () => void;
  onSubmit: (event: FormEvent) => void;
  onReset: () => void;
  onToggleTargetChannel: (channelId: string) => void;
  onAddCustomChannel: () => void;
  onUpdateGroupRow: (index: number, field: keyof GroupRowInput, value: string) => void;
  onAddGroupRow: () => void;
  onRemoveGroupRow: (index: number) => void;
}

export function FacebookGroupSourceForm({
  form,
  setForm,
  editingId,
  submitting,
  auth,
  allChannels,
  sourcesByChannel,
  selectedChannels,
  setSelectedChannels,
  customChannelInput,
  setCustomChannelInput,
  groupRows,
  bulkMode,
  setBulkMode,
  bulkText,
  setBulkText,
  onLogin,
  onSubmit,
  onReset,
  onToggleTargetChannel,
  onAddCustomChannel,
  onUpdateGroupRow,
  onAddGroupRow,
  onRemoveGroupRow,
}: FacebookGroupSourceFormProps) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
        <h3 id="fb-group-form-heading">
          {editingId ? 'Sửa nguồn Group' : 'Thêm nguồn Facebook Group (Nhiều nguồn & Nhiều kênh)'}
        </h3>
        <button type="button" className="btn" onClick={onLogin} disabled={auth.login_running}>
          <KeyRound size={16} />
          {auth.login_running ? 'Đang chờ đăng nhập...' : auth.logged_in ? 'Facebook đã đăng nhập' : 'Đăng nhập Facebook'}
        </button>
      </div>
      <p style={{ color: 'var(--text-secondary)', marginTop: '0.5rem', fontSize: '0.85rem' }}>
        Chọn 1 hoặc nhiều kênh đích bên dưới, sau đó thêm 1 hoặc nhiều Group cùng lúc. Mỗi kênh sẽ tự động dùng Via Facebook riêng của kênh đó để quét bài.
      </p>

      <form aria-labelledby="fb-group-form-heading" onSubmit={onSubmit}>
        {editingId ? (
          <div className="form-group" style={{ marginTop: '1rem' }}>
            <label className="form-label" htmlFor="edit-group-channel">ID kênh đích:</label>
            <select
              id="edit-group-channel"
              name="id_tiktok"
              className="form-input"
              value={form.id_tiktok}
              onChange={(event) => setForm({ ...form, id_tiktok: event.target.value })}
            >
              {allChannels.map((ch) => (
                <option key={ch} value={ch}>{ch}</option>
              ))}
            </select>
          </div>
        ) : (
          <fieldset style={{ border: '1px solid var(--border)', borderRadius: '10px', padding: '0.85rem', marginTop: '1rem' }}>
            <legend style={{ padding: '0 0.5rem', fontSize: '0.88rem', fontWeight: 600 }}>
              1. Chọn Kênh Đích ({selectedChannels.length} kênh đang chọn)
            </legend>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginBottom: '0.65rem' }}>
              {allChannels.map((ch) => {
                const checked = selectedChannels.includes(ch);
                const count = (sourcesByChannel[ch] || []).length;
                return (
                  <label
                    key={ch}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '0.4rem',
                      padding: '0.38rem 0.7rem',
                      borderRadius: '8px',
                      cursor: 'pointer',
                      fontSize: '0.84rem',
                      fontWeight: checked ? 600 : 400,
                      background: checked ? 'rgba(99, 102, 241, 0.22)' : 'rgba(255,255,255,0.05)',
                      border: checked ? '1px solid #6366f1' : '1px solid rgba(255,255,255,0.1)',
                    }}
                  >
                    <input type="checkbox" name="target_channels" value={ch} checked={checked} onChange={() => onToggleTargetChannel(ch)} />
                    <span>{ch}</span>
                    <span style={{ fontSize: '0.75rem', opacity: 0.7 }}>({count})</span>
                  </label>
                );
              })}
            </div>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
              <button type="button" className="btn" style={{ padding: '0.25rem 0.6rem', fontSize: '0.78rem' }} onClick={() => setSelectedChannels(allChannels)}>
                Chọn tất cả kênh
              </button>
              <button type="button" className="btn" style={{ padding: '0.25rem 0.6rem', fontSize: '0.78rem' }} onClick={() => setSelectedChannels([DEFAULT_CHANNEL])}>
                Chỉ chọn mặc định
              </button>
              <div style={{ display: 'flex', gap: '0.35rem', marginLeft: 'auto' }}>
                <label htmlFor="new-custom-channel" className="sr-only" style={{ display: 'none' }}>Thêm ID kênh mới</label>
                <input
                  id="new-custom-channel"
                  type="text"
                  className="form-input"
                  placeholder="Nhập ID kênh mới..."
                  value={customChannelInput}
                  onChange={(e) => setCustomChannelInput(e.target.value)}
                  autoCorrect="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  style={{ padding: '0.25rem 0.6rem', fontSize: '0.8rem', width: '160px' }}
                />
                <button type="button" className="btn" style={{ padding: '0.25rem 0.6rem', fontSize: '0.78rem' }} onClick={onAddCustomChannel}>
                  + Thêm kênh
                </button>
              </div>
            </div>
          </fieldset>
        )}

        {editingId ? (
          <>
            <div className="form-group" style={{ marginTop: '1rem' }}>
              <label className="form-label" htmlFor="edit-group-name">Tên nhóm:</label>
              <input
                id="edit-group-name"
                name="source_name"
                className="form-input"
                placeholder="VD: Hội xe Việt Nam"
                value={form.source_name}
                onChange={(event) => setForm({ ...form, source_name: event.target.value })}
              />
            </div>
            <div className="form-group" style={{ marginTop: '1rem' }}>
              <label className="form-label" htmlFor="edit-group-url">URL nhóm:</label>
              <input
                id="edit-group-url"
                name="source_url"
                className="form-input"
                placeholder="https://www.facebook.com/groups/123456789"
                value={form.source_url}
                onChange={(event) => setForm({ ...form, source_url: event.target.value })}
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
              />
            </div>
          </>
        ) : (
          <div style={{ marginTop: '1rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem', flexWrap: 'wrap', gap: '0.5rem' }}>
              <span className="form-label" style={{ margin: 0 }}>2. Danh sách Hội Nhóm cần thêm:</span>
              <div style={{ display: 'flex', gap: '0.4rem' }}>
                <button type="button" className={`btn ${!bulkMode ? 'btn-primary' : ''}`} style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }} onClick={() => setBulkMode(false)}>
                  <ListPlus size={14} /> Nhập từng dòng ({groupRows.length})
                </button>
                <button type="button" className={`btn ${bulkMode ? 'btn-primary' : ''}`} style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }} onClick={() => setBulkMode(true)}>
                  <Layers size={14} /> Dán nhanh nhiều link
                </button>
              </div>
            </div>

            {!bulkMode ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                {groupRows.map((row, index) => {
                  const detectedType = detectFacebookUrlType(row.source_url);
                  return (
                    <div key={index} style={{ display: 'grid', gridTemplateColumns: '1fr 1.4fr auto auto', gap: '0.5rem', alignItems: 'center' }}>
                      <input
                        type="text"
                        name={`source_name_${index}`}
                        aria-label={`Tên nguồn dòng ${index + 1}`}
                        className="form-input"
                        placeholder={`Tên nhóm/page #${index + 1} (tự lấy theo URL)`}
                        value={row.source_name}
                        onChange={(e) => onUpdateGroupRow(index, 'source_name', e.target.value)}
                      />
                      <input
                        type="text"
                        name={`source_url_${index}`}
                        aria-label={`URL nguồn dòng ${index + 1}`}
                        className="form-input"
                        placeholder="Dán link Group hoặc Page Facebook..."
                        value={row.source_url}
                        onChange={(e) => onUpdateGroupRow(index, 'source_url', e.target.value)}
                        autoCorrect="off"
                        autoCapitalize="none"
                        spellCheck={false}
                      />
                      <span
                        style={{
                          fontSize: '0.74rem',
                          fontWeight: 600,
                          padding: '0.25rem 0.5rem',
                          borderRadius: '6px',
                          whiteSpace: 'nowrap',
                          background: detectedType === 'group' ? 'rgba(99, 102, 241, 0.2)' : detectedType === 'page' ? 'rgba(16, 185, 129, 0.2)' : 'rgba(255,255,255,0.06)',
                          color: detectedType === 'group' ? '#a5b4fc' : detectedType === 'page' ? '#6ee7b7' : 'var(--text-secondary)',
                        }}
                      >
                        {detectedType === 'group' ? '👥 Group' : detectedType === 'page' ? '📄 Page' : '🔗 Tự nhận diện'}
                      </span>
                      <button
                        type="button"
                        className="btn"
                        title="Xóa dòng này"
                        style={{ padding: '0.45rem', color: 'var(--danger)', background: 'transparent' }}
                        onClick={() => onRemoveGroupRow(index)}
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  );
                })}
                <div>
                  <button type="button" className="btn" style={{ padding: '0.35rem 0.75rem', fontSize: '0.82rem', marginTop: '0.25rem' }} onClick={onAddGroupRow}>
                    <Plus size={15} /> Thêm dòng Group khác
                  </button>
                </div>
              </div>
            ) : (
              <div>
                <label htmlFor="bulk-group-textarea" style={{ display: 'block', fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '0.35rem' }}>
                  Mỗi dòng 1 nhóm. Định dạng: <code>Tên nhóm | https://www.facebook.com/groups/...</code> hoặc chỉ cần dán thẳng link <code>https://www.facebook.com/groups/...</code>
                </label>
                <textarea
                  id="bulk-group-textarea"
                  name="bulk_groups"
                  className="form-input"
                  rows={5}
                  placeholder={
                    'Hội Ô Tô Việt Nam | https://www.facebook.com/groups/otofun\n' +
                    'Chợ Xe Sang | https://www.facebook.com/groups/choxesang\n' +
                    'https://www.facebook.com/groups/123456789'
                  }
                  value={bulkText}
                  onChange={(e) => setBulkText(e.target.value)}
                  style={{ fontFamily: 'monospace', fontSize: '0.82rem' }}
                />
              </div>
            )}
          </div>
        )}

        <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', marginTop: '1rem', gap: '1rem' }}>
          <div className="form-group">
            <label className="form-label" htmlFor="group-edit-mode">Chế độ biên tập:</label>
            <select id="group-edit-mode" name="edit_mode" className="form-input" value={form.edit_mode} onChange={(event) => setForm({ ...form, edit_mode: event.target.value })}>
              <option value={FACEBOOK_GROUP_EDIT_MODE_HOOK}>Đọc Hook + giữ tiếng gốc</option>
              <option value={FACEBOOK_GROUP_EDIT_MODE_FULL_AI}>Full AI Script</option>
            </select>
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="group-max-videos">Số bài/video mỗi lượt:</label>
            <input
              id="group-max-videos"
              name="max_videos_per_scan"
              type="number"
              min={1}
              max={10}
              className="form-input"
              value={form.max_videos_per_scan}
              onChange={(event) => setForm({ ...form, max_videos_per_scan: Number(event.target.value) || 1 })}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="group-max-hours">Max giờ:</label>
            <input
              id="group-max-hours"
              name="max_video_age_hours"
              type="number"
              min={0}
              max={720}
              className="form-input"
              value={form.max_video_age_hours}
              onChange={(event) => setForm({ ...form, max_video_age_hours: Number(event.target.value) || 0 })}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="group-delogo">Tọa độ Delogo:</label>
            <input
              id="group-delogo"
              name="delogo"
              className="form-input"
              placeholder="x=683:y=231:w=280:h=85"
              value={form.delogo}
              onChange={(event) => setForm({ ...form, delogo: event.target.value })}
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
            />
          </div>
          <div className="form-group" style={{ gridColumn: '1 / -1' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', cursor: 'pointer', marginTop: '0.25rem' }}>
              <input type="checkbox" name="hide_chrome" checked={form.hide_chrome} onChange={(event) => setForm({ ...form, hide_chrome: event.target.checked })} />
              <span>Ẩn Chrome (chạy ngầm không hiển thị cửa sổ khi gọi ChatGPT)</span>
            </label>
          </div>
        </div>

        <div style={{ display: 'flex', gap: '0.75rem', marginTop: '1.25rem' }}>
          <button type="submit" className="btn btn-primary" style={{ flex: 1, justifyContent: 'center' }} disabled={submitting}>
            {editingId ? <Save size={18} /> : <Plus size={18} />}
            {submitting ? 'Đang lưu...' : editingId ? 'Lưu cập nhật Group' : `Thêm nguồn Group cho ${selectedChannels.length} kênh`}
          </button>
          {editingId && (
            <button type="button" className="btn" onClick={onReset}>
              <X size={18} /> Hủy
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
