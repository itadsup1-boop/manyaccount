import { useCallback, useEffect, useMemo, useState } from 'react';
import { chromeProfilesApi } from '../../api/chromeProfilesApi';
import type { ChromeProfile, ChromeProfilesResponse } from './types';

const EMPTY_DATA: ChromeProfilesResponse = { profiles: [], sources: [], known_channels: [] };

export function useChromeProfilesController() {
  const [data, setData] = useState<ChromeProfilesResponse>(EMPTY_DATA);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [query, setQuery] = useState('');
  const [sourceFilter, setSourceFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [selectedKey, setSelectedKey] = useState('');
  const [busyAction, setBusyAction] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const response = await chromeProfilesApi.list();
      setData(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không tải được danh sách profile.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const filteredProfiles = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return data.profiles.filter((profile) => {
      const toolSearch = (profile.used_by_tools || []).join(' ');
      const matchesText =
        !keyword ||
        [profile.name, profile.channel, profile.source_label, toolSearch].some((value) =>
          value.toLowerCase().includes(keyword),
        );
      const matchesSource = sourceFilter === 'all' || profile.source_id === sourceFilter;
      const matchesStatus = statusFilter === 'all' || profile.status === statusFilter;
      return matchesText && matchesSource && matchesStatus;
    });
  }, [data.profiles, query, sourceFilter, statusFilter]);

  useEffect(() => {
    if (!filteredProfiles.length) {
      setSelectedKey('');
      return;
    }
    if (!filteredProfiles.some((profile) => profile.key === selectedKey)) {
      setSelectedKey(filteredProfiles[0].key);
    }
  }, [filteredProfiles, selectedKey]);

  const selectedProfile =
    filteredProfiles.find((profile) => profile.key === selectedKey) || null;

  const run = async (action: string, work: () => Promise<string>) => {
    setBusyAction(action);
    setError('');
    setNotice('');
    try {
      const msg = await work();
      setNotice(msg);
      await load();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Thao tác thất bại.');
      return false;
    } finally {
      setBusyAction('');
    }
  };

  const openProfile = (profile: ChromeProfile) =>
    run(`open:${profile.key}`, async () => {
      await chromeProfilesApi.open(profile.source_id, profile.name);
      return `Đã mở cửa sổ Chrome bằng profile ${profile.name}.`;
    });

  const syncProfileToTargets = (
    profile: ChromeProfile,
    targetKeys: string[],
    newChannels: string[] = [],
  ) =>
    run(`sync:${profile.key}`, async () => {
      const res = await chromeProfilesApi.syncToTargets(
        profile.source_id,
        profile.name,
        targetKeys,
        newChannels,
      );
      const skipNote = res.skipped_running?.length
        ? ` (bỏ qua ${res.skipped_running.length} profile đang mở trình duyệt)`
        : '';
      return `Đã nhân bản từ "${profile.name}" sang ${res.cloned_count} profile thành công${skipNote}.`;
    });

  const deleteProfile = (profile: ChromeProfile, confirmation: string) =>
    run(`delete:${profile.key}`, async () => {
      await chromeProfilesApi.remove(profile.source_id, profile.name, confirmation);
      return `Đã xóa profile ${profile.name}.`;
    });

  const importCookiesToProfile = (
    profile: ChromeProfile,
    rawCookies: string,
    targetKeys: string[] = [],
  ) =>
    run(`cookies:${profile.key}`, async () => {
      const res = await chromeProfilesApi.importCookies(
        profile.source_id,
        profile.name,
        rawCookies,
        targetKeys,
      );
      const syncMsg = res.synced_count
        ? ` và nhân bản luôn sang ${res.synced_count} profile khác`
        : '';
      return `Đã nạp ${res.added} cookie chuẩn Playwright vào "${profile.name}"${syncMsg}.`;
    });

  return {
    data,
    loading,
    error,
    notice,
    query,
    setQuery,
    sourceFilter,
    setSourceFilter,
    statusFilter,
    setStatusFilter,
    selectedKey,
    setSelectedKey,
    filteredProfiles,
    selectedProfile,
    busyAction,
    load,
    openProfile,
    syncProfileToTargets,
    importCookiesToProfile,
    deleteProfile,
  };
}
