import { useCallback, useEffect, useMemo, useState } from 'react';
import { channelsApi } from '../../api';
import { useAuth } from '../../context/AuthContext';
import type {
  ChannelEditorialForm,
  ChannelIdentityForm,
  ChannelOnboardingOptions,
  ChannelRegisterResponse,
  ChannelRoutingForm,
  ChannelUploadsForm,
  ChannelVisualForm,
  ChannelVoiceForm,
  MultiSourceForm,
  RegisteredChannelSummary,
  WizardStepId,
} from './types';

const INITIAL_IDENTITY: ChannelIdentityForm = {
  channel_id: '',
  email: '',
  machine_id: '1',
  video_limit_per_run: 3,
  hide_chrome: false,
  active: true,
};

const INITIAL_EDITORIAL: ChannelEditorialForm = {
  channel_name: '',
  topic: '',
  audience: '',
  content_promise: '',
  primary_goal: 'retention',
  video_length: '50-55 giây',
  tone_style: 'Gọn, thẳng vào sự kiện, đáng tin, không giật gân.',
  format_style: 'Mở bằng sự kiện/tác động, nêu bối cảnh gọn, 2-3 dữ kiện chính, chốt dư âm.',
  hook_style: '10-16 từ nêu trực diện nhân vật/sự việc và tác động, không mở bằng lời chào.',
  source_preference: 'Ưu tiên nguồn có dữ kiện rõ, hình ảnh thật và tác động cụ thể.',
  comment_strategy: 'Chốt bằng 1 câu hỏi cụ thể gắn trực tiếp với tình huống trong tin.',
  avoid: 'Không bịa số liệu, không suy đoán vô căn cứ, không dùng từ viết tắt.',
  winning_examples: '',
  custom_instruction: '',
};

const INITIAL_ROUTING: ChannelRoutingForm = {
  enabled: true,
  label: '',
  categories: '',
  strong_keywords: '',
  medium_keywords: '',
};

const INITIAL_VOICE: ChannelVoiceForm = {
  'Tích cực': '',
  'Trung tính': '',
  'Cảnh báo': '',
  'Đồng cảm': '',
};

const INITIAL_VISUAL: ChannelVisualForm = {
  voice_speed: 1.03,
  text_font: 'RobotoCondensed-Bold.ttf',
  text_size: 56,
  text_color: '#ffffff',
  text_stroke: 0,
  text_stroke_color: '#000000',
  text_align: 'center',
  text_y1: 0.70,
  text_y2: 0.82,
  text_w: 0.72,
  text_x: 0,
  text_y_content: 0.82,
  text_position_mode: 'manual',
  sub_font_size: 60,
  sub_color: '#FFFFFF',
  sub_highlight_color: '#ffd54a',
  sub_margin_v: 150,
  sub_margin_l: 120,
  sub_margin_r: 120,
  sub_stroke: 2,
  sub_stroke_color: '#000000',
  sub_align: 'center',
  frame_intro_name: '',
  frame_content_name: '',
  frame_content_disabled: false,
  logo_name: '',
  logo_disabled: true,
};

const INITIAL_UPLOADS: ChannelUploadsForm = {
  frame_intro_base64: '',
  frame_content_base64: '',
  logo_base64: '',
};

const INITIAL_SOURCES: MultiSourceForm = {
  tiktok: {
    enabled: true,
    limit_per_channel: 3,
    urls: '',
  },
  facebook: {
    enabled: true,
    max_video_age_hours: 24,
    delogo: '',
    urls: '',
  },
  article: {
    enabled: true,
    video_limit: 3,
    urls: '',
  },
  vnego: {
    enabled: true,
  },
};

export function splitUrlLines(raw: string): string[] {
  return Array.from(
    new Set(
      raw
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean),
    ),
  );
}

export function classifyFacebookUrls(raw: string): { pages: string[]; groups: string[] } {
  const urls = splitUrlLines(raw);
  const pages: string[] = [];
  const groups: string[] = [];
  for (const url of urls) {
    if (/(?:facebook\.com|fb\.com)\/groups\//i.test(url)) {
      groups.push(url);
    } else {
      pages.push(url);
    }
  }
  return { pages, groups };
}

function listToText(value: unknown): string {
  if (Array.isArray(value)) {
    return value.map((item) => String(item || '').trim()).filter(Boolean).join('; ');
  }
  return String(value || '').trim();
}

function normalizePrimaryGoal(value: unknown): 'retention' | 'view' | 'comment' {
  const v = String(value || '').trim().toLowerCase();
  if (v === 'view' || v === 'comment' || v === 'retention') return v;
  return 'retention';
}

export function useChannelRegisterController() {
  const { refreshUser, isAdmin } = useAuth();
  const [step, setStep] = useState<WizardStepId>('identity');
  const [options, setOptions] = useState<ChannelOnboardingOptions | null>(null);
  const [registered, setRegistered] = useState<RegisteredChannelSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [result, setResult] = useState<ChannelRegisterResponse | null>(null);
  const [templateChannel, setTemplateChannel] = useState('');

  const [identity, setIdentity] = useState<ChannelIdentityForm>(INITIAL_IDENTITY);
  const [editorial, setEditorial] = useState<ChannelEditorialForm>(INITIAL_EDITORIAL);
  const [routing, setRouting] = useState<ChannelRoutingForm>(INITIAL_ROUTING);
  const [voice, setVoice] = useState<ChannelVoiceForm>(INITIAL_VOICE);
  const [visual, setVisual] = useState<ChannelVisualForm>(INITIAL_VISUAL);
  const [uploads, setUploads] = useState<ChannelUploadsForm>(INITIAL_UPLOADS);
  const [sources, setSources] = useState<MultiSourceForm>({
    ...INITIAL_SOURCES,
    vnego: { enabled: isAdmin },
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [optData, regData] = await Promise.all([
        channelsApi.getOptions(),
        channelsApi.getRegistered(),
      ]);
      setOptions(optData);
      setRegistered(regData.items || []);
      if (optData?.default_voice_config) {
        setVoice((prev) => ({
          'Tích cực': prev['Tích cực'] || optData.default_voice_config?.['Tích cực'] || '',
          'Trung tính': prev['Trung tính'] || optData.default_voice_config?.['Trung tính'] || '',
          'Cảnh báo': prev['Cảnh báo'] || optData.default_voice_config?.['Cảnh báo'] || '',
          'Đồng cảm': prev['Đồng cảm'] || optData.default_voice_config?.['Đồng cảm'] || '',
        }));
      }
    } catch (err: any) {
      setErrorMessage(err?.message || 'Không tải được dữ liệu cấu hình kênh.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const applyTemplateChannel = (sourceChannelId: string) => {
    setTemplateChannel(sourceChannelId);
    if (!sourceChannelId || !options?.channel_presets?.[sourceChannelId]) return;
    const preset = options.channel_presets[sourceChannelId];
    const cp = preset.content_profile || {};
    setEditorial((prev) => ({
      ...prev,
      channel_name: prev.channel_name || `${identity.channel_id || 'kenh_moi'} - ${cp.channel_name || sourceChannelId}`,
      topic: String(cp.topic || prev.topic),
      audience: String(cp.audience || prev.audience),
      content_promise: String(cp.content_promise || prev.content_promise),
      primary_goal: normalizePrimaryGoal(cp.primary_goal || prev.primary_goal),
      video_length: String(cp.video_length || prev.video_length),
      tone_style: String(cp.tone_style || prev.tone_style),
      format_style: String(cp.format_style || prev.format_style),
      hook_style: String(cp.hook_style || prev.hook_style),
      source_preference: String(cp.source_preference || prev.source_preference),
      comment_strategy: String(cp.comment_strategy || prev.comment_strategy),
      avoid: String(cp.avoid || prev.avoid),
      winning_examples: listToText(cp.winning_examples),
      custom_instruction: String(cp.custom_instruction || prev.custom_instruction),
    }));
    setVoice({
      'Tích cực': preset.voice_config?.['Tích cực'] || INITIAL_VOICE['Tích cực'],
      'Trung tính': preset.voice_config?.['Trung tính'] || INITIAL_VOICE['Trung tính'],
      'Cảnh báo': preset.voice_config?.['Cảnh báo'] || INITIAL_VOICE['Cảnh báo'],
      'Đồng cảm': preset.voice_config?.['Đồng cảm'] || INITIAL_VOICE['Đồng cảm'],
    });
    setVisual((prev) => ({
      ...prev,
      ...(preset.visual_config || {}),
    }));
    setRouting((prev) => ({
      ...prev,
      enabled: true,
      label: prev.label || identity.channel_id || preset.routing?.label || '',
      categories: (preset.routing?.categories || []).join(', '),
      strong_keywords: (preset.routing?.strong_keywords || []).join(', '),
      medium_keywords: (preset.routing?.medium_keywords || []).join(', '),
    }));
  };

  const applySingleVoiceToAll = (voiceId: string) => {
    const clean = voiceId.trim();
    if (!clean) return;
    setVoice({
      'Tích cực': clean,
      'Trung tính': clean,
      'Cảnh báo': clean,
      'Đồng cảm': clean,
    });
  };

  const handleImageFileChange = (
    slot: keyof ChannelUploadsForm,
    nameField: 'frame_intro_name' | 'frame_content_name' | 'logo_name',
    file: File | null,
  ) => {
    if (!file) {
      setUploads((prev) => ({ ...prev, [slot]: '' }));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = typeof reader.result === 'string' ? reader.result : '';
      setUploads((prev) => ({ ...prev, [slot]: dataUrl }));
      setVisual((prev) => ({
        ...prev,
        [nameField]: file.name,
        ...(nameField === 'frame_content_name' ? { frame_content_disabled: false } : {}),
        ...(nameField === 'logo_name' ? { logo_disabled: false } : {}),
      }));
    };
    reader.readAsDataURL(file);
  };

  const normalizedChannelId = useMemo(
    () => identity.channel_id.trim().replace(/^@+/, '').replace(/\s+/g, '_'),
    [identity.channel_id],
  );

  const isExistingChannel = useMemo(
    () => Boolean(normalizedChannelId && options?.existing_channels?.includes(normalizedChannelId)),
    [normalizedChannelId, options],
  );

  const validationIssues = useMemo(() => {
    const issues: string[] = [];
    if (!normalizedChannelId) {
      issues.push('Chưa nhập mã kênh (Channel ID / TikTok ID).');
    } else if (!/^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$/.test(normalizedChannelId)) {
      issues.push('Mã kênh chỉ được dùng chữ không dấu, số, dấu chấm (.), gạch dưới (_), gạch nối (-), dài 2–64 ký tự.');
    }
    if (!editorial.topic.trim()) {
      issues.push('Nên điền Chủ đề chính trong Bước 1 để AI viết kịch bản chuẩn định vị.');
    }
    if (
      !sources.tiktok.enabled &&
      !sources.facebook.enabled &&
      !sources.article.enabled &&
      !sources.vnego.enabled
    ) {
      issues.push('Cần bật ít nhất 1 nguồn sản xuất ở Bước 3.');
    }
    return issues;
  }, [normalizedChannelId, editorial.topic, sources]);

  const handleSubmit = async () => {
    setErrorMessage('');
    if (!normalizedChannelId || !/^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$/.test(normalizedChannelId)) {
      setErrorMessage('Mã kênh (Channel ID) chưa hợp lệ. Vui lòng kiểm tra lại Bước 1.');
      setStep('identity');
      return;
    }

    setSubmitting(true);
    try {
      const response = await channelsApi.registerChannel({
        channel_id: normalizedChannelId,
        template_channel: templateChannel,
        identity: {
          email: identity.email.trim(),
          machine_id: identity.machine_id.trim() || '1',
          video_limit_per_run: Number(identity.video_limit_per_run) || 3,
          hide_chrome: identity.hide_chrome,
          active: identity.active,
        },
        content_profile: {
          ...editorial,
          channel_name: editorial.channel_name.trim() || normalizedChannelId,
        },
        routing: {
          ...routing,
          label: routing.label.trim() || editorial.channel_name.trim() || normalizedChannelId,
        },
        voice_config: voice,
        visual_config: visual,
        uploads,
        sources,
      });
      setResult(response);
      setStep('review');
      await refreshUser();
      await loadAll();
    } catch (err: any) {
      setErrorMessage(err?.message || 'Đăng ký kênh thất bại.');
    } finally {
      setSubmitting(false);
    }
  };

  const resetForm = () => {
    setIdentity(INITIAL_IDENTITY);
    setEditorial(INITIAL_EDITORIAL);
    setRouting(INITIAL_ROUTING);
    setVoice(INITIAL_VOICE);
    setVisual(INITIAL_VISUAL);
    setUploads(INITIAL_UPLOADS);
    setSources(INITIAL_SOURCES);
    setTemplateChannel('');
    setResult(null);
    setErrorMessage('');
    setStep('identity');
  };

  return {
    step,
    setStep,
    options,
    registered,
    loading,
    submitting,
    errorMessage,
    setErrorMessage,
    result,
    templateChannel,
    applyTemplateChannel,
    identity,
    setIdentity,
    editorial,
    setEditorial,
    routing,
    setRouting,
    voice,
    setVoice,
    applySingleVoiceToAll,
    visual,
    setVisual,
    uploads,
    handleImageFileChange,
    sources,
    setSources,
    normalizedChannelId,
    isExistingChannel,
    validationIssues,
    handleSubmit,
    resetForm,
    reload: loadAll,
  };
}

export type ChannelRegisterController = ReturnType<typeof useChannelRegisterController>;
