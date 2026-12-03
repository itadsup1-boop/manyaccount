import { Pencil, Plus, RefreshCw, Save, Trash2, X } from 'lucide-react';
import { detectFacebookUrlType } from '../../../components/facebook/FacebookGroupSourcesPanel';
import {
  getFacebookChannelId,
  type FacebookNewSourceForm,
  type FacebookPageRow,
} from '../types';

interface FacebookPageSourcesTabProps {
  editingSourceId: number | null;
  newSource: FacebookNewSourceForm;
  setNewSource: (next: FacebookNewSourceForm) => void;
  uniqueChannels: string[];
  sources: any[];
  selectedPageChannels: string[];
  pageRows: FacebookPageRow[];
  pageFilterChannel: string;
  setPageFilterChannel: (channel: string) => void;
  onTogglePageTargetChannel: (channelId: string) => void;
  onUpdatePageRow: (index: number, field: 'source_name' | 'source_url', value: string) => void;
  onAddPageRow: () => void;
  onRemovePageRow: (index: number) => void;
  onSaveOrAddSource: () => void;
  onCancelEdit: () => void;
  onRefreshSources: () => void;
  onEditSource: (source: any) => void;
  onDeleteSource: (id: number) => void;
}

export function FacebookPageSourcesTab({
  editingSourceId,
  newSource,
  setNewSource,
  uniqueChannels,
  sources,
  selectedPageChannels,
  pageRows,
  pageFilterChannel,
  setPageFilterChannel,
  onTogglePageTargetChannel,
  onUpdatePageRow,
  onAddPageRow,
  onRemovePageRow,
  onSaveOrAddSource,
  onCancelEdit,
  onRefreshSources,
  onEditSource,
  onDeleteSource,
}: FacebookPageSourcesTabProps) {
  return (
    <div className="grid">
      <div className="card">
        <h3>{editingSourceId ? 'Sửa nguồn Page' : 'Thêm nguồn Facebook Page / Group (Tự động nhận diện)'}</h3>
        <p style={{ color: 'var(--text-secondary)', marginTop: '0.5rem', fontSize: '0.85rem' }}>
          Bạn có thể dán lẫn lộn cả link Fanpage lẫn link Nhóm (Group) vào đây. Hệ thống sẽ tự động nhận diện đâu là Page, đâu là Group để lưu đúng bảng và nhớ mốc bài cào mỗi ngày.
        </p>
        {editingSourceId ? (
          <>
            <div className="form-group" style={{ marginTop: '1rem' }}>
              <label className="form-label" htmlFor="edit-page-channel">ID kênh đích:</label>
              <select
                id="edit-page-channel"
                className="form-input"
                value={newSource.id_tiktok}
                onChange={(e) => setNewSource({ ...newSource, id_tiktok: e.target.value })}
              >
                {uniqueChannels.map((ch) => (
                  <option key={ch} value={ch}>
                    {ch}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group" style={{ marginTop: '1rem' }}>
              <label className="form-label" htmlFor="edit-page-name">Tên Nguồn:</label>
              <input
                id="edit-page-name"
                type="text"
                className="form-input"
                placeholder="VD: VTV24 News"
                value={newSource.source_name}
                onChange={(e) => setNewSource({ ...newSource, source_name: e.target.value })}
              />
            </div>
            <div className="form-group" style={{ marginTop: '1rem' }}>
              <label className="form-label" htmlFor="edit-page-url">URL Page:</label>
              <input
                id="edit-page-url"
                type="text"
                className="form-input"
                placeholder="VD: https://facebook.com/vtv24"
                value={newSource.source_url}
                onChange={(e) => setNewSource({ ...newSource, source_url: e.target.value })}
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
              />
            </div>
          </>
        ) : (
          <>
            <fieldset style={{ border: '1px solid var(--border)', borderRadius: '10px', padding: '0.85rem', marginTop: '1rem' }}>
              <legend style={{ padding: '0 0.5rem', fontSize: '0.88rem', fontWeight: 600 }}>
                1. Chọn Kênh Đích ({selectedPageChannels.length} kênh đang chọn)
              </legend>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                {uniqueChannels.map((ch) => {
                  const checked = selectedPageChannels.includes(ch);
                  const count = sources.filter((s) => getFacebookChannelId(s) === ch).length;
                  return (
                    <label
                      key={ch}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '0.4rem',
                        padding: '0.35rem 0.65rem',
                        borderRadius: '8px',
                        cursor: 'pointer',
                        fontSize: '0.83rem',
                        fontWeight: checked ? 600 : 400,
                        background: checked ? 'rgba(99, 102, 241, 0.22)' : 'rgba(255,255,255,0.05)',
                        border: checked ? '1px solid #6366f1' : '1px solid rgba(255,255,255,0.1)',
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => onTogglePageTargetChannel(ch)}
                      />
                      <span>{ch}</span>
                      <span style={{ fontSize: '0.75rem', opacity: 0.7 }}>({count})</span>
                    </label>
                  );
                })}
              </div>
            </fieldset>

            <div style={{ marginTop: '1rem' }}>
              <span className="form-label" style={{ display: 'block', marginBottom: '0.5rem' }}>
                2. Danh sách nguồn Facebook cần thêm (Tự nhận diện Page / Group):
              </span>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                {pageRows.map((row, idx) => {
                  const detectedType = detectFacebookUrlType(row.source_url);
                  return (
                    <div key={idx} style={{ display: 'grid', gridTemplateColumns: '1fr 1.4fr auto auto', gap: '0.5rem', alignItems: 'center' }}>
                      <input
                        type="text"
                        className="form-input"
                        placeholder={`Tên nguồn #${idx + 1} (tự lấy nếu để trống)`}
                        value={row.source_name}
                        onChange={(e) => onUpdatePageRow(idx, 'source_name', e.target.value)}
                      />
                      <input
                        type="text"
                        className="form-input"
                        placeholder="Dán link Page hoặc link Group Facebook..."
                        value={row.source_url}
                        onChange={(e) => onUpdatePageRow(idx, 'source_url', e.target.value)}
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
                          background:
                            detectedType === 'group'
                              ? 'rgba(99, 102, 241, 0.2)'
                              : detectedType === 'page'
                                ? 'rgba(16, 185, 129, 0.2)'
                                : 'rgba(255,255,255,0.06)',
                          color:
                            detectedType === 'group'
                              ? '#a5b4fc'
                              : detectedType === 'page'
                                ? '#6ee7b7'
                                : 'var(--text-secondary)',
                        }}
                      >
                        {detectedType === 'group'
                          ? '👥 Group'
                          : detectedType === 'page'
                            ? '📄 Page'
                            : '🔗 Tự nhận diện'}
                      </span>
                      <button
                        type="button"
                        className="btn"
                        style={{ padding: '0.45rem', color: 'var(--danger)', background: 'transparent' }}
                        onClick={() => onRemovePageRow(idx)}
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  );
                })}
                <div>
                  <button type="button" className="btn" style={{ padding: '0.35rem 0.75rem', fontSize: '0.82rem' }} onClick={onAddPageRow}>
                    <Plus size={15} /> Thêm dòng nguồn khác
                  </button>
                </div>
              </div>
            </div>
          </>
        )}

        <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', marginTop: '1rem', gap: '1rem' }}>
          <div className="form-group">
            <label className="form-label" htmlFor="page-max-hours">Max giờ:</label>
            <input
              id="page-max-hours"
              type="number"
              className="form-input"
              value={newSource.max_video_age_hours}
              onChange={(e) => setNewSource({ ...newSource, max_video_age_hours: parseInt(e.target.value) || 0 })}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="page-delogo">Toạ độ Delogo:</label>
            <input
              id="page-delogo"
              type="text"
              className="form-input"
              placeholder="x=683:y=231:w=280:h=85"
              value={newSource.delogo}
              onChange={(e) => setNewSource({ ...newSource, delogo: e.target.value })}
              autoCorrect="off"
              autoCapitalize="none"
              spellCheck={false}
            />
          </div>
        </div>
        <div className="form-group" style={{ marginTop: '1rem' }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={newSource.hide_chrome}
              onChange={(e) => setNewSource({ ...newSource, hide_chrome: e.target.checked })}
            />
            <span>Ẩn Chrome (chạy ngầm không hiển thị cửa sổ)</span>
          </label>
        </div>
        <div style={{ display: 'flex', gap: '0.75rem', marginTop: '1.25rem' }}>
          <button type="button" className="btn btn-primary" style={{ flex: 1, justifyContent: 'center' }} onClick={onSaveOrAddSource}>
            {editingSourceId ? <Save size={18} /> : <Plus size={18} />}
            {editingSourceId ? 'Lưu Page' : `Thêm nguồn Page cho ${selectedPageChannels.length} kênh`}
          </button>
          {editingSourceId && (
            <button type="button" className="btn" onClick={onCancelEdit}>
              <X size={18} /> Hủy
            </button>
          )}
        </div>
      </div>

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
          <h3>Nguồn Page đang theo dõi ({sources.length})</h3>
          <button type="button" className="btn" style={{ background: 'var(--sidebar-bg)' }} onClick={onRefreshSources}>
            <RefreshCw size={16} /> Làm mới
          </button>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginTop: '0.85rem' }}>
          <button
            type="button"
            className={`btn ${pageFilterChannel === 'ALL' ? 'btn-primary' : ''}`}
            style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
            onClick={() => setPageFilterChannel('ALL')}
          >
            Tất cả ({sources.length})
          </button>
          {uniqueChannels.map((ch) => {
            const count = sources.filter((s) => getFacebookChannelId(s) === ch).length;
            return (
              <button
                key={ch}
                type="button"
                className={`btn ${pageFilterChannel === ch ? 'btn-primary' : ''}`}
                style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
                onClick={() => setPageFilterChannel(ch)}
              >
                {ch} ({count})
              </button>
            );
          })}
        </div>

        <div style={{ marginTop: '1rem', overflowX: 'auto' }}>
          <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                <th style={{ padding: '0.5rem' }}>ID kênh đích</th>
                <th style={{ padding: '0.5rem' }}>Tên Nguồn</th>
                <th style={{ padding: '0.5rem' }}>URL</th>
                <th style={{ padding: '0.5rem' }}>Mốc bài gần nhất</th>
                <th style={{ padding: '0.5rem' }}>Max Giờ</th>
                <th style={{ padding: '0.5rem' }}>Delogo</th>
                <th style={{ padding: '0.5rem' }}>Ẩn Chrome</th>
                <th style={{ padding: '0.5rem' }}>Hành động</th>
              </tr>
            </thead>
            <tbody>
              {sources
                .filter((s) => pageFilterChannel === 'ALL' || getFacebookChannelId(s) === pageFilterChannel)
                .map((s) => (
                  <tr key={s.id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                    <td style={{ padding: '0.5rem', fontWeight: 'bold' }}>{getFacebookChannelId(s)}</td>
                    <td style={{ padding: '0.5rem' }}>{s.source_name}</td>
                    <td style={{ padding: '0.5rem', color: 'var(--info)' }}>{s.source_url}</td>
                    <td style={{ padding: '0.5rem', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                      {s.last_video_id ? (
                        <span title={s.last_scan_at ? `Quét lúc: ${new Date(s.last_scan_at).toLocaleString('vi-VN')}` : ''}>
                          📌 <code>{s.last_video_id}</code>
                        </span>
                      ) : (
                        <span>Chưa quét</span>
                      )}
                    </td>
                    <td style={{ padding: '0.5rem' }}>{s.max_video_age_hours}</td>
                    <td style={{ padding: '0.5rem', color: 'var(--text-secondary)' }}>{s.delogo || 'Không'}</td>
                    <td style={{ padding: '0.5rem' }}>{s.hide_chrome ? 'Có' : 'Không'}</td>
                    <td style={{ padding: '0.5rem' }}>
                      <button
                        type="button"
                        className="btn"
                        style={{ background: 'transparent', color: 'var(--info)', padding: '0.25rem' }}
                        onClick={() => onEditSource(s)}
                      >
                        <Pencil size={16} />
                      </button>
                      <button
                        type="button"
                        className="btn"
                        style={{ background: 'transparent', color: 'var(--danger)', padding: '0.25rem' }}
                        onClick={() => onDeleteSource(s.id)}
                      >
                        <Trash2 size={16} />
                      </button>
                    </td>
                  </tr>
                ))}
              {sources.length === 0 && (
                <tr>
                  <td colSpan={8} style={{ padding: '1rem', textAlign: 'center', color: 'var(--text-secondary)' }}>
                    Chưa có nguồn Page.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
