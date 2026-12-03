import { useEffect, useState } from 'react';
import { learningApi } from '../../api/learningApi';
import type { ChannelLearningItem, LearningNotice, LearningSubTab } from './types';

export function useAILearningController() {
  const [channels, setChannels] = useState<ChannelLearningItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [syncedAt, setSyncedAt] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(true);
  const [busyAction, setBusyAction] = useState<string>('');
  const [notice, setNotice] = useState<LearningNotice | null>(null);
  const [editedLessonsText, setEditedLessonsText] = useState<string>('');
  const [activeSubTab, setActiveSubTab] = useState<LearningSubTab>('playbook');

  const loadOverview = async () => {
    setLoading(true);
    try {
      const data = await learningApi.getOverview<{ channels?: ChannelLearningItem[]; synced_at?: string }>();
      const list: ChannelLearningItem[] = data.channels || [];
      setChannels(list);
      setSyncedAt(data.synced_at || '');
      if (list.length > 0 && (!selectedId || !list.some((c) => c.channel_id === selectedId))) {
        setSelectedId(list[0].channel_id);
      }
    } catch (err) {
      setNotice({ type: 'err', text: `Không tải được dữ liệu AI Tự Học: ${err}` });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadOverview();
  }, []);

  const current = channels.find((c) => c.channel_id === selectedId) || channels[0] || null;

  useEffect(() => {
    if (current?.pending_playbook?.prompt_lessons) {
      setEditedLessonsText(current.pending_playbook.prompt_lessons.join('\n'));
    } else {
      setEditedLessonsText('');
    }
  }, [current?.channel_id, current?.pending_playbook?.created_at]);

  const executeAction = async (
    actionKey: string,
    task: () => Promise<any>,
    successMsg?: string,
  ) => {
    setBusyAction(actionKey);
    setNotice(null);
    try {
      const data = await task();
      const warn = data?.warning ? ` (Lưu ý: ${data.warning})` : '';
      setNotice({ type: 'ok', text: (successMsg || 'Đã cập nhật thành công!') + warn });
      await loadOverview();
    } catch (err) {
      setNotice({ type: 'err', text: String(err) });
    } finally {
      setBusyAction('');
    }
  };

  const handleSyncMetrics = () =>
    executeAction(
      'sync',
      () => learningApi.syncMetrics('month'),
      'Đã đồng bộ số liệu mới nhất từ TikTok Analytics!',
    );

  const handleRunAll = () =>
    executeAction(
      'run-all',
      () => learningApi.runAll(),
      'Đã chạy AI Tự Học cho toàn bộ 6 kênh!',
    );

  const handleToggleMode = () => {
    if (!current) return;
    const nextMode = current.mode === 'semi_auto' ? 'full_auto' : 'semi_auto';
    return executeAction(
      'mode',
      () => learningApi.setChannelMode(current.channel_id, nextMode),
      `Đã chuyển kênh ${current.channel_id} sang chế độ ${nextMode === 'full_auto' ? 'Tự động hoàn toàn' : 'Bán tự động'}.`,
    );
  };

  const handleToggleEnabled = () => {
    if (!current) return;
    const nextEnabled = !current.enabled;
    return executeAction(
      'toggle',
      () => learningApi.toggleChannelEnabled(current.channel_id, nextEnabled),
      `${nextEnabled ? 'Đã bật' : 'Đã tắt'} tự động bơm bài học vào Prompt cho kênh ${current.channel_id}.`,
    );
  };

  const handleRunChannelCritic = () => {
    if (!current) return;
    return executeAction(
      'critic',
      () => learningApi.runChannelCritic(current.channel_id),
      `Đã chạy AI Tự Học cho kênh ${current.channel_id}!`,
    );
  };

  const handleRollback = () => {
    if (!current) return;
    return executeAction(
      'rollback',
      () => learningApi.rollback(current.channel_id),
      `Đã Rollback kênh ${current.channel_id} về phiên bản Playbook trước đó.`,
    );
  };

  const handleApprove = () => {
    if (!current) return;
    const lessons = editedLessonsText
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean);
    return executeAction(
      'approve',
      () => learningApi.approvePending(current.channel_id, lessons.length > 0 ? lessons : undefined),
      `Đã duyệt & kích hoạt Playbook mới cho kênh ${current.channel_id}!`,
    );
  };

  const handleReject = () => {
    if (!current) return;
    return executeAction(
      'reject',
      () => learningApi.rejectPending(current.channel_id),
      'Đã bỏ qua bản đề xuất Playbook này.',
    );
  };

  return {
    channels,
    selectedId,
    setSelectedId,
    current,
    syncedAt,
    loading,
    busyAction,
    notice,
    editedLessonsText,
    setEditedLessonsText,
    activeSubTab,
    setActiveSubTab,
    handleSyncMetrics,
    handleRunAll,
    handleToggleMode,
    handleToggleEnabled,
    handleRunChannelCritic,
    handleRollback,
    handleApprove,
    handleReject,
  };
}
