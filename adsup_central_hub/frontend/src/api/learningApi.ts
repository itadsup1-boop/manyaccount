import { apiDelete, apiGet, apiPost } from './http';

export const learningApi = {
  getOverview: <T = any>() => apiGet<T>('/api/learning/overview'),
  syncMetrics: (timeframe = 'month') => apiPost('/api/learning/sync', { timeframe }),
  runAll: () => apiPost('/api/learning/run-all'),
  runChannelCritic: (channelId: string) =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/run-critic`),
  setChannelMode: (channelId: string, mode: 'semi_auto' | 'full_auto') =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/mode`, { mode }),
  toggleChannelEnabled: (channelId: string, enabled: boolean) =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/toggle`, { enabled }),
  approvePending: (channelId: string, promptLessons?: string[]) =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/approve`, {
      prompt_lessons: promptLessons,
    }),
  rejectPending: (channelId: string) =>
    apiPost(`/api/learning/channel/${encodeURIComponent(channelId)}/reject`),
  rollback: (channelId: string, targetVersion?: number) =>
    apiPost(
      `/api/learning/channel/${encodeURIComponent(channelId)}/rollback`,
      targetVersion !== undefined ? { target_version: targetVersion } : {},
    ),

  // Knowledge Vault (RAG) & Active Distillation
  listKnowledge: <T = any>(params: {
    channel_id?: string;
    kind?: string;
    status?: string;
    q?: string;
    include_global?: boolean;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.channel_id) qs.set('channel_id', params.channel_id);
    if (params.kind) qs.set('kind', params.kind);
    if (params.status) qs.set('status', params.status);
    if (params.q) qs.set('q', params.q);
    if (params.include_global !== undefined) qs.set('include_global', String(params.include_global));
    if (params.limit) qs.set('limit', String(params.limit));
    return apiGet<T>(`/api/learning/knowledge?${qs.toString()}`);
  },
  getKnowledgeGraph: <T = any>(includeArchived = false) =>
    apiGet<T>(`/api/learning/knowledge/graph?include_archived=${includeArchived ? 'true' : 'false'}`),
  createKnowledge: <T = any>(payload: {
    channel_id: string;
    kind: string;
    title?: string;
    content: string;
    example_text?: string;
    tags?: string[] | string;
    source?: string;
    confidence?: number;
  }) => apiPost<T>('/api/learning/knowledge', payload),
  distillKnowledge: <T = any>(payload: {
    channel_id: string;
    raw_text: string;
    source_type: 'document' | 'competitor';
    source_label?: string;
  }) => apiPost<T>('/api/learning/knowledge/distill', payload),
  backfillKnowledge: <T = any>() => apiPost<T>('/api/learning/knowledge/backfill', {}),
  seedGlobalCraft: <T = any>() => apiPost<T>('/api/learning/knowledge/seed-craft', {}),
  searchKnowledgeRag: <T = any>(payload: {
    channel_id: string;
    query_text: string;
    top_k?: number;
  }) => apiPost<T>('/api/learning/knowledge/search', payload),
  feedbackKnowledge: <T = any>(
    entryId: number,
    action: 'upvote' | 'downvote' | 'archive' | 'restore',
  ) => apiPost<T>(`/api/learning/knowledge/${entryId}/feedback`, { action }),
  deleteKnowledge: <T = any>(entryId: number) =>
    apiDelete<T>(`/api/learning/knowledge/${entryId}`),

  // Hypothesis Verification Loop
  listHypotheses: <T = any>(params: { channel_id?: string; status?: string; limit?: number }) => {
    const qs = new URLSearchParams();
    if (params.channel_id) qs.set('channel_id', params.channel_id);
    if (params.status) qs.set('status', params.status);
    if (params.limit) qs.set('limit', String(params.limit));
    return apiGet<T>(`/api/learning/hypotheses?${qs.toString()}`);
  },
  createHypothesis: <T = any>(payload: {
    channel_id: string;
    hypothesis: string;
    target_metric?: 'median_views' | 'median_score' | 'shares_per_1k';
    baseline_value?: number;
    linked_entry_id?: number;
    min_wait_hours?: number;
  }) => apiPost<T>('/api/learning/hypotheses', payload),
  evaluateHypotheses: <T = any>(force = false) =>
    apiPost<T>('/api/learning/hypotheses/evaluate', { force }),

  // Auto-Knowledge Harvester (URL / RSS / YouTube / Google Trends VN)
  listKnowledgeSources: <T = any>(params: {
    channel_id?: string;
    include_global?: boolean;
    history_limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.channel_id) qs.set('channel_id', params.channel_id);
    if (params.include_global !== undefined) qs.set('include_global', String(params.include_global));
    if (params.history_limit) qs.set('history_limit', String(params.history_limit));
    return apiGet<T>(`/api/learning/knowledge/sources?${qs.toString()}`);
  },
  addKnowledgeSource: <T = any>(payload: {
    channel_id: string;
    url: string;
    source_type?: string;
    label?: string;
    max_items_per_run?: number;
  }) => apiPost<T>('/api/learning/knowledge/sources', payload),
  seedDefaultKnowledgeSources: <T = any>() =>
    apiPost<T>('/api/learning/knowledge/sources/seed-defaults', {}),
  toggleKnowledgeSource: <T = any>(sourceId: number, enabled: boolean) =>
    apiPost<T>(`/api/learning/knowledge/sources/${sourceId}/toggle`, { enabled }),
  deleteKnowledgeSource: <T = any>(sourceId: number) =>
    apiDelete<T>(`/api/learning/knowledge/sources/${sourceId}`),
  runKnowledgeSource: <T = any>(sourceId: number) =>
    apiPost<T>(`/api/learning/knowledge/sources/${sourceId}/run`, {}),
  harvestKnowledgeUrl: <T = any>(payload: {
    channel_id: string;
    url: string;
    source_label?: string;
    force?: boolean;
  }) => apiPost<T>('/api/learning/knowledge/harvest-url', payload),
  runChannelKnowledgeHarvest: <T = any>(channelId?: string) =>
    apiPost<T>('/api/learning/knowledge/harvest-run', { channel_id: channelId || '' }),
};
