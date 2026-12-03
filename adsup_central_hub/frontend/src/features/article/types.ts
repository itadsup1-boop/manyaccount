export type ArticleTabId =
  | 'pipeline'
  | 'import'
  | 'chrome'
  | 'history'
  | 'visual'
  | 'profile'
  | 'assets'
  | 'prompt';

export interface ArticleLibrary {
  frames: string[];
  logos: string[];
}

export const DEFAULT_CONTENT_PROFILE: Record<string, string> = {
  channel_name: '',
  topic: '',
  audience: '',
  content_promise: '',
  primary_goal: 'view',
  tone_style: '',
  video_length: '30-45s',
  format_style: '',
  hook_style: '',
  source_preference: '',
  comment_strategy: '',
  avoid: '',
  winning_examples: '',
  custom_instruction: '',
};

export function normalizeContentProfile(profile?: Record<string, string>): Record<string, string> {
  return { ...DEFAULT_CONTENT_PROFILE, ...(profile || {}) };
}

export interface ArticleConfig {
  text_y1: number;
  text_y2: number;
  text_w: number;
  text_x: number;
  text_size: number;
  text_color: string;
  text_stroke: number;
  text_stroke_color?: string;
  text_align?: 'left' | 'center' | 'right';
  text_font: string;
  sub_margin_v?: number;
  sub_margin_l?: number;
  sub_margin_r?: number;
  sub_font_size?: number;
  sub_color?: string;
  sub_highlight_color?: string;
  sub_stroke?: number;
  sub_stroke_color?: string;
  sub_align?: 'left' | 'center' | 'right';
  has_frame_intro: boolean;
  has_frame_content: boolean;
  has_logo: boolean;
  frame_intro_name: string;
  frame_content_name: string;
  logo_name: string;
  content_profile: Record<string, string>;
  [key: string]: any;
}

export const DEFAULT_ARTICLE_CONFIG: ArticleConfig = {
  text_y1: 0.73,
  text_y2: 0.83,
  text_w: 0.65,
  text_x: 0,
  text_size: 45,
  text_color: '#ffffff',
  text_stroke: 0,
  text_font: 'RobotoCondensed-Bold.ttf',
  sub_margin_v: 150,
  sub_font_size: 70,
  sub_color: '#00ffff',
  has_frame_intro: false,
  has_frame_content: false,
  has_logo: false,
  frame_intro_name: 'Chưa có',
  frame_content_name: 'Chưa có',
  logo_name: 'Chưa có',
  content_profile: DEFAULT_CONTENT_PROFILE,
};
