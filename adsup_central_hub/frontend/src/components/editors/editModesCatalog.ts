/** Single source of truth describing every FFmpeg video edit mode in Adsup Central Hub. */

export type BuiltinEditModeId =
  | 'full_ai_voiceover'
  | 'hook_then_original'
  | 'intro_frame_body_clean_ai_voice'
  | 'article_news'
  | 'edit_title_script'
  | 'edit_title_only'
  | 'keep_all';

/** Built-in mode ID or user-created custom preset ID (`custom_*`). */
export type EditModeId = BuiltinEditModeId | (string & {});

export type EditModeCategory = 'all' | 'facebook' | 'article' | 'tiktok' | 'vnego' | 'telegram';

export interface EditModeOverrides {
  intro_frame_enabled?: boolean;
  intro_title_enabled?: boolean;
  intro_audio?: 'voice_ai' | 'original';
  body_frame_enabled?: boolean;
  body_title_enabled?: boolean;
  body_subtitle_enabled?: boolean;
  body_logo_enabled?: boolean;
  body_audio?: 'voice_ai' | 'original';
  bgm_enabled?: boolean;
  delogo_enabled?: boolean;
  voice_speed?: number;
  // Independent per-mode typography & coordinates
  text_y1?: number;
  text_y2?: number;
  text_y_content?: number;
  text_w?: number;
  text_x?: number;
  text_size?: number;
  text_color?: string;
  text_stroke?: number;
  text_stroke_color?: string;
  text_align?: 'left' | 'center' | 'right';
  text_font?: string;
  text_position_mode?: string;
  sub_margin_v?: number;
  sub_margin_l?: number;
  sub_margin_r?: number;
  sub_font_size?: number;
  sub_color?: string;
  sub_highlight_color?: string;
  sub_stroke?: number;
  sub_stroke_color?: string;
  sub_align?: 'left' | 'center' | 'right';
}

export interface CustomEditModeRecord {
  id: string;
  name: string;
  base_mode: BuiltinEditModeId;
  summary?: string;
  accent_color?: string;
  overrides?: EditModeOverrides;
}

export interface EditModeSpec {
  id: EditModeId;
  name: string;
  shortName: string;
  code: string;
  accentColor: string;
  badgeText: string;
  summary: string;
  usedIn: string[];
  categories: EditModeCategory[];
  /** Optional mapping to TikTok Matrix `render_settings.edit_mode` label */
  tiktokEditModeValue?: 'Có Frame Full (Tiktok)' | 'Frame Intro + Gốc (Giống FB)';
  intro: {
    hasFrame: boolean;
    hasTitle: boolean;
    audio: 'voice_ai' | 'original';
    durationLabel: string;
    description: string;
  };
  body: {
    hasFrame: boolean;
    visualType: 'video_in_frame' | 'clean_video' | 'broll_beats';
    hasTitle: boolean;
    hasSubtitle: boolean;
    hasLogo: boolean;
    audio: 'voice_ai' | 'original';
    hasBgm: boolean;
    delogo: boolean;
    description: string;
  };
  editableLayers: {
    introTitle: boolean;
    bodyTitle: boolean;
    bodySubtitle: boolean;
  };
  tags: Array<{ label: string; active: boolean }>;
  defaultVoiceSpeed?: number;
}

export interface ResolvedEditModeSpec extends EditModeSpec {
  baseModeId: BuiltinEditModeId;
  isCustom: boolean;
  isCustomized: boolean;
  effectiveVoiceSpeed: number;
  resolvedOverrides: Required<
    Pick<
      EditModeOverrides,
      | 'intro_frame_enabled'
      | 'intro_title_enabled'
      | 'intro_audio'
      | 'body_frame_enabled'
      | 'body_title_enabled'
      | 'body_subtitle_enabled'
      | 'body_logo_enabled'
      | 'body_audio'
      | 'bgm_enabled'
      | 'delogo_enabled'
      | 'voice_speed'
    >
  >;
}

export const TEXT_AND_SUB_OVERRIDE_KEYS: Array<keyof EditModeOverrides> = [
  'text_y1',
  'text_y2',
  'text_y_content',
  'text_w',
  'text_x',
  'text_size',
  'text_color',
  'text_stroke',
  'text_stroke_color',
  'text_align',
  'text_font',
  'text_position_mode',
  'sub_margin_v',
  'sub_margin_l',
  'sub_margin_r',
  'sub_font_size',
  'sub_color',
  'sub_highlight_color',
  'sub_stroke',
  'sub_stroke_color',
  'sub_align',
];

export const EDIT_MODES_CATALOG: EditModeSpec[] = [
  {
    id: 'full_ai_voiceover',
    name: 'Full AI + Có Frame (Intro & Content)',
    shortName: 'Full AI + Frame',
    code: 'full_ai_voiceover',
    accentColor: '#2563eb',
    badgeText: 'Mặc định FB Page & TikTok',
    summary:
      'AI viết lại toàn bộ Hook & Kịch bản đọc bằng Voice AI. Phủ Frame Intro mở đầu, chuyển sang Frame Content ở thân video kèm tiêu đề cố định và nhạc nền.',
    usedIn: ['Facebook Page', 'TikTok Matrix', 'Video Nhà Báo', 'Telegram Bot (#2)'],
    categories: ['all', 'facebook', 'tiktok', 'vnego', 'telegram'],
    tiktokEditModeValue: 'Có Frame Full (Tiktok)',
    defaultVoiceSpeed: 1.03,
    intro: {
      hasFrame: true,
      hasTitle: true,
      audio: 'voice_ai',
      durationLabel: '0s – 4s',
      description: 'Frame Intro kênh + Tiêu đề lớn + Voice Hook AI',
    },
    body: {
      hasFrame: true,
      visualType: 'video_in_frame',
      hasTitle: true,
      hasSubtitle: false,
      hasLogo: true,
      audio: 'voice_ai',
      hasBgm: true,
      delogo: true,
      description: 'Frame Content + Video trong khung + Tiêu đề thân + Voice Script AI + BGM',
    },
    editableLayers: {
      introTitle: true,
      bodyTitle: true,
      bodySubtitle: false,
    },
    tags: [
      { label: 'Frame Intro', active: true },
      { label: 'Frame Content', active: true },
      { label: 'Voice AI Full', active: true },
      { label: 'Nhạc nền BGM', active: true },
      { label: 'Xóa logo nguồn', active: true },
    ],
  },
  {
    id: 'hook_then_original',
    name: 'Đọc Hook + Giữ Tiếng Gốc',
    shortName: 'Hook + Tiếng gốc',
    code: 'hook_then_original',
    accentColor: '#059669',
    badgeText: 'Mặc định FB Group & YouTube',
    summary:
      'Chỉ dựng 3–4 giây Intro có Frame & đọc câu Hook bằng Voice AI để giữ chân người xem, phần thân giữ nguyên 100% video sạch và âm thanh gốc (xóa logo nguồn).',
    usedIn: ['Facebook Group', 'YouTube Shorts', 'TikTok Matrix', 'Video Nhà Báo'],
    categories: ['all', 'facebook', 'tiktok', 'vnego'],
    tiktokEditModeValue: 'Frame Intro + Gốc (Giống FB)',
    defaultVoiceSpeed: 1.03,
    intro: {
      hasFrame: true,
      hasTitle: true,
      audio: 'voice_ai',
      durationLabel: '0s – 4s',
      description: 'Frame Intro kênh + Tiêu đề Hook + Voice Hook AI',
    },
    body: {
      hasFrame: false,
      visualType: 'clean_video',
      hasTitle: false,
      hasSubtitle: false,
      hasLogo: false,
      audio: 'original',
      hasBgm: false,
      delogo: true,
      description: 'Video gốc toàn màn hình (không phủ frame) + Giữ nguyên âm thanh gốc 100%',
    },
    editableLayers: {
      introTitle: true,
      bodyTitle: false,
      bodySubtitle: false,
    },
    tags: [
      { label: 'Frame Intro', active: true },
      { label: 'Frame Content', active: false },
      { label: 'Voice Hook AI', active: true },
      { label: 'Âm thanh gốc', active: true },
      { label: 'Xóa logo nguồn', active: true },
    ],
  },
  {
    id: 'intro_frame_body_clean_ai_voice',
    name: 'Intro Có Frame + Thân Sạch Voice AI',
    shortName: 'Intro Frame + Thân sạch AI',
    code: 'intro_frame_body_clean_ai_voice',
    accentColor: '#dc2626',
    badgeText: 'Mặc định Video Nhà Báo',
    summary:
      'Mở đầu dùng Frame Intro + Tiêu đề nổi bật; vào thân video tháo hoàn toàn khung để hiển thị video gốc full màn hình sắc nét nhưng thay bằng Voice Script AI + BGM.',
    usedIn: ['Video Nhà Báo (VNE-GO / DT360 / Tuổi Trẻ)', 'Facebook'],
    categories: ['all', 'vnego', 'facebook'],
    defaultVoiceSpeed: 1.03,
    intro: {
      hasFrame: true,
      hasTitle: true,
      audio: 'voice_ai',
      durationLabel: '0s – 4s',
      description: 'Frame Intro kênh + Tiêu đề lớn + Voice Hook AI',
    },
    body: {
      hasFrame: false,
      visualType: 'clean_video',
      hasTitle: false,
      hasSubtitle: false,
      hasLogo: true,
      audio: 'voice_ai',
      hasBgm: true,
      delogo: true,
      description: 'Video gốc sạch không phủ khung + Voice Script AI đọc toàn bài + BGM tự giảm âm',
    },
    editableLayers: {
      introTitle: true,
      bodyTitle: false,
      bodySubtitle: false,
    },
    tags: [
      { label: 'Frame Intro', active: true },
      { label: 'Thân sạch Full HD', active: true },
      { label: 'Voice AI Full', active: true },
      { label: 'Nhạc nền BGM', active: true },
      { label: 'Xóa logo nguồn', active: true },
    ],
  },
  {
    id: 'article_news',
    name: 'Bản Tin Bài Báo AI (Beat B-Roll + Karaoke)',
    shortName: 'Bài Báo AI',
    code: 'article_news',
    accentColor: '#4f46e5',
    badgeText: 'Mặc định Tool Bài Báo',
    summary:
      'Dựng mới hoàn toàn từ bài báo thành chuỗi phân cảnh (beats): Frame Intro mở đầu, tiếp nối ảnh/B-roll thật có hiệu ứng chuyển động Ken Burns, Frame Content, phụ đề highlight karaoke, Voice AI & SFX.',
    usedIn: ['Tool Bài Báo AI'],
    categories: ['all', 'article'],
    defaultVoiceSpeed: 1.03,
    intro: {
      hasFrame: true,
      hasTitle: true,
      audio: 'voice_ai',
      durationLabel: '0s – 4s',
      description: 'Frame Intro + Ảnh báo/B-roll đầu + Tiêu đề lớn + Voice Hook AI',
    },
    body: {
      hasFrame: true,
      visualType: 'broll_beats',
      hasTitle: false,
      hasSubtitle: true,
      hasLogo: true,
      audio: 'voice_ai',
      hasBgm: true,
      delogo: false,
      description: 'Chuỗi ảnh/B-roll theo beat + Frame Content + Logo + Phụ đề Highlight Karaoke + Voice AI + BGM/SFX',
    },
    editableLayers: {
      introTitle: true,
      bodyTitle: false,
      bodySubtitle: true,
    },
    tags: [
      { label: 'Frame Intro', active: true },
      { label: 'Frame Content', active: true },
      { label: 'Ảnh/B-Roll Beats', active: true },
      { label: 'Phụ đề Karaoke', active: true },
      { label: 'Voice AI + SFX', active: true },
    ],
  },
  {
    id: 'edit_title_script',
    name: 'Sửa Tiêu Đề + Kịch Bản (Có Phụ Đề ASS)',
    shortName: 'Tiêu đề + Kịch bản',
    code: 'edit_title_script',
    accentColor: '#7c3aed',
    badgeText: 'Telegram Bot (#4)',
    summary:
      'Phủ Frame Intro + Tiêu đề mở đầu + Voice Hook; phần thân giữ khung kênh, lồng Voice Script AI mới và đốt phụ đề ASS chạy theo lời đọc.',
    usedIn: ['Telegram Bot (#4)', 'Facebook Remix'],
    categories: ['all', 'telegram', 'facebook'],
    defaultVoiceSpeed: 1.03,
    intro: {
      hasFrame: true,
      hasTitle: true,
      audio: 'voice_ai',
      durationLabel: '0s – 4s',
      description: 'Frame Intro + Tiêu đề mới + Voice Hook AI',
    },
    body: {
      hasFrame: true,
      visualType: 'video_in_frame',
      hasTitle: false,
      hasSubtitle: true,
      hasLogo: false,
      audio: 'voice_ai',
      hasBgm: true,
      delogo: true,
      description: 'Khung kênh + Video gốc + Voice Script AI + Phụ đề ASS chạy theo lời đọc',
    },
    editableLayers: {
      introTitle: true,
      bodyTitle: false,
      bodySubtitle: true,
    },
    tags: [
      { label: 'Frame Intro', active: true },
      { label: 'Frame Thân', active: true },
      { label: 'Voice AI Full', active: true },
      { label: 'Phụ đề ASS', active: true },
      { label: 'Nhạc nền BGM', active: true },
    ],
  },
  {
    id: 'edit_title_only',
    name: 'Chỉ Sửa Tiêu Đề (Giữ Nguyên Thân Gốc)',
    shortName: 'Chỉ sửa Tiêu đề',
    code: 'edit_title_only',
    accentColor: '#0891b2',
    badgeText: 'Telegram Bot (#3)',
    summary:
      'AI chỉ viết lại tiêu đề/hook thu hút và đọc Voice Hook phần Intro; toàn bộ phần nội dung và âm thanh phía sau giữ nguyên bản gốc.',
    usedIn: ['Telegram Bot (#3)', 'Facebook Remix'],
    categories: ['all', 'telegram', 'facebook'],
    defaultVoiceSpeed: 1.03,
    intro: {
      hasFrame: true,
      hasTitle: true,
      audio: 'voice_ai',
      durationLabel: '0s – 4s',
      description: 'Frame Intro + Tiêu đề biên tập mới + Voice Hook AI',
    },
    body: {
      hasFrame: false,
      visualType: 'clean_video',
      hasTitle: false,
      hasSubtitle: false,
      hasLogo: false,
      audio: 'original',
      hasBgm: false,
      delogo: false,
      description: 'Giữ nguyên video & âm thanh gốc từ giây thứ 4 đến hết',
    },
    editableLayers: {
      introTitle: true,
      bodyTitle: false,
      bodySubtitle: false,
    },
    tags: [
      { label: 'Frame Intro', active: true },
      { label: 'Frame Content', active: false },
      { label: 'Voice Hook AI', active: true },
      { label: 'Âm thanh gốc', active: true },
      { label: 'Phụ đề', active: false },
    ],
  },
  {
    id: 'keep_all',
    name: 'Giữ Nguyên Toàn Bộ (Passthrough)',
    shortName: 'Giữ nguyên gốc',
    code: 'keep_all',
    accentColor: '#475569',
    badgeText: 'Telegram Bot (#1)',
    summary:
      'Bỏ qua bước AI phân tích, không gắn frame, không chèn chữ, không đổi giọng đọc — chỉ chuẩn hóa định dạng 1080×1920 H.264/AAC sẵn sàng đăng TikTok.',
    usedIn: ['Telegram Bot (#1)'],
    categories: ['all', 'telegram'],
    defaultVoiceSpeed: 1.0,
    intro: {
      hasFrame: false,
      hasTitle: false,
      audio: 'original',
      durationLabel: '0s – 4s',
      description: 'Video gốc nguyên bản (chuẩn hóa độ phân giải & âm lượng)',
    },
    body: {
      hasFrame: false,
      visualType: 'clean_video',
      hasTitle: false,
      hasSubtitle: false,
      hasLogo: false,
      audio: 'original',
      hasBgm: false,
      delogo: false,
      description: 'Giữ nguyên 100% hình ảnh và âm thanh gốc',
    },
    editableLayers: {
      introTitle: false,
      bodyTitle: false,
      bodySubtitle: false,
    },
    tags: [
      { label: 'Không gắn Frame', active: true },
      { label: 'Không chèn chữ', active: true },
      { label: 'Âm thanh gốc 100%', active: true },
      { label: 'Chuẩn hóa 1080×1920', active: true },
    ],
  },
];

export function getEditModeSpec(id?: string): EditModeSpec {
  const found = EDIT_MODES_CATALOG.find((m) => m.id === id);
  return found || EDIT_MODES_CATALOG[0];
}

export function getDefaultLayerOverrides(spec: EditModeSpec) {
  return {
    intro_frame_enabled: spec.intro.hasFrame,
    intro_title_enabled: spec.intro.hasTitle,
    intro_audio: spec.intro.audio,
    body_frame_enabled: spec.body.hasFrame,
    body_title_enabled: spec.body.hasTitle,
    body_subtitle_enabled: spec.body.hasSubtitle,
    body_logo_enabled: spec.body.hasLogo,
    body_audio: spec.body.audio,
    bgm_enabled: spec.body.hasBgm,
    delogo_enabled: spec.body.delogo,
    voice_speed: spec.defaultVoiceSpeed ?? 1.03,
  };
}

export function buildResolvedModeSpec(
  modeId: string,
  modeOverridesMap?: Record<string, EditModeOverrides>,
  customModes?: CustomEditModeRecord[],
): ResolvedEditModeSpec {
  const customRecord = (customModes || []).find((m) => m.id === modeId);
  const baseSpec = customRecord
    ? getEditModeSpec(customRecord.base_mode)
    : getEditModeSpec(modeId);
  const baseModeId = baseSpec.id as BuiltinEditModeId;
  const defaults = getDefaultLayerOverrides(baseSpec);

  const mergedRawOverrides: EditModeOverrides = {
    ...(customRecord?.overrides || {}),
    ...(modeOverridesMap?.[modeId] || {}),
  };
  const hasAnyOverride = Object.keys(mergedRawOverrides).length > 0;

  const resolvedOverrides = {
    intro_frame_enabled:
      mergedRawOverrides.intro_frame_enabled ?? defaults.intro_frame_enabled,
    intro_title_enabled:
      mergedRawOverrides.intro_title_enabled ?? defaults.intro_title_enabled,
    intro_audio: mergedRawOverrides.intro_audio ?? defaults.intro_audio,
    body_frame_enabled:
      mergedRawOverrides.body_frame_enabled ?? defaults.body_frame_enabled,
    body_title_enabled:
      mergedRawOverrides.body_title_enabled ?? defaults.body_title_enabled,
    body_subtitle_enabled:
      mergedRawOverrides.body_subtitle_enabled ?? defaults.body_subtitle_enabled,
    body_logo_enabled:
      mergedRawOverrides.body_logo_enabled ?? defaults.body_logo_enabled,
    body_audio: mergedRawOverrides.body_audio ?? defaults.body_audio,
    bgm_enabled: mergedRawOverrides.bgm_enabled ?? defaults.bgm_enabled,
    delogo_enabled: mergedRawOverrides.delogo_enabled ?? defaults.delogo_enabled,
    voice_speed:
      typeof mergedRawOverrides.voice_speed === 'number' &&
      Number.isFinite(mergedRawOverrides.voice_speed)
        ? Math.max(0.8, Math.min(1.35, Number(mergedRawOverrides.voice_speed.toFixed(2))))
        : defaults.voice_speed,
  };

  const introDescParts = [
    resolvedOverrides.intro_frame_enabled ? 'Frame Intro kênh' : 'Video gốc mở đầu',
    resolvedOverrides.intro_title_enabled ? 'Tiêu đề Intro' : null,
    resolvedOverrides.intro_audio === 'voice_ai'
      ? `Voice Hook AI (${resolvedOverrides.voice_speed.toFixed(2)}x)`
      : 'Âm thanh gốc',
  ].filter(Boolean);

  const bodyVisualType =
    baseSpec.body.visualType === 'broll_beats'
      ? 'broll_beats'
      : resolvedOverrides.body_frame_enabled
        ? 'video_in_frame'
        : 'clean_video';

  const bodyDescParts = [
    bodyVisualType === 'broll_beats'
      ? resolvedOverrides.body_frame_enabled
        ? 'Chuỗi ảnh/B-Roll + Frame Content'
        : 'Chuỗi ảnh/B-Roll sạch (không frame)'
      : resolvedOverrides.body_frame_enabled
        ? 'Frame Content + Video trong khung'
        : 'Video gốc sạch Full màn hình',
    resolvedOverrides.body_title_enabled ? 'Tiêu đề thân' : null,
    resolvedOverrides.body_subtitle_enabled ? 'Phụ đề Karaoke/ASS' : null,
    resolvedOverrides.body_logo_enabled ? 'Logo kênh' : null,
    resolvedOverrides.body_audio === 'voice_ai'
      ? `Voice Script AI (${resolvedOverrides.voice_speed.toFixed(2)}x)`
      : 'Giữ nguyên tiếng gốc 100%',
    resolvedOverrides.bgm_enabled ? 'BGM' : null,
  ].filter(Boolean);

  const tags: Array<{ label: string; active: boolean }> = [
    { label: 'Frame Intro', active: resolvedOverrides.intro_frame_enabled },
    { label: 'Frame Content', active: resolvedOverrides.body_frame_enabled },
    {
      label:
        resolvedOverrides.body_audio === 'voice_ai'
          ? 'Voice AI'
          : 'Âm thanh gốc',
      active: true,
    },
    { label: 'Phụ đề ASS', active: resolvedOverrides.body_subtitle_enabled },
    { label: 'Nhạc nền BGM', active: resolvedOverrides.bgm_enabled },
    { label: 'Xóa logo nguồn', active: resolvedOverrides.delogo_enabled },
  ];

  return {
    ...baseSpec,
    id: customRecord ? customRecord.id : baseSpec.id,
    name: customRecord ? customRecord.name : baseSpec.name,
    shortName: customRecord ? customRecord.name : baseSpec.shortName,
    code: customRecord ? customRecord.id : baseSpec.code,
    accentColor: customRecord?.accent_color || baseSpec.accentColor,
    badgeText: customRecord ? `Tùy biến từ ${baseSpec.shortName}` : baseSpec.badgeText,
    summary:
      (customRecord?.summary && customRecord.summary.trim()) ||
      (customRecord
        ? `Dạng dựng tùy biến nhân bản từ "${baseSpec.shortName}". ${introDescParts.join(' + ')} → ${bodyDescParts.join(' + ')}.`
        : baseSpec.summary),
    usedIn: customRecord
      ? Array.from(new Set([...baseSpec.usedIn, 'Preset Tùy Biến']))
      : baseSpec.usedIn,
    intro: {
      ...baseSpec.intro,
      hasFrame: resolvedOverrides.intro_frame_enabled,
      hasTitle: resolvedOverrides.intro_title_enabled,
      audio: resolvedOverrides.intro_audio,
      description: hasAnyOverride ? introDescParts.join(' + ') : baseSpec.intro.description,
    },
    body: {
      ...baseSpec.body,
      hasFrame: resolvedOverrides.body_frame_enabled,
      visualType: bodyVisualType,
      hasTitle: resolvedOverrides.body_title_enabled,
      hasSubtitle: resolvedOverrides.body_subtitle_enabled,
      hasLogo: resolvedOverrides.body_logo_enabled,
      audio: resolvedOverrides.body_audio,
      hasBgm: resolvedOverrides.bgm_enabled,
      delogo: resolvedOverrides.delogo_enabled,
      description: hasAnyOverride ? bodyDescParts.join(' + ') : baseSpec.body.description,
    },
    editableLayers: {
      introTitle: resolvedOverrides.intro_title_enabled,
      bodyTitle: resolvedOverrides.body_title_enabled,
      bodySubtitle: resolvedOverrides.body_subtitle_enabled,
    },
    tags: hasAnyOverride || customRecord ? tags : baseSpec.tags,
    baseModeId,
    isCustom: Boolean(customRecord),
    isCustomized: !customRecord && hasAnyOverride,
    effectiveVoiceSpeed: resolvedOverrides.voice_speed,
    resolvedOverrides,
  };
}

export function getAllAvailableModeSpecs(
  modeOverridesMap?: Record<string, EditModeOverrides>,
  customModes?: CustomEditModeRecord[],
): ResolvedEditModeSpec[] {
  const builtins = EDIT_MODES_CATALOG.map((m) =>
    buildResolvedModeSpec(m.id, modeOverridesMap, customModes),
  );
  const customs = (customModes || []).map((c) =>
    buildResolvedModeSpec(c.id, modeOverridesMap, customModes),
  );
  return [...builtins, ...customs];
}

export function createCustomModeId(name: string, existingIds: string[]): string {
  const normalized = name
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[đĐ]/g, 'd')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '');
  const base = `custom_${(normalized || 'preset').slice(0, 36)}`;
  const existing = new Set(existingIds);
  let candidate = base;
  let n = 2;
  while (existing.has(candidate)) {
    candidate = `${base}_${n}`;
    n += 1;
  }
  return candidate;
}

export function mapTikTokEditModeToCatalogId(tiktokMode?: string): BuiltinEditModeId {
  return tiktokMode === 'Frame Intro + Gốc (Giống FB)'
    ? 'hook_then_original'
    : 'full_ai_voiceover';
}
