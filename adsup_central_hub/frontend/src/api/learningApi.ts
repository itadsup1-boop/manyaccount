import { apiDelete, apiGet, apiPatch, apiPost } from './http';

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
    source?: string;
    status?: string;
    q?: string;
    include_global?: boolean;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.channel_id) qs.set('channel_id', params.channel_id);
    if (params.kind) qs.set('kind', params.kind);
    if (params.source) qs.set('source', params.source);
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
    source_url?: string;
    publisher_name?: string;
    evidence_excerpt?: string;
  }) => apiPost<T>('/api/learning/knowledge', payload),
  updateKnowledge: <T = any>(
    entryId: number,
    payload: {
      title?: string;
      content?: string;
      example_text?: string;
      tags?: string[] | string;
      kind?: string;
      source_url?: string;
      publisher_name?: string;
      evidence_excerpt?: string;
    },
  ) => apiPatch<T>(`/api/learning/knowledge/${entryId}`, payload),
  backfillEmbeddings: <T = any>(payload?: { only_active?: boolean; force?: boolean }) =>
    apiPost<T>('/api/learning/knowledge/embeddings/backfill', payload || {}),
  distillKnowledge: <T = any>(payload: {
    channel_id: string;
    raw_text: string;
    source_type:
      | 'operator_note'
      | 'competitor_video'
      | 'publisher_article'
      | 'trend_signal'
      | 'document'
      | 'competitor';
    source_label?: string;
    source_url?: string;
    publisher_name?: string;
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
    action: 'approve' | 'upvote' | 'downvote' | 'reject' | 'archive' | 'restore',
  ) => apiPost<T>(`/api/learning/knowledge/${entryId}/feedback`, { action }),
  deleteKnowledge: <T = any>(entryId: number) =>
    apiDelete<T>(`/api/learning/knowledge/${entryId}`),

  // Experiment Manager & Hypothesis Verification Loop (P2 #10-#14)
  listExperiments: <T = any>(channelId?: string) => {
    const qs = new URLSearchParams();
    if (channelId) qs.set('channel_id', channelId);
    return apiGet<T>(`/api/learning/experiments?${qs.toString()}`);
  },
  validateExperiment: <T = any>(payload: Record<string, any>) =>
    apiPost<T>('/api/learning/experiments/validate', payload),
  createExperiment: <T = any>(payload: Record<string, any>) =>
    apiPost<T>('/api/learning/experiments', payload),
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
    primary_metric?: string;
    target_metric?: string;
    baseline_value?: number | null;
    linked_entry_id?: number;
    knowledge_id?: number;
    experiment_id?: string;
    tested_variable?: string;
    story_type?: string;
    control_value?: string | number;
    treatment_value?: string | number;
    changed_variables?: string[];
    auto_create_experiment?: boolean;
    experiment_status?: string;
    min_sample_per_arm?: number;
    min_wait_hours?: number;
  }) => apiPost<T>('/api/learning/hypotheses', payload),
  linkHypothesisExperiment: <T = any>(hypothesisId: number, experimentId: string) =>
    apiPost<T>(`/api/learning/hypotheses/${hypothesisId}/link-experiment`, {
      experiment_id: experimentId,
    }),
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
    country?: string;
    language?: string;
    topic?: string;
    channel_type?: string;
    priority?: number;
    allowlist?: string[] | string;
    blocklist?: string[] | string;
    list_status?: 'allowed' | 'excluded';
  }) => apiPost<T>('/api/learning/knowledge/sources', payload),
  updateKnowledgeSource: <T = any>(
    sourceId: number,
    payload: {
      label?: string;
      country?: string;
      language?: string;
      topic?: string;
      channel_type?: string;
      priority?: number;
      allowlist?: string[] | string;
      blocklist?: string[] | string;
      list_status?: 'allowed' | 'excluded';
      max_items_per_run?: number;
      enabled?: boolean;
    },
  ) => apiPatch<T>(`/api/learning/knowledge/sources/${sourceId}`, payload),
  checkCompetitorSourceFit: <T = any>(payload: Record<string, any>) =>
    apiPost<T>('/api/learning/knowledge/sources/check-fit', payload),
  checkPrepublishOriginality: <T = any>(payload: Record<string, any>) =>
    apiPost<T>('/api/learning/prepublish/check-originality', payload),
  seedDefaultKnowledgeSources: <T = any>() =>
    apiPost<T>('/api/learning/knowledge/sources/seed-defaults', {}),
  toggleKnowledgeSource: <T = any>(sourceId: number, enabled: boolean) =>
    apiPost<T>(`/api/learning/knowledge/sources/${sourceId}/toggle`, { enabled }),
  deleteKnowledgeSource: <T = any>(sourceId: number) =>
    apiDelete<T>(`/api/learning/knowledge/sources/${sourceId}`),
  runKnowledgeSource: <T = any>(sourceId: number, background = true) =>
    apiPost<T>(`/api/learning/knowledge/sources/${sourceId}/run`, { background }),
  harvestKnowledgeUrl: <T = any>(payload: {
    channel_id: string;
    url: string;
    source_label?: string;
    force?: boolean;
    background?: boolean;
  }) => apiPost<T>('/api/learning/knowledge/harvest-url', { background: true, ...payload }),
  runChannelKnowledgeHarvest: <T = any>(channelId?: string, background = true) =>
    apiPost<T>('/api/learning/knowledge/harvest-run', { channel_id: channelId || '', background }),
  getHarvestJob: <T = any>(jobId: string) =>
    apiGet<T>(`/api/learning/knowledge/harvest-jobs/${encodeURIComponent(jobId)}`),

  // P5 #25: Per-Video Decision Log & Lineage Traceability
  listDecisionLogs: <T = any>(params?: {
    channel_id?: string;
    experiment_id?: string;
    outcome_status?: string;
    q?: string;
    limit?: number;
    auto_sync?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.channel_id) qs.set('channel_id', params.channel_id);
    if (params?.experiment_id) qs.set('experiment_id', params.experiment_id);
    if (params?.outcome_status) qs.set('outcome_status', params.outcome_status);
    if (params?.q) qs.set('q', params.q);
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.auto_sync) qs.set('auto_sync', 'true');
    return apiGet<T>(`/api/learning/decision-logs?${qs.toString()}`);
  },
  getDecisionLogDetail: <T = any>(decisionId: string) =>
    apiGet<T>(`/api/learning/decision-logs/${encodeURIComponent(decisionId)}`),
  syncDecisionLogs: <T = any>(payload?: { channel_id?: string; limit?: number }) =>
    apiPost<T>('/api/learning/decision-logs/sync', payload || {}),
  updateDecisionLogMetrics: <T = any>(decisionId: string, payload: Record<string, any>) =>
    apiPatch<T>(`/api/learning/decision-logs/${encodeURIComponent(decisionId)}/metrics`, payload),
  getSystemReadiness: <T = any>() => apiGet<T>('/api/learning/system-readiness'),

  // Gemini Multi-Key Failover Pool & Hermes Sync
  getGeminiKeys: <T = any>() => apiGet<T>('/api/learning/gemini-keys'),
  updateGeminiKeys: <T = any>(payload: { raw_text?: string; keys?: string[]; mode?: 'append' | 'replace' }) =>
    apiPost<T>('/api/learning/gemini-keys', payload),
  resetGeminiKeys: <T = any>() => apiPost<T>('/api/learning/gemini-keys/reset', {}),
};
