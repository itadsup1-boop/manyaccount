import { KeyRound, Layers, ListPlus, Pencil, Plus, RefreshCw, Save, Trash2, X } from 'lucide-react';
import { type FormEvent, useMemo, useState } from 'react';

export const FACEBOOK_GROUP_EDIT_MODE_FULL_AI = 'full_ai_voiceover';
export const FACEBOOK_GROUP_EDIT_MODE_HOOK = 'hook_then_original';

const DEFAULT_CHANNEL = 'Adsupnews';
const KNOWN_CHANNELS = [
  'Adsupnews',
  'adsup_sport',
  'gbn.car.24h',
  'showbiz124h',
  'taichinh24444h',
  'tintucthammy24h',
];

type GroupSource = {
  id: number;
  id_tiktok?: string;
  source_name?: string;
  source_url?: string;
  edit_mode?: string;
  max_video_age_hours?: number;
  max_videos_per_scan?: number;
  delogo?: string;
  hide_chrome?: boolean;
  last_video_id?: string;
  last_scan_at?: string;
};

export function detectFacebookUrlType(rawUrl: string): 'group' | 'page' | null {
  const url = String(rawUrl || '').trim();
  if (!url) return null;
  if (/\/groups\/[^/?#]+/i.test(url)) return 'group';
  if (/(?:facebook\.com|fb\.com)\/[^/?#]+/i.test(url)) return 'page';
  return null;
}

type GroupRowInput = {
  source_name: string;
  source_url: string;
};

type GroupSourceForm = {
  id_tiktok: string;
  source_name: string;
  source_url: string;
  edit_mode: string;
  max_video_age_hours: number;
  max_videos_per_scan: number;
  delogo: string;
  hide_chrome: boolean;
};

type Props = {
  sources: GroupSource[];
  channels?: string[];
  auth: { logged_in?: boolean; login_running?: boolean };
  onRefresh: () => void;
  onRefreshPages?: () => void;
  onLogin: () => void;
};

function emptyForm(channelId = DEFAULT_CHANNEL): GroupSourceForm {
  return {
    id_tiktok: channelId,
    source_name: '',
    source_url: '',
    edit_mode: FACEBOOK_GROUP_EDIT_MODE_HOOK,
    max_video_age_hours: 48,
    max_videos_per_scan: 5,
    delogo: '',
    hide_chrome: false,
  };
}

function inferGroupNameFromUrl(rawUrl: string, fallbackIndex = 1): string {
  const trimmed = rawUrl.trim();
  const groupMatch = trimmed.match(/(?:facebook\.com|fb\.com)\/groups\/([^/?#]+)/i);
  if (groupMatch && groupMatch[1]) {
    try {
      return decodeURIComponent(groupMatch[1]).replace(/[-_]+/g, ' ').trim();
    } catch {
      return groupMatch[1];
    }
  }
  const pageMatch = trimmed.match(/(?:facebook\.com|fb\.com)\/([^/?#]+)/i);
  if (pageMatch && pageMatch[1]) {
    try {
      return decodeURIComponent(pageMatch[1]).replace(/[-_]+/g, ' ').trim();
    } catch {
      return pageMatch[1];
    }
  }
  return `Nguồn #${fallbackIndex}`;
}

export function parseBulkLines(rawText: string): GroupRowInput[] {
  const lines = rawText
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

  const parsed: GroupRowInput[] = [];
  lines.forEach((line, idx) => {
    if (line.includes('|')) {
      const [left, ...rest] = line.split('|');
      const right = rest.join('|').trim();
      if (/(?:facebook\.com|fb\.com)\//i.test(right)) {
        parsed.push({
          source_name: left.trim() || inferGroupNameFromUrl(right, idx + 1),
          source_url: right,
        });
        return;
      }
      if (/(?:facebook\.com|fb\.com)\//i.test(left)) {
        parsed.push({
          source_name: right || inferGroupNameFromUrl(left.trim(), idx + 1),
          source_url: left.trim(),
        });
        return;
      }
    }
    parsed.push({
      source_name: inferGroupNameFromUrl(line, idx + 1),
      source_url: line,
    });
  });
  return parsed;
}

async function parseResponse(response: Response) {
  const data = await response.json();
  if (!response.ok || data.error) {
    throw new Error(data.detail || data.error || 'Không lưu được nguồn Group');
  }
  return data;
}

export default function FacebookGroupSourcesPanel({
  sources,
  channels = [],
  auth,
  onRefresh,
  onRefreshPages,
  onLogin,
}: Props) {
  const [form, setForm] = useState<GroupSourceForm>(emptyForm());
  const [selectedChannels, setSelectedChannels] = useState<string[]>([DEFAULT_CHANNEL]);
  const [customChannelInput, setCustomChannelInput] = useState<string>('');
  const [extraChannels, setExtraChannels] = useState<string[]>([]);
  const [groupRows, setGroupRows] = useState<GroupRowInput[]>([
    { source_name: '', source_url: '' },
  ]);
  const [bulkMode, setBulkMode] = useState<boolean>(false);
  const [bulkText, setBulkText] = useState<string>('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [filterChannel, setFilterChannel] = useState<string>('ALL');
  const [submitting, setSubmitting] = useState<boolean>(false);

  const allChannels = useMemo(() => {
    const set = new Set<string>([
      ...KNOWN_CHANNELS,
      ...channels.filter(Boolean),
      ...extraChannels.filter(Boolean),
      ...sources.map((s) => String(s.id_tiktok || '').trim()).filter(Boolean),
    ]);
    return Array.from(set);
  }, [channels, extraChannels, sources]);

  const sourcesByChannel = useMemo(() => {
    const map: Record<string, GroupSource[]> = {};
    allChannels.forEach((ch) => {
      map[ch] = [];
    });
    sources.forEach((src) => {
      const ch = String(src.id_tiktok || DEFAULT_CHANNEL).trim() || DEFAULT_CHANNEL;
      if (!map[ch]) map[ch] = [];
      map[ch].push(src);
    });
    return map;
  }, [allChannels, sources]);

  const visibleChannelGroups = useMemo(() => {
    if (filterChannel !== 'ALL') {
      return [[filterChannel, sourcesByChannel[filterChannel] || []] as const];
    }
    return Object.entries(sourcesByChannel).filter(
      ([ch, list]) => list.length > 0 || KNOWN_CHANNELS.includes(ch)
    );
  }, [filterChannel, sourcesByChannel]);

  const toggleTargetChannel = (channelId: string) => {
    setSelectedChannels((prev) =>
      prev.includes(channelId)
        ? prev.filter((ch) => ch !== channelId)
        : [...prev, channelId]
    );
  };

  const handleAddCustomChannel = () => {
    const clean = customChannelInput.trim();
    if (!clean) return;
    if (!extraChannels.includes(clean)) {
      setExtraChannels((prev) => [...prev, clean]);
    }
    if (!selectedChannels.includes(clean)) {
      setSelectedChannels((prev) => [...prev, clean]);
    }
    setForm((prev) => ({ ...prev, id_tiktok: clean }));
    setCustomChannelInput('');
  };

  const updateGroupRow = (index: number, field: keyof GroupRowInput, value: string) => {
    setGroupRows((prev) =>
      prev.map((row, idx) => (idx === index ? { ...row, [field]: value } : row))
    );
  };

  const addGroupRow = () => {
    setGroupRows((prev) => [...prev, { source_name: '', source_url: '' }]);
  };

  const removeGroupRow = (index: number) => {
    setGroupRows((prev) => (prev.length <= 1 ? [{ source_name: '', source_url: '' }] : prev.filter((_, idx) => idx !== index)));
  };

  const reset = () => {
    const defaultCh = filterChannel !== 'ALL' ? filterChannel : DEFAULT_CHANNEL;
    setForm(emptyForm(defaultCh));
    setSelectedChannels([defaultCh]);
    setGroupRows([{ source_name: '', source_url: '' }]);
    setBulkText('');
    setEditingId(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) return;

    if (editingId) {
      if (!form.source_name.trim() || !form.source_url.trim()) {
        alert('Hãy nhập Tên nhóm và URL nhóm.');
        return;
      }
      setSubmitting(true);
      try {
        await parseResponse(
          await fetch(`/api/facebook/group-sources/${editingId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(form),
          })
        );
        reset();
        onRefresh();
      } catch (error) {
        alert(`Lỗi: ${error instanceof Error ? error.message : error}`);
      } finally {
        setSubmitting(false);
      }
      return;
    }

    const targetChannels = selectedChannels.map((c) => c.trim()).filter(Boolean);
    if (targetChannels.length === 0) {
      alert('Hãy chọn ít nhất 1 kênh đích!');
      return;
    }

    const rawEntries: GroupRowInput[] = bulkMode
      ? parseBulkLines(bulkText)
      : groupRows
          .map((row, idx) => ({
            source_name: row.source_name.trim() || inferGroupNameFromUrl(row.source_url, idx + 1),
            source_url: row.source_url.trim(),
          }))
          .filter((row) => row.source_url.length > 0);

    if (rawEntries.length === 0) {
      alert('Hãy nhập ít nhất 1 URL Facebook Group (https://www.facebook.com/groups/...).');
      return;
    }

    const itemsPayload = targetChannels.flatMap((channelId) =>
      rawEntries.map((entry) => ({
        id_tiktok: channelId,
        source_name: entry.source_name,
        source_url: entry.source_url,
        edit_mode: form.edit_mode,
        max_video_age_hours: form.max_video_age_hours,
        max_videos_per_scan: form.max_videos_per_scan,
        delogo: form.delogo,
        hide_chrome: form.hide_chrome,
      }))
    );

    setSubmitting(true);
    try {
      const resData = await parseResponse(
        await fetch('/api/facebook/group-sources', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ items: itemsPayload }),
        })
      );
      reset();
      onRefresh();
      if (onRefreshPages) onRefreshPages();
      if (resData.page_count > 0 && resData.group_count > 0) {
        alert(`✅ Đã tự động phân loại và lưu: ${resData.group_count} nguồn Group + ${resData.page_count} nguồn Page!`);
      } else if (resData.page_count > 0 && !resData.group_count) {
        alert(`✅ Tự động nhận diện link Fanpage: Đã chuyển và lưu ${resData.page_count} nguồn sang mục Nguồn Page!`);
      }
    } catch (error) {
      alert(`Lỗi: ${error instanceof Error ? error.message : error}`);
    } finally {
      setSubmitting(false);
    }
  };

  const edit = (source: GroupSource) => {
    const ch = String(source.id_tiktok || DEFAULT_CHANNEL);
    setEditingId(source.id);
    setSelectedChannels([ch]);
    setForm({
      id_tiktok: ch,
      source_name: String(source.source_name || ''),
      source_url: String(source.source_url || ''),
      edit_mode: String(source.edit_mode || FACEBOOK_GROUP_EDIT_MODE_HOOK),
      max_video_age_hours: source.max_video_age_hours ?? 48,
      max_videos_per_scan: source.max_videos_per_scan ?? 5,
      delogo: String(source.delogo || ''),
      hide_chrome: !!source.hide_chrome,
    });
  };

  const remove = async (id: number) => {
    try {
      await parseResponse(
        await fetch(`/api/facebook/group-sources/${id}`, {
          method: 'DELETE',
        })
      );
      onRefresh();
    } catch (error) {
      alert(`Lỗi: ${error instanceof Error ? error.message : error}`);
    }
  };

  const quickSelectChannelForAdding = (channelId: string) => {
    setEditingId(null);
    setSelectedChannels([channelId]);
    setForm((prev) => ({ ...prev, id_tiktok: channelId }));
    setFilterChannel(channelId);
  };

  return (
    <div className="grid">
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
          <h3 id="fb-group-form-heading">{editingId ? 'Sửa nguồn Group' : 'Thêm nguồn Facebook Group (Nhiều nguồn & Nhiều kênh)'}</h3>
          <button type="button" className="btn" onClick={onLogin} disabled={auth.login_running}>
            <KeyRound size={16} />
            {auth.login_running
              ? 'Đang chờ đăng nhập...'
              : auth.logged_in
                ? 'Facebook đã đăng nhập'
                : 'Đăng nhập Facebook'}
          </button>
        </div>
        <p style={{ color: 'var(--text-secondary)', marginTop: '0.5rem', fontSize: '0.85rem' }}>
          Chọn 1 hoặc nhiều kênh đích bên dưới, sau đó thêm 1 hoặc nhiều Group cùng lúc. Mỗi kênh sẽ tự động dùng Via Facebook riêng của kênh đó để quét bài.
        </p>

        <form aria-labelledby="fb-group-form-heading" onSubmit={submit}>
          {/* 1. CHỌN KÊNH ĐÍCH */}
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
                      <input
                        type="checkbox"
                        name="target_channels"
                        value={ch}
                        checked={checked}
                        onChange={() => toggleTargetChannel(ch)}
                      />
                      <span>{ch}</span>
                      <span style={{ fontSize: '0.75rem', opacity: 0.7 }}>({count})</span>
                    </label>
                  );
                })}
              </div>
              <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: '0.25rem 0.6rem', fontSize: '0.78rem' }}
                  onClick={() => setSelectedChannels(allChannels)}
                >
                  Chọn tất cả kênh
                </button>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: '0.25rem 0.6rem', fontSize: '0.78rem' }}
                  onClick={() => setSelectedChannels([DEFAULT_CHANNEL])}
                >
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
                  <button
                    type="button"
                    className="btn"
                    style={{ padding: '0.25rem 0.6rem', fontSize: '0.78rem' }}
                    onClick={handleAddCustomChannel}
                  >
                    + Thêm kênh
                  </button>
                </div>
              </div>
            </fieldset>
          )}

          {/* 2. NHẬP NGUỒN GROUP */}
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
                <span className="form-label" style={{ margin: 0 }}>
                  2. Danh sách Hội Nhóm cần thêm:
                </span>
                <div style={{ display: 'flex', gap: '0.4rem' }}>
                  <button
                    type="button"
                    className={`btn ${!bulkMode ? 'btn-primary' : ''}`}
                    style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
                    onClick={() => setBulkMode(false)}
                  >
                    <ListPlus size={14} /> Nhập từng dòng ({groupRows.length})
                  </button>
                  <button
                    type="button"
                    className={`btn ${bulkMode ? 'btn-primary' : ''}`}
                    style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
                    onClick={() => setBulkMode(true)}
                  >
                    <Layers size={14} /> Dán nhanh nhiều link
                  </button>
                </div>
              </div>

              {!bulkMode ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                  {groupRows.map((row, index) => {
                    const detectedType = detectFacebookUrlType(row.source_url);
                    return (
                      <div
                        key={index}
                        style={{
                          display: 'grid',
                          gridTemplateColumns: '1fr 1.4fr auto auto',
                          gap: '0.5rem',
                          alignItems: 'center',
                        }}
                      >
                        <input
                          type="text"
                          name={`source_name_${index}`}
                          aria-label={`Tên nguồn dòng ${index + 1}`}
                          className="form-input"
                          placeholder={`Tên nhóm/page #${index + 1} (tự lấy theo URL)`}
                          value={row.source_name}
                          onChange={(e) => updateGroupRow(index, 'source_name', e.target.value)}
                        />
                        <input
                          type="text"
                          name={`source_url_${index}`}
                          aria-label={`URL nguồn dòng ${index + 1}`}
                          className="form-input"
                          placeholder="Dán link Group hoặc Page Facebook..."
                          value={row.source_url}
                          onChange={(e) => updateGroupRow(index, 'source_url', e.target.value)}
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
                          title="Xóa dòng này"
                          style={{ padding: '0.45rem', color: 'var(--danger)', background: 'transparent' }}
                          onClick={() => removeGroupRow(index)}
                        >
                          <Trash2 size={16} />
                        </button>
                      </div>
                    );
                  })}
                  <div>
                    <button
                      type="button"
                      className="btn"
                      style={{ padding: '0.35rem 0.75rem', fontSize: '0.82rem', marginTop: '0.25rem' }}
                      onClick={addGroupRow}
                    >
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

          {/* 3. CẤU HÌNH CHUNG CHO NGUỒN */}
          <div className="grid" style={{ gridTemplateColumns: '1fr 1fr', marginTop: '1rem', gap: '1rem' }}>
            <div className="form-group">
              <label className="form-label" htmlFor="group-edit-mode">Chế độ biên tập:</label>
              <select
                id="group-edit-mode"
                name="edit_mode"
                className="form-input"
                value={form.edit_mode}
                onChange={(event) => setForm({ ...form, edit_mode: event.target.value })}
              >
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
                <input
                  type="checkbox"
                  name="hide_chrome"
                  checked={form.hide_chrome}
                  onChange={(event) => setForm({ ...form, hide_chrome: event.target.checked })}
                />
                <span>Ẩn Chrome (chạy ngầm không hiển thị cửa sổ khi gọi ChatGPT)</span>
              </label>
            </div>
          </div>

          <div style={{ display: 'flex', gap: '0.75rem', marginTop: '1.25rem' }}>
            <button type="submit" className="btn btn-primary" style={{ flex: 1, justifyContent: 'center' }} disabled={submitting}>
              {editingId ? <Save size={18} /> : <Plus size={18} />}
              {submitting
                ? 'Đang lưu...'
                : editingId
                  ? 'Lưu cập nhật Group'
                  : `Thêm nguồn Group cho ${selectedChannels.length} kênh`}
            </button>
            {editingId && (
              <button type="button" className="btn" onClick={reset}>
                <X size={18} /> Hủy
              </button>
            )}
          </div>
        </form>
      </div>

      {/* DANH SÁCH NGUỒN GROUP THEO KÊNH */}
      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          <h3>Nguồn Group đang theo dõi ({sources.length})</h3>
          <button type="button" className="btn" style={{ background: 'var(--sidebar-bg)' }} onClick={onRefresh}>
            <RefreshCw size={16} /> Làm mới
          </button>
        </div>

        {/* Thanh lọc theo kênh */}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginTop: '0.85rem' }}>
          <button
            type="button"
            className={`btn ${filterChannel === 'ALL' ? 'btn-primary' : ''}`}
            style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
            onClick={() => setFilterChannel('ALL')}
          >
            Tất cả ({sources.length})
          </button>
          {allChannels.map((ch) => {
            const count = (sourcesByChannel[ch] || []).length;
            return (
              <button
                key={ch}
                type="button"
                className={`btn ${filterChannel === ch ? 'btn-primary' : ''}`}
                style={{ padding: '0.28rem 0.65rem', fontSize: '0.78rem' }}
                onClick={() => setFilterChannel(ch)}
              >
                {ch} ({count})
              </button>
            );
          })}
        </div>

        <div style={{ marginTop: '1rem', display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          {visibleChannelGroups.map(([channelId, channelSources]) => (
            <div
              key={channelId}
              style={{
                border: '1px solid var(--border)',
                borderRadius: '10px',
                padding: '0.75rem',
                background: 'rgba(255,255,255,0.02)',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem', flexWrap: 'wrap', gap: '0.5rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                  <strong style={{ color: '#93c5fd', fontSize: '0.92rem' }}>📺 Kênh: {channelId}</strong>
                  <span style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                    ({channelSources.length} nhóm)
                  </span>
                </div>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: '0.22rem 0.6rem', fontSize: '0.76rem' }}
                  onClick={() => quickSelectChannelForAdding(channelId)}
                >
                  <Plus size={13} /> Chọn kênh này để thêm Group
                </button>
              </div>

              {channelSources.length === 0 ? (
                <p style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', margin: '0.25rem 0' }}>
                  Chưa có nguồn Group nào cho kênh <strong>{channelId}</strong>.
                </p>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
                    <thead>
                      <tr style={{ borderBottom: '1px solid var(--border)' }}>
                        <th style={{ padding: '0.45rem' }}>Tên Group</th>
                        <th style={{ padding: '0.45rem' }}>Chế độ</th>
                        <th style={{ padding: '0.45rem' }}>URL</th>
                        <th style={{ padding: '0.45rem' }}>Mốc bài gần nhất</th>
                        <th style={{ padding: '0.45rem' }}>Số bài</th>
                        <th style={{ padding: '0.45rem' }}>Max giờ</th>
                        <th style={{ padding: '0.45rem' }}>Ẩn Chrome</th>
                        <th style={{ padding: '0.45rem' }}>Hành động</th>
                      </tr>
                    </thead>
                    <tbody>
                      {channelSources.map((source) => (
                        <tr key={source.id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                          <td style={{ padding: '0.45rem', fontWeight: 600 }}>{source.source_name}</td>
                          <td style={{ padding: '0.45rem' }}>
                            {source.edit_mode === FACEBOOK_GROUP_EDIT_MODE_HOOK ? 'Hook + tiếng gốc' : 'Full AI'}
                          </td>
                          <td style={{ padding: '0.45rem', color: 'var(--info)', maxWidth: '210px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            <a href={source.source_url} target="_blank" rel="noreferrer" style={{ color: 'var(--info)' }}>
                              {source.source_url}
                            </a>
                          </td>
                          <td style={{ padding: '0.45rem', fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                            {source.last_video_id ? (
                              <span title={source.last_scan_at ? `Quét lúc: ${new Date(source.last_scan_at).toLocaleString('vi-VN')}` : ''}>
                                📌 <code>{source.last_video_id}</code>
                              </span>
                            ) : (
                              <span>Chưa quét</span>
                            )}
                          </td>
                          <td style={{ padding: '0.45rem' }}>{source.max_videos_per_scan ?? 5}</td>
                          <td style={{ padding: '0.45rem' }}>{source.max_video_age_hours ?? 48}</td>
                          <td style={{ padding: '0.45rem' }}>{source.hide_chrome ? 'Có' : 'Không'}</td>
                          <td style={{ padding: '0.45rem', whiteSpace: 'nowrap' }}>
                            <button
                              type="button"
                              className="btn"
                              style={{ background: 'transparent', color: 'var(--info)', padding: '0.25rem' }}
                              onClick={() => edit(source)}
                            >
                              <Pencil size={15} />
                            </button>
                            <button
                              type="button"
                              className="btn"
                              style={{ background: 'transparent', color: 'var(--danger)', padding: '0.25rem' }}
                              onClick={() => remove(source.id)}
                            >
                              <Trash2 size={15} />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
