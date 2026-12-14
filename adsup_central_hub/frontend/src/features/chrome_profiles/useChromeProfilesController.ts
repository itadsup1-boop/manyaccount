import { useCallback, useEffect, useMemo, useState } from 'react';
import { chromeProfilesApi } from '../../api/chromeProfilesApi';
import type { ChromeProfile, ChromeProfilesResponse } from './types';

const EMPTY_DATA: ChromeProfilesResponse = { profiles: [], sources: [] };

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

  useEffect(() => { void load(); }, [load]);

  const filteredProfiles = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    return data.profiles.filter((profile) => {
      const matchesText = !keyword || [profile.name, profile.channel, profile.source_label]
        .some((value) => value.toLowerCase().includes(keyword));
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

  const selectedProfile = filteredProfiles.find((profile) => profile.key === selectedKey) || null;

  const run = async (action: string, work: () => Promise<unknown>, success: string) => {
    setBusyAction(action);
    setError('');
    setNotice('');
    try {
      await work();
      setNotice(success);
      await load();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Thao tác thất bại.');
      return false;
    } finally {
      setBusyAction('');
    }
  };

  const openProfile = (profile: ChromeProfile) => run(
    `open:${profile.key}`,
    () => chromeProfilesApi.open(profile.source_id, profile.name),
    `Đã mở Chrome bằng profile ${profile.name}.`,
  );
  const cloneProfile = (profile: ChromeProfile, channel: string) => run(
    `clone:${profile.key}`,
    () => chromeProfilesApi.clone(profile.source_id, profile.name, channel),
    `Đã nhân bản profile cho kênh ${channel}.`,
  );
  const deleteProfile = (profile: ChromeProfile, confirmation: string) => run(
    `delete:${profile.key}`,
    () => chromeProfilesApi.remove(profile.source_id, profile.name, confirmation),
    `Đã xóa profile ${profile.name}.`,
  );

  return {
    data, loading, error, notice, query, setQuery, sourceFilter, setSourceFilter,
    statusFilter, setStatusFilter, selectedKey, setSelectedKey, filteredProfiles,
    selectedProfile, busyAction, load, openProfile, cloneProfile, deleteProfile,
  };
}

