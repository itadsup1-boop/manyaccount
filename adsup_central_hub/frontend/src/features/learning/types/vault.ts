export type KnowledgeKind =
  | 'hook_pattern'
  | 'editorial_rule'
  | 'domain_knowledge'
  | 'competitor_insight'
  | 'anti_pattern';

export type KnowledgeEntrySource =
  | 'operator_note'
  | 'publisher_article'
  | 'competitor_video'
  | 'trend_signal'
  | 'critic_generated'
  | 'experiment_result';

export const KNOWLEDGE_ENTRY_SOURCE_LABELS: Record<KnowledgeEntrySource, string> = {
  operator_note: 'Người vận hành nhập',
  publisher_article: 'Bài báo (RSS/Web)',
  competitor_video: 'Video đối thủ',
  trend_signal: 'Tín hiệu xu hướng',
  critic_generated: 'Hermes tự đề xuất',
  experiment_result: 'Đã kiểm chứng A/B',
};

export type KnowledgeEntryStatus =
  | 'proposed'
  | 'testing'
  | 'validated'
  | 'approved'
  | 'rejected'
  | 'archived';

export type VerificationStage =
  | 'observation'
  | 'proposed'
  | 'testing'
  | 'verified'
  | 'rejected';

export const VERIFICATION_STAGE_LABELS: Record<VerificationStage, string> = {
  observation: 'Quan sát',
  proposed: 'Đề xuất',
  testing: 'Đang thử nghiệm',
  verified: 'Đã kiểm chứng',
  rejected: 'Bị bác bỏ',
};

export const VERIFICATION_STAGE_STYLES: Record<
  VerificationStage,
  { bg: string; fg: string; border: string }
> = {
  observation: { bg: '#f1f5f9', fg: '#334155', border: '#cbd5e1' },
  proposed: { bg: '#ede9fe', fg: '#5b21b6', border: '#c4b5fd' },
  testing: { bg: '#fef3c7', fg: '#92400e', border: '#fcd34d' },
  verified: { bg: '#dcfce7', fg: '#166534', border: '#86efac' },
  rejected: { bg: '#fee2e2', fg: '#991b1b', border: '#fca5a5' },
};

export const KNOWLEDGE_STATUS_LABELS: Record<KnowledgeEntryStatus, string> = {
  proposed: 'Đề xuất (Chờ duyệt)',
  testing: 'Quan sát / Thử nghiệm',
  validated: 'Đã kiểm chứng A/B',
  approved: 'Đã duyệt dùng thử (Chưa A/B)',
  rejected: 'Bị bác bỏ',
  archived: 'Đã lưu trữ',
};

export const VERIFICATION_METHOD_LABELS: Record<string, string> = {
  ab_hypothesis_test: 'Kiểm chứng A/B (≥30 video/nhánh)',
  ab_hypothesis_testing: 'Đang chạy thử nghiệm A/B',
  ab_hypothesis_rejected: 'Bị bác bỏ qua A/B test',
  operator_review: 'Người vận hành duyệt dùng thử (chưa qua A/B)',
  operator_authored: 'Biên tập viên nhập (chưa qua A/B)',
  operator_rejected: 'Người vận hành bác bỏ',
  curated_editorial_standard: 'Chuẩn biên tập Adsup (chưa qua A/B)',
  multi_channel_corroboration: 'Đối chiếu >=2 kênh',
  multi_video_3x_corroboration: 'Lặp >=3 video độc lập',
  unverified_critic_proposal: 'Đề xuất Hermes (Chưa kiểm chứng)',
  unverified_observation: 'Quan sát (Chưa kiểm chứng)',
  archived_test_fixture: 'Dữ liệu thử nghiệm đã lưu trữ',
};

export interface SelectionExplanation {
  relevance_reason: string;
  matched_topics: Array<{ domain: string; label: string }>;
  matched_keywords: string[];
  evidence_source: {
    publisher_name: string;
    source_type: string;
    source_type_label: string;
    source_url: string;
    published_at: string;
    evidence_excerpt: string;
    related_experiments: string[];
    related_videos: string[];
    verification_method: string;
    verification_method_label: string;
  };
  relevance_score: {
    context_relevance: number;
    semantic_similarity: number;
    lexical_similarity: number;
    domain_bonus: number;
    final_priority: number;
  };
  verification_status: {
    stage: VerificationStage;
    label: string;
    is_experiment_verified: boolean;
    operator_approved: boolean;
    has_ab_evidence: boolean;
    status: string;
    empirical_support: number;
    source_quality: number;
  };
  do_not_apply_when: string[];
}

export interface KnowledgeEntry {
  id: number;
  channel_id: string;
  kind: KnowledgeKind;
  title: string;
  content: string;
  example_text: string;
  tags: string[];
  source: KnowledgeEntrySource | string;
  confidence: number;
  // P1 #9: Decomposed trust & priority scores
  source_quality?: number;
  empirical_support?: number;
  empirical_support_count?: number;
  context_relevance?: number;
  freshness?: number;
  final_priority?: number;
  // P5 #23 & #24: 5-state verification stage + Hermes explanation
  verification_stage?: VerificationStage;
  verification_label?: string;
  is_experiment_verified?: boolean;
  operator_approved?: boolean;
  has_ab_evidence?: boolean;
  topic_domains?: string[];
  matched_topic_labels?: string[];
  matched_keywords?: string[];
  do_not_apply_when?: string[];
  selection_explanation?: SelectionExplanation;
  // P0 #2 counters
  wins_count: number;
  losses_count: number;
  usage_count: number;
  observation_count?: number;
  duplicate_count?: number;
  evidence_keys?: string[];
  evidence_channels?: string[];
  // P1 #8: Full provenance & evidence
  source_url?: string;
  publisher_name?: string;
  published_at?: string;
  evidence_excerpt?: string;
  related_videos?: string[];
  related_experiments?: string[];
  verification_method?: string;
  // P1 #7: Semantic embedding status
  has_embedding?: boolean;
  embedding_model?: string;
  embedding_dim?: number;
  embedding_status?: 'ready' | 'pending' | 'failed' | string;
  embedding_error?: string;
  embedding_retries?: number;
  embedding_updated_at?: string;
  status: KnowledgeEntryStatus;
  created_at: string;
  updated_at: string;
  last_seen_at?: string;
  last_verified_at: string;
  relevance_score?: number;
  final_score?: number;
  matched_domains?: string[];
  scope?: 'channel' | 'global' | 'cross_channel';
}

export interface KnowledgeStats {
  total_active: number;
  total_approved?: number;
  total_validated?: number;
  total_verified?: number;
  total_proposed?: number;
  total_testing?: number;
  total_rejected?: number;
  total_pending?: number;
  total_archived?: number;
  by_verification_stage?: Record<VerificationStage, number>;
  channel_active: number;
  channel_testing?: number;
  global_active: number;
  competitor_staging?: number;
  avg_confidence: number;
  by_kind: Record<string, number>;
  by_source?: Record<string, number>;
  by_status?: Record<string, number>;
  embedding_coverage?: {
    active_total: number;
    active_with_embedding: number;
    active_embedding_pct: number;
    failed_count: number;
    pending_count: number;
    models: Record<string, number>;
  };
  hypotheses: {
    collecting_data?: number;
    active: number;
    validated: number;
    rejected: number;
    archived?: number;
  };
}

export interface KnowledgeRagResult {
  channel_id: string;
  cold_start_transfer: boolean;
  items: KnowledgeEntry[];
  rules_and_knowledge: KnowledgeEntry[];
  winning_patterns: KnowledgeEntry[];
  anti_patterns: KnowledgeEntry[];
}


export const KNOWLEDGE_KIND_LABELS: Record<KnowledgeKind, string> = {
  hook_pattern: 'Mẫu Hook Thắng',
  editorial_rule: 'Quy Tắc Biên Tập',
  domain_knowledge: 'Kiến Thức Chuyên Ngành',
  competitor_insight: 'Chiến Lược Đối Thủ',
  anti_pattern: 'Lỗi Flop Cần Né',
};
