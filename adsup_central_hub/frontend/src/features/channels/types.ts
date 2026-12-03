export type WizardStepId = 'identity' | 'voice_visuals' | 'sources' | 'review';

export interface ChannelIdentityForm {
  channel_id: string;
  email: string;
  machine_id: string;
  video_limit_per_run: number;
  hide_chrome: boolean;
  active: boolean;
}

/** Đúng 14 trường content_profile chuẩn dùng đồng nhất ở TikTok, Facebook và Bài Báo. */
export interface ChannelEditorialForm {
  channel_name: string;
  topic: string;
  audience: string;
  content_promise: string;
  primary_goal: 'retention' | 'view' | 'comment';
  video_length: string;
  tone_style: string;
  format_style: string;
  hook_style: string;
  source_preference: string;
  comment_strategy: string;
  avoid: string;
  winning_examples: string;
  custom_instruction: string;
}

export interface ChannelRoutingForm {
  enabled: boolean;
  label: string;
  categories: string;
  strong_keywords: string;
  medium_keywords: string;
}

export interface ChannelVoiceForm {
  'Tích cực': string;
  'Trung tính': string;
  'Cảnh báo': string;
  'Đồng cảm': string;
}

export interface ChannelVisualForm {
  voice_speed: number;
  text_font: string;
  text_size: number;
  text_color: string;
  text_stroke: number;
  text_stroke_color: string;
  text_align: string;
  text_y1: number;
  text_y2: number;
  text_w: number;
  text_x: number;
  text_y_content: number;
  text_position_mode: string;
  sub_font_size: number;
  sub_color: string;
  sub_highlight_color: string;
  sub_margin_v: number;
  sub_margin_l: number;
  sub_margin_r: number;
  sub_stroke: number;
  sub_stroke_color: string;
  sub_align: string;
  frame_intro_name: string;
  frame_content_name: string;
  frame_content_disabled: boolean;
  logo_name: string;
  logo_disabled: boolean;
}

export interface ChannelUploadsForm {
  frame_intro_base64: string;
  frame_content_base64: string;
  logo_base64: string;
}

/** Chỉ giữ đúng các trường thật đang dùng tại từng bảng nguồn (không thừa / không trùng hide_chrome). */
export interface MultiSourceForm {
  tiktok: {
    enabled: boolean;
    limit_per_channel: number;
    urls: string;
  };
  facebook: {
    enabled: boolean;
    max_video_age_hours: number;
    delogo: string;
    urls: string;
  };
  article: {
    enabled: boolean;
    video_limit: number;
    urls: string;
  };
  vnego: {
    enabled: boolean;
  };
}

export interface ChannelRegisterPayload {
  channel_id: string;
  template_channel: string;
  identity: Omit<ChannelIdentityForm, 'channel_id'>;
  content_profile: ChannelEditorialForm;
  routing: ChannelRoutingForm;
  voice_config: ChannelVoiceForm;
  visual_config: ChannelVisualForm;
  uploads: ChannelUploadsForm;
  sources: MultiSourceForm;
}

export interface ChannelPresetSnapshot {
  channel_id: string;
  label: string;
  content_profile: Record<string, any>;
  voice_config: Record<string, string>;
  visual_config: Record<string, any>;
  routing: {
    enabled: boolean;
    label: string;
    categories: string[];
    strong_keywords: string[];
    medium_keywords: string[];
  };
  has_frame_intro: boolean;
  has_frame_content: boolean;
  has_logo: boolean;
  account_email: string;
}

export interface ChannelOnboardingOptions {
  existing_channels: string[];
  channel_presets: Record<string, ChannelPresetSnapshot>;
  available_frames: string[];
  available_fonts: string[];
  available_logos: string[];
  default_voice_config: ChannelVoiceForm;
  default_visual_config: ChannelVisualForm;
  default_content_profile: Record<string, any>;
}

export interface RegistrationStepResult {
  key: string;
  label: string;
  status: 'ok' | 'skipped' | 'warning' | 'error';
  detail: string;
}

export interface ChannelRegisterResponse {
  status: 'success' | 'partial';
  channel_id: string;
  steps: RegistrationStepResult[];
}

export interface RegisteredChannelSummary {
  channel_id: string;
  label: string;
  has_account: boolean;
  account_active: boolean;
  email: string;
  tiktok_source_count: number;
  fb_page_count: number;
  fb_group_count: number;
  article_source_count: number;
  vnego_enabled: boolean;
  has_config: boolean;
  has_voice: boolean;
  has_frame_intro: boolean;
  has_frame_content: boolean;
  has_editorial: boolean;
  has_routing: boolean;
}

export interface RegisteredChannelsResponse {
  items: RegisteredChannelSummary[];
  total: number;
}
