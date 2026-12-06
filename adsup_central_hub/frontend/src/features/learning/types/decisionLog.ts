import type { KnowledgeKind, SelectionExplanation, VerificationStage } from './vault';

export type DecisionOutcomeStatus =
  | 'strong'
  | 'average'
  | 'weak'
  | 'published_tracking'
  | 'pending_publish';

export interface VideoDecisionVisualAsset {
  beat_number: number;
  kind?: string;
  asset_status?: string;
  asset_id?: string | null;
  visual_role?: string;
  local_path?: string;
  asset_url?: string;
  page_url?: string;
  provider?: string;
  source_name?: string;
  rights_status?: string;
  crop_mode?: string;
  camera_motion?: string;
  real_photo_filter_passed?: boolean | null;
}

export interface VideoDecisionLogItem {
  decision_id: string;
  channel_id: string;
  source_type: string;
  content_id: string;
  production_job_id: string;
  article_url: string;
  article_title: string;
  tiktok_video_id: string;
  experiment_id: string;
  experiment_variant: string;
  outcome_status: DecisionOutcomeStatus;
  input_article: {
    url?: string;
    title?: string;
    source_name?: string;
    published_at?: string;
    excerpt?: string;
    content_hash?: string;
    topic_domains?: string[];
  };
  prompt_model: {
    provider?: string;
    model_used?: string;
    prompt_version?: string;
    playbook_version?: number;
    prompt_directive_version?: string;
    editorial_writer_applied?: boolean;
    editorial_model?: string;
  };
  rag_knowledge_used: Array<{
    id?: number;
    channel_id?: string;
    kind?: KnowledgeKind | string;
    title?: string;
    content?: string;
    scope?: string;
    source?: string;
    publisher_name?: string;
    source_url?: string;
    verification_stage?: VerificationStage;
    verification_label?: string;
    is_experiment_verified?: boolean;
    operator_approved?: boolean;
    relevance_score?: number;
    final_priority?: number;
    matched_topic_labels?: string[];
    do_not_apply_when?: string[];
    selection_explanation?: SelectionExplanation | null;
  }>;
  selected_hook_and_script: {
    title_tiktok?: string;
    selected_hook?: string;
    hook_type?: string;
    hook_variants?: Array<{ text: string; hook_type?: string; score?: number }>;
    script_voice?: string;
    story_type?: string;
    tone?: string;
    music_mood?: string;
    beats_count?: number;
    editorial_score?: number | null;
    originality_passed?: boolean;
  };
  visual_assets_used: {
    production_job_id?: string;
    media_plan_status?: string;
    job_media_status?: string;
    output_video_path?: string;
    drive_link?: string;
    sheet_row?: number | null;
    qa_passed?: boolean;
    duration_sec?: number;
    assets_count?: number;
    assets?: VideoDecisionVisualAsset[];
  };
  experiment_applied: {
    experiment_id?: string;
    experiment_variant?: string;
    tested_variable?: string;
    experiment_value?: string | number;
    hypothesis_id?: number;
    knowledge_id?: number;
  };
  post_publish_results: {
    video_id?: string;
    posted_at?: string;
    views?: number;
    likes?: number;
    comments?: number;
    shares?: number;
    saves?: number | null;
    follows?: number | null;
    watch_percentage?: number | null;
    watched_full_rate?: number | null;
    retention_2s?: number | null;
    retention_6s?: number | null;
    performance_score?: number | null;
    outcome_status?: DecisionOutcomeStatus;
    analytics_match_score?: number | null;
    synced_at?: string;
  };
  timeline: Array<{
    stage: string;
    status: string;
    timestamp: string;
    summary: string;
  }>;
  trace_completeness?: Record<string, boolean>;
  created_at: string;
  updated_at: string;
}

export interface VideoDecisionLogListResponse {
  items: VideoDecisionLogItem[];
  summary: {
    total: number;
    filtered_count: number;
    by_outcome: Record<string, number>;
  };
}

