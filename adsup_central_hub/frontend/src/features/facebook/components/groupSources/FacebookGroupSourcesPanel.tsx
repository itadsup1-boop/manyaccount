import { type FormEvent, useMemo, useState } from 'react';
import { useAuth } from '../../../../context/AuthContext';
import {
  DEFAULT_CHANNEL,
  FACEBOOK_GROUP_EDIT_MODE_HOOK,
  KNOWN_CHANNELS,
  emptyGroupSourceForm,
  inferGroupNameFromUrl,
  parseBulkLines,
  type GroupRowInput,
  type GroupSource,
  type GroupSourceForm,
} from '../../facebookUrlUtils';
import { FacebookGroupSourceForm } from './FacebookGroupSourceForm';
import { FacebookGroupSourcesList } from './FacebookGroupSourcesList';

type Props = {
  sources: GroupSource[];
  channels?: string[];
  auth: { logged_in?: boolean; login_running?: boolean };
  onRefresh: () => void;
  onRefreshPages?: () => void;
  onLogin: () => void;
};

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
  const { isAdmin } = useAuth();
  const [form, setForm] = useState<GroupSourceForm>(emptyGroupSourceForm());
  const [selectedChannels, setSelectedChannels] = useState<string[]>(
    isAdmin ? [DEFAULT_CHANNEL] : (channels[0] ? [channels[0]] : []),
  );
  const [customChannelInput, setCustomChannelInput] = useState<string>('');
  const [extraChannels, setExtraChannels] = useState<string[]>([]);
  const [groupRows, setGroupRows] = useState<GroupRowInput[]>([{ source_name: '', source_url: '' }]);
  const [bulkMode, setBulkMode] = useState<boolean>(false);
  const [bulkText, setBulkText] = useState<string>('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [filterChannel, setFilterChannel] = useState<string>('ALL');
  const [submitting, setSubmitting] = useState<boolean>(false);

  const allChannels = useMemo(() => {
    const set = new Set<string>([
      ...(isAdmin ? KNOWN_CHANNELS : []),
      ...channels.filter(Boolean),
      ...extraChannels.filter(Boolean),
      ...sources.map((s) => String(s.id_tiktok || '').trim()).filter(Boolean),
    ]);
    return Array.from(set);
  }, [channels, extraChannels, isAdmin, sources]);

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
      ([ch, list]) => list.length > 0 || KNOWN_CHANNELS.includes(ch),
    );
  }, [filterChannel, sourcesByChannel]);

  const toggleTargetChannel = (channelId: string) => {
    setSelectedChannels((prev) =>
      prev.includes(channelId) ? prev.filter((ch) => ch !== channelId) : [...prev, channelId],
    );
  };

  const handleAddCustomChannel = () => {
    const clean = customChannelInput.trim();
    if (!clean) return;
    if (!extraChannels.includes(clean)) setExtraChannels((prev) => [...prev, clean]);
    if (!selectedChannels.includes(clean)) setSelectedChannels((prev) => [...prev, clean]);
    setForm((prev) => ({ ...prev, id_tiktok: clean }));
    setCustomChannelInput('');
  };

  const updateGroupRow = (index: number, field: keyof GroupRowInput, value: string) => {
    setGroupRows((prev) => prev.map((row, idx) => (idx === index ? { ...row, [field]: value } : row)));
  };

  const addGroupRow = () => setGroupRows((prev) => [...prev, { source_name: '', source_url: '' }]);
  const removeGroupRow = (index: number) =>
    setGroupRows((prev) => (prev.length <= 1 ? [{ source_name: '', source_url: '' }] : prev.filter((_, idx) => idx !== index)));

  const reset = () => {
    const defaultCh = filterChannel !== 'ALL' ? filterChannel : DEFAULT_CHANNEL;
    setForm(emptyGroupSourceForm(defaultCh));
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
          }),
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
      })),
    );

    setSubmitting(true);
    try {
      const resData = await parseResponse(
        await fetch('/api/facebook/group-sources', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ items: itemsPayload }),
        }),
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
      await parseResponse(await fetch(`/api/facebook/group-sources/${id}`, { method: 'DELETE' }));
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
      <FacebookGroupSourceForm
        form={form}
        setForm={setForm}
        editingId={editingId}
        submitting={submitting}
        auth={auth}
        allChannels={allChannels}
        sourcesByChannel={sourcesByChannel}
        selectedChannels={selectedChannels}
        setSelectedChannels={setSelectedChannels}
        customChannelInput={customChannelInput}
        setCustomChannelInput={setCustomChannelInput}
        groupRows={groupRows}
        bulkMode={bulkMode}
        setBulkMode={setBulkMode}
        bulkText={bulkText}
        setBulkText={setBulkText}
        onLogin={onLogin}
        onSubmit={submit}
        onReset={reset}
        onToggleTargetChannel={toggleTargetChannel}
        onAddCustomChannel={handleAddCustomChannel}
        onUpdateGroupRow={updateGroupRow}
        onAddGroupRow={addGroupRow}
        onRemoveGroupRow={removeGroupRow}
      />

      <FacebookGroupSourcesList
        sources={sources}
        allChannels={allChannels}
        sourcesByChannel={sourcesByChannel}
        visibleChannelGroups={visibleChannelGroups}
        filterChannel={filterChannel}
        setFilterChannel={setFilterChannel}
        onRefresh={onRefresh}
        onQuickSelectChannel={quickSelectChannelForAdding}
        onEdit={edit}
        onRemove={remove}
      />
    </div>
  );
}
