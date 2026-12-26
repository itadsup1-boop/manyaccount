import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  Eye,
  EyeOff,
  Film,
  Globe,
  Layers,
  LayoutGrid,
  MapPin,
  Mic,
  Music,
  Newspaper,
  Pause,
  Play,
  PlaySquare,
  Plus,
  RotateCcw,
  Send,
  Shield,
  SkipBack,
  SkipForward,
  Sliders,
  Sparkles,
  Target,
  Trash2,
  Tv,
  Type,
  Users,
  Video,
  Volume2,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import {
  buildResolvedModeSpec,
  getAllAvailableModeSpecs,
  type CustomEditModeRecord,
  type EditModeCategory,
  type EditModeId,
  type EditModeOverrides,
} from './editModesCatalog';
import type { PreviewVisualConfig } from './EditModePreviewStudio';
import './CapCutEditWorkbench.css';

const TOTAL_DURATION = 16; // 16s visual simulation: 0–4s Intro (25%) | 4–16s Body (75%)
const INTRO_END = 4;

interface SubtitlePhrase {
  id: string;
  start: number;
  end: number;
  words: string[];
  highlightIdx: number;
}

const SAMPLE_SUBTITLE_PHRASES: SubtitlePhrase[] = [
  {
    id: 'sub_1',
    start: 4.0,
    end: 7.0,
    words: ['THỊ', 'TRƯỜNG', 'NHÀ', 'ĐẤT', 'BẤT', 'NGỜ'],
    highlightIdx: 3,
  },
  {
    id: 'sub_2',
    start: 7.0,
    end: 10.0,
    words: ['TĂNG', 'MẠNH', '28%', 'TRONG', 'QUÝ', 'NÀY'],
    highlightIdx: 2,
  },
  {
    id: 'sub_3',
    start: 10.0,
    end: 13.0,
    words: ['CHUYÊN', 'GIA', 'CHỈ', 'RA', 'ĐIỂM', 'NÓNG'],
    highlightIdx: 5,
  },
  {
    id: 'sub_4',
    start: 13.0,
    end: 16.0,
    words: ['THEO', 'DÕI', 'KÊNH', 'ĐỂ', 'CẬP', 'NHẬT'],
    highlightIdx: 1,
  },
];

const BROLL_BEATS = [
  { id: 'beat_1', start: 0, end: 4, label: 'Beat 1 · Ảnh mở đầu', scene: 'Ảnh báo chính (Hook)', cls: 'cc-footage-layer--beat-0' },
  { id: 'beat_2', start: 4, end: 7, label: 'Beat 2 · Toàn cảnh', scene: 'B-Roll toàn cảnh · Ken Burns', cls: 'cc-footage-layer--beat-1' },
  { id: 'beat_3', start: 7, end: 10, label: 'Beat 3 · Số liệu 28%', scene: 'Cận cảnh biểu đồ / số liệu', cls: 'cc-footage-layer--beat-2' },
  { id: 'beat_4', start: 10, end: 13, label: 'Beat 4 · Hiện trường', scene: 'B-Roll hiện trường · Zoom', cls: 'cc-footage-layer--beat-3' },
  { id: 'beat_5', start: 13, end: 16, label: 'Beat 5 · Kết bài', scene: 'Ảnh kết & kêu gọi theo dõi', cls: 'cc-footage-layer--beat-0' },
];

type ClipSelectionId =
  | 'frame_intro'
  | 'frame_body'
  | 'title_intro'
  | 'title_body'
  | 'sub_body'
  | 'fx_logo'
  | 'fx_delogo'
  | 'video_main'
  | 'voice_intro'
  | 'voice_body'
  | 'bgm';

type InspectorTab = 'visual' | 'text' | 'audio';

const WAVEFORM_BARS = [
  24, 52, 74, 42, 88, 60, 32, 78, 92, 48, 66, 38, 84, 54, 70, 28,
  80, 62, 44, 90, 56, 36, 76, 86, 40, 68, 50, 82, 34, 72, 58, 46,
];

function WaveformSvg({ ducked = false }: { ducked?: boolean }) {
  return (
    <svg
      className="cc-waveform"
      viewBox="0 0 320 40"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      {WAVEFORM_BARS.map((h, idx) => {
        const scaledH = ducked ? Math.max(6, Math.round(h * 0.22)) : Math.max(8, Math.round(h * 0.34));
        const y = 20 - scaledH / 2;
        return (
          <rect
            key={idx}
            x={idx * 10 + 2}
            y={y}
            width={5}
            height={scaledH}
            rx={2}
            fill="currentColor"
          />
        );
      })}
      {ducked && (
        <path
          d="M 0 18 L 14 28 L 76 28 L 84 18 L 94 28 L 310 28 L 320 18"
          fill="none"
          stroke="#fde047"
          strokeWidth="2"
          strokeDasharray="4 3"
        />
      )}
    </svg>
  );
}

function formatTimecode(sec: number): string {
  const clamped = Math.max(0, Math.min(TOTAL_DURATION, sec));
  const whole = Math.floor(clamped);
  const tenths = Math.floor((clamped - whole) * 10);
  return `00:${String(whole).padStart(2, '0')}.${tenths}`;
}

export interface AvailableSourceOption {
  key: string;
  name: string;
  url?: string;
  portal_id?: string;
  from_channel?: string;
}

export interface EditModeUsageData {
  channel_id: string;
  default_edit_mode: string;
  by_tool: Array<{
    tool_id: string;
    tool_label: string;
    count: number;
    active_modes: string[];
    can_assign?: boolean;
    per_source_assign?: boolean;
    can_add?: boolean;
    available_sources?: AvailableSourceOption[];
    available_portals?: Array<{ id: string; label: string; url?: string }>;
    sources: Array<{ source_id?: string; name: string; mode_id: string; active: boolean }>;
  }>;
  by_mode: Record<
    string,
    Array<{ tool_id: string; tool_label: string; count: number; examples: string[] }>
  >;
}

export interface QuickAddSourceInput {
  tool_id: string;
  url?: string;
  name?: string;
  portal_id?: string;
  apply_current_mode: boolean;
}

const TOOL_SHORT_LABEL: Record<string, string> = {
  article: 'Bài Báo',
  facebook_page: 'FB Page',
  facebook_group: 'FB Group',
  vnego: 'Nhà Báo',
  tiktok: 'TikTok',
  youtube: 'YouTube',
  telegram: 'Telegram',
};

function renderToolIcon(toolId: string, size = 13) {
  switch (toolId) {
    case 'article':
      return <Newspaper size={size} />;
    case 'facebook_page':
      return <Globe size={size} />;
    case 'facebook_group':
      return <Users size={size} />;
    case 'vnego':
      return <Tv size={size} />;
    case 'tiktok':
      return <Video size={size} />;
    case 'youtube':
      return <PlaySquare size={size} />;
    case 'telegram':
      return <Send size={size} />;
    default:
      return <Layers size={size} />;
  }
}

const QUICK_ADD_META: Record<
  string,
  { urlLabel: string; urlPlaceholder: string; showName?: boolean; namePlaceholder?: string }
> = {
  article: {
    urlLabel: 'Link chuyên mục báo',
    urlPlaceholder: 'VD: https://vnexpress.net/thoi-su',
  },
  facebook_page: {
    urlLabel: 'Link Fanpage Facebook',
    urlPlaceholder: 'VD: https://facebook.com/vtv24',
    showName: true,
    namePlaceholder: 'Tên gợi nhớ (tùy chọn)',
  },
  facebook_group: {
    urlLabel: 'Link Facebook Group',
    urlPlaceholder: 'VD: https://facebook.com/groups/123456',
    showName: true,
    namePlaceholder: 'Tên nhóm (tùy chọn)',
  },
  tiktok: {
    urlLabel: 'Link hoặc @ID kênh nguồn TikTok',
    urlPlaceholder: 'VD: @kenhnguon hoặc tiktok.com/@...',
    showName: true,
    namePlaceholder: 'Tên kênh TikTok (nếu hệ thống chưa lấy được)',
  },
  youtube: {
    urlLabel: 'Link kênh YouTube (tự vào /shorts)',
    urlPlaceholder: 'VD: https://youtube.com/@TenKenh',
    showName: true,
    namePlaceholder: 'Tên kênh YT (tùy chọn)',
  },
};

export interface CapCutEditWorkbenchProps {
  /** 'full' = 3-pane CapCut Desktop (/edit-studio); 'embedded' = compact CapCut inside Tool tabs */
  layout?: 'full' | 'embedded';
  selectedMode: EditModeId;
  onSelectMode: (modeId: EditModeId) => void;
  channelId?: string;
  config?: PreviewVisualConfig;
  modeOverrides?: Record<string, EditModeOverrides>;
  customModes?: CustomEditModeRecord[];
  allowedModes?: EditModeId[];
  savedDefaultMode?: string;
  editModeUsage?: EditModeUsageData | null;
  introFrameUrlOverride?: string;
  contentFrameUrlOverride?: string;
  /** Optional mutation callbacks (enabled in full /edit-studio) */
  onUpdateModeOverrides?: (patch: Partial<EditModeOverrides>) => void;
  onResetActiveMode?: () => void;
  onCreateCustomModeClick?: () => void;
  onDeleteCustomMode?: (modeId: string) => void;
  onApplyModeToTargets?: (
    targets: Array<{ tool_id: string; source_id?: string }>,
    targetLabel: string,
  ) => Promise<void> | void;
  onQuickAddSource?: (input: QuickAddSourceInput) => Promise<void>;
  applyingTargets?: boolean;
  onScrollToCanvasEditor?: () => void;
  headerAction?: React.ReactNode;
}

export default function CapCutEditWorkbench({
  layout = 'full',
  selectedMode,
  onSelectMode,
  channelId = '',
  config = {},
  modeOverrides,
  customModes,
  allowedModes,
  savedDefaultMode,
  editModeUsage,
  introFrameUrlOverride,
  contentFrameUrlOverride,
  onUpdateModeOverrides,
  onResetActiveMode,
  onCreateCustomModeClick,
  onDeleteCustomMode,
  onApplyModeToTargets,
  onQuickAddSource,
  applyingTargets = false,
  onScrollToCanvasEditor,
  headerAction,
}: CapCutEditWorkbenchProps) {
  const [activeCategory, setActiveCategory] = useState<EditModeCategory>('all');
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>('visual');
  const [textEditSubTab, setTextEditSubTab] = useState<'subtitle' | 'title'>('subtitle');
  const [selectedClip, setSelectedClip] = useState<ClipSelectionId>('frame_intro');
  const [playheadSec, setPlayheadSec] = useState<number>(1.8);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [showSafeZone, setShowSafeZone] = useState<boolean>(false);
  const [activeSourceToolId, setActiveSourceToolId] = useState<string>('facebook_page');
  const [busyTargetKey, setBusyTargetKey] = useState<string | null>(null);
  const [addingToolId, setAddingToolId] = useState<string | null>(null);
  const [addFilter, setAddFilter] = useState<string>('');
  const [showManualUrlForm, setShowManualUrlForm] = useState<boolean>(false);
  const [addUrl, setAddUrl] = useState<string>('');
  const [addName, setAddName] = useState<string>('');
  const [addApplyMode, setAddApplyMode] = useState<boolean>(true);
  const [addSubmittingKey, setAddSubmittingKey] = useState<string | null>(null);
  const [addError, setAddError] = useState<string | null>(null);
  const [timelineZoom, setTimelineZoom] = useState<number>(100);
  const [introImgBroken, setIntroImgBroken] = useState(false);
  const [contentImgBroken, setContentImgBroken] = useState(false);
  const [logoImgBroken, setLogoImgBroken] = useState(false);
  const [draggingOverlay, setDraggingOverlay] = useState<'sub' | 'title_intro' | 'title_body' | null>(null);

  const tlCanvasRef = useRef<HTMLDivElement | null>(null);
  const monitorRef = useRef<HTMLDivElement | null>(null);
  const mapDialogRef = useRef<HTMLDialogElement | null>(null);
  const isScrubbingRef = useRef(false);
  const overlayDragStartRef = useRef<{
    target: 'sub' | 'title_intro' | 'title_body';
    clientX: number;
    clientY: number;
    startY1: number;
    startY2: number;
    startBodyY: number;
    startTextX: number;
    startSubV: number;
    startSubL: number;
    startSubR: number;
  } | null>(null);

  useEffect(() => {
    setAddingToolId(null);
    setAddFilter('');
    setShowManualUrlForm(false);
    setAddError(null);
  }, [channelId]);

  // Progressive-enhancement fallback for <dialog closedby="any"> on browsers without native support
  useEffect(() => {
    const dialog = mapDialogRef.current;
    if (!dialog || 'closedBy' in HTMLDialogElement.prototype) return;
    let pressedOutside = false;
    const isOutside = (e: PointerEvent) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    const onDown = (e: PointerEvent) => {
      pressedOutside = isOutside(e);
    };
    const onUp = (e: PointerEvent) => {
      if (pressedOutside && isOutside(e)) dialog.close();
    };
    dialog.addEventListener('pointerdown', onDown);
    dialog.addEventListener('pointerup', onUp);
    return () => {
      dialog.removeEventListener('pointerdown', onDown);
      dialog.removeEventListener('pointerup', onUp);
    };
  }, []);

  const allModes = useMemo(
    () => getAllAvailableModeSpecs(modeOverrides, customModes),
    [modeOverrides, customModes],
  );

  const visibleModes = useMemo(() => {
    let list = allModes;
    if (allowedModes && allowedModes.length > 0) {
      const set = new Set<string>(allowedModes);
      list = list.filter((m) => set.has(m.id) || (m.isCustom && set.has(m.baseModeId)));
    }
    if (layout === 'full' && activeCategory !== 'all') {
      list = list.filter((m) => m.categories.includes(activeCategory));
    }
    return list;
  }, [allModes, allowedModes, layout, activeCategory]);

  const activeSpec = useMemo(
    () => buildResolvedModeSpec(selectedMode, modeOverrides, customModes),
    [selectedMode, modeOverrides, customModes],
  );

  const activeCustomRecord = useMemo(
    () => (customModes || []).find((m) => m.id === selectedMode),
    [customModes, selectedMode],
  );

  const effectiveConfig: PreviewVisualConfig = useMemo(
    () => ({
      ...config,
      ...(activeCustomRecord?.overrides || {}),
      ...(modeOverrides?.[selectedMode] || {}),
    }),
    [config, activeCustomRecord, modeOverrides, selectedMode],
  );

  const layers = activeSpec.resolvedOverrides;
  const canEdit = Boolean(onUpdateModeOverrides && channelId);

  // Smooth requestAnimationFrame playback loop
  useEffect(() => {
    if (!isPlaying) return;
    let frameId = 0;
    let lastTs = performance.now();
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - lastTs) / 1000);
      lastTs = now;
      setPlayheadSec((prev) => {
        const next = prev + dt;
        return next >= TOTAL_DURATION ? 0 : next;
      });
      frameId = window.requestAnimationFrame(tick);
    };
    frameId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frameId);
  }, [isPlaying]);

  const cleanChannel =
    channelId && channelId !== '-- Chọn kênh --' ? encodeURIComponent(channelId) : '';
  const introImgSrc =
    introFrameUrlOverride ||
    (cleanChannel ? `/api/article/channel-image/${cleanChannel}/frame_intro.png` : '');
  const contentImgSrc =
    contentFrameUrlOverride ||
    (cleanChannel ? `/api/article/channel-image/${cleanChannel}/frame_content.png` : '');
  const logoImgSrc = cleanChannel
    ? `/api/article/channel-image/${cleanChannel}/logo.png`
    : '';

  const isIntroPhase = playheadSec < INTRO_END;
  const isAtTransition = Math.abs(playheadSec - INTRO_END) < 0.28;
  const playheadPct = (playheadSec / TOTAL_DURATION) * 100;

  // Compute active Beat (for Article B-Roll) and active Subtitle phrase
  const activeBeatIdx = useMemo(() => {
    const idx = BROLL_BEATS.findIndex((b) => playheadSec >= b.start && playheadSec < b.end);
    return idx >= 0 ? idx : BROLL_BEATS.length - 1;
  }, [playheadSec]);
  const activeBeat = BROLL_BEATS[activeBeatIdx];

  const activeSubPhrase = useMemo(() => {
    if (isIntroPhase || !layers.body_subtitle_enabled) return null;
    return (
      SAMPLE_SUBTITLE_PHRASES.find((p) => playheadSec >= p.start && playheadSec < p.end) ||
      SAMPLE_SUBTITLE_PHRASES[SAMPLE_SUBTITLE_PHRASES.length - 1]
    );
  }, [isIntroPhase, layers.body_subtitle_enabled, playheadSec]);

  const activeSubWordIdx = useMemo(() => {
    if (!activeSubPhrase) return -1;
    const progress = (playheadSec - activeSubPhrase.start) / (activeSubPhrase.end - activeSubPhrase.start);
    return Math.min(
      activeSubPhrase.words.length - 1,
      Math.max(0, Math.floor(progress * activeSubPhrase.words.length)),
    );
  }, [activeSubPhrase, playheadSec]);

  // Visual typography scaling for 9:16 monitor (exact 1080×1920 proportions)
  const rawTextY1 = Math.max(0.04, Math.min(0.88, Number(effectiveConfig.text_y1) || 0.7));
  const rawTextY2 = Math.max(
    rawTextY1 + 0.06,
    Math.min(0.96, Number(effectiveConfig.text_y2) || rawTextY1 + 0.14),
  );
  const rawBodyY =
    Number(effectiveConfig.text_y_content) > 0
      ? Math.max(0.04, Math.min(0.88, Number(effectiveConfig.text_y_content)))
      : Math.min(0.86, rawTextY1 + 0.1);
  const titleTopPct = rawTextY1 * 100;
  const bodyTitleTopPct = rawBodyY * 100;
  const rawTextX = Math.max(-360, Math.min(360, Math.round(Number(effectiveConfig.text_x) || 0)));
  const titleLeftPct = 50 + (rawTextX / 1080) * 100;
  const rawTextW = Math.max(0.25, Math.min(0.98, Number(effectiveConfig.text_w) || 0.74));
  const titleWidthPct = rawTextW * 100;
  const rawTextSize = Math.max(16, Math.min(140, Math.round(Number(effectiveConfig.text_size) || 50)));
  const scaledTitleFontPx = Math.max(9, Math.min(26, Math.round(rawTextSize * 0.22)));
  const titleColor = effectiveConfig.text_color || '#ffffff';
  const titleAlign = effectiveConfig.text_align || 'center';
  const rawTextStroke = Math.max(0, Math.min(12, Math.round(Number(effectiveConfig.text_stroke ?? 0))));
  const titleStrokeColor = effectiveConfig.text_stroke_color || '#000000';

  const rawSubV = Math.max(40, Math.min(1550, Math.round(Number(effectiveConfig.sub_margin_v ?? 150))));
  const rawSubL = Math.max(0, Math.min(450, Math.round(Number(effectiveConfig.sub_margin_l ?? 60))));
  const rawSubR = Math.max(0, Math.min(450, Math.round(Number(effectiveConfig.sub_margin_r ?? 60))));
  const rawSubSize = Math.max(16, Math.min(140, Math.round(Number(effectiveConfig.sub_font_size ?? 70))));
  const rawSubStroke = Math.max(0, Math.min(12, Math.round(Number(effectiveConfig.sub_stroke ?? 4))));
  const subStrokeColor = effectiveConfig.sub_stroke_color || '#000000';
  const subAlign = effectiveConfig.sub_align || 'center';
  const subBottomPct = Math.max(6, Math.min(82, (rawSubV / 1920) * 100));
  const subLeftPct = Math.max(2, Math.min(48, (rawSubL / 1080) * 100));
  const subRightPct = Math.max(2, Math.min(48, (rawSubR / 1080) * 100));
  const scaledSubFontPx = Math.max(9, Math.min(24, Math.round(rawSubSize * 0.19)));
  const subColor = effectiveConfig.sub_color || '#ffffff';
  const subHighlight = effectiveConfig.sub_highlight_color || '#ffd54a';

  const startOverlayDrag = (
    e: React.PointerEvent<HTMLDivElement>,
    target: 'sub' | 'title_intro' | 'title_body',
  ) => {
    if (!canEdit) return;
    e.stopPropagation();
    setIsPlaying(false);
    setDraggingOverlay(target);
    setInspectorTab('text');
    setTextEditSubTab(target === 'sub' ? 'subtitle' : 'title');
    setSelectedClip(target === 'sub' ? 'sub_body' : target);
    e.currentTarget.setPointerCapture(e.pointerId);
    overlayDragStartRef.current = {
      target,
      clientX: e.clientX,
      clientY: e.clientY,
      startY1: rawTextY1,
      startY2: rawTextY2,
      startBodyY: rawBodyY,
      startTextX: rawTextX,
      startSubV: rawSubV,
      startSubL: rawSubL,
      startSubR: rawSubR,
    };
  };

  const moveOverlayDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    const drag = overlayDragStartRef.current;
    const monitor = monitorRef.current;
    if (!drag || !monitor || !onUpdateModeOverrides) return;
    e.stopPropagation();
    const rect = monitor.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;

    const dxRatio = (e.clientX - drag.clientX) / rect.width;
    const dyRatio = (e.clientY - drag.clientY) / rect.height;

    if (drag.target === 'sub') {
      const nextSubV = Math.max(40, Math.min(1550, Math.round(drag.startSubV - dyRatio * 1920)));
      const dxPx = Math.round(dxRatio * 1080);
      const boxW = Math.max(240, 1080 - drag.startSubL - drag.startSubR);
      const nextL = Math.max(0, Math.min(1080 - boxW, drag.startSubL + dxPx));
      const nextR = Math.max(0, 1080 - boxW - nextL);
      onUpdateModeOverrides({
        sub_margin_v: nextSubV,
        sub_margin_l: nextL,
        sub_margin_r: nextR,
        text_position_mode: 'manual',
      });
    } else if (drag.target === 'title_intro') {
      const boxH = Math.max(0.08, drag.startY2 - drag.startY1);
      const nextY1 = Number(Math.max(0.04, Math.min(0.88, drag.startY1 + dyRatio)).toFixed(4));
      const nextY2 = Number(Math.min(0.98, nextY1 + boxH).toFixed(4));
      let nextX = Math.max(-350, Math.min(350, Math.round(drag.startTextX + dxRatio * 1080)));
      if (Math.abs(nextX) <= 14) nextX = 0;
      onUpdateModeOverrides({
        text_y1: nextY1,
        text_y2: nextY2,
        text_x: nextX,
        text_position_mode: 'manual',
      });
    } else {
      const nextBodyY = Number(Math.max(0.04, Math.min(0.88, drag.startBodyY + dyRatio)).toFixed(4));
      let nextX = Math.max(-350, Math.min(350, Math.round(drag.startTextX + dxRatio * 1080)));
      if (Math.abs(nextX) <= 14) nextX = 0;
      onUpdateModeOverrides({
        text_y_content: nextBodyY,
        text_x: nextX,
        text_position_mode: 'manual',
      });
    }
  };

  const endOverlayDrag = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!overlayDragStartRef.current) return;
    e.stopPropagation();
    overlayDragStartRef.current = null;
    setDraggingOverlay(null);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId);
    }
  };

  // Pointer scrubbing on the CapCut timeline ruler & track canvas
  const updatePlayheadFromClientX = useCallback((clientX: number) => {
    const el = tlCanvasRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    setPlayheadSec(Number((ratio * TOTAL_DURATION).toFixed(2)));
  }, []);

  const handleTimelinePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('button.cc-clip')) return;
    isScrubbingRef.current = true;
    setIsPlaying(false);
    e.currentTarget.setPointerCapture(e.pointerId);
    updatePlayheadFromClientX(e.clientX);
  };

  const handleTimelinePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isScrubbingRef.current) return;
    updatePlayheadFromClientX(e.clientX);
  };

  const handleTimelinePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isScrubbingRef.current) return;
    isScrubbingRef.current = false;
    e.currentTarget.releasePointerCapture(e.pointerId);
  };

  const handleClipClick = (clip: ClipSelectionId, jumpSec: number, tab: InspectorTab) => {
    setSelectedClip(clip);
    setInspectorTab(tab);
    if (clip === 'sub_body') setTextEditSubTab('subtitle');
    if (clip === 'title_intro' || clip === 'title_body') setTextEditSubTab('title');
    setIsPlaying(false);
    setPlayheadSec(jumpSec);
  };

  // Plain-Vietnamese live explanation of what FFmpeg is doing at `playheadSec`
  const liveNarration = useMemo(() => {
    if (isIntroPhase) {
      const parts = [
        layers.intro_frame_enabled ? 'Phủ frame_intro.png' : 'Giữ khung hình gốc (không frame)',
        layers.intro_title_enabled ? 'vẽ Tiêu đề Intro' : 'không vẽ tiêu đề',
        layers.intro_audio === 'voice_ai'
          ? `đọc Voice Hook AI (${layers.voice_speed.toFixed(2)}x)`
          : 'giữ tiếng gốc',
        layers.bgm_enabled ? 'trộn BGM tự giảm âm' : null,
        layers.delogo_enabled ? 'làm mờ logo nguồn' : null,
      ].filter(Boolean);
      return parts.join(' + ');
    }
    const parts = [
      activeSpec.body.visualType === 'broll_beats'
        ? `${activeBeat.label} (Ken Burns)`
        : layers.body_frame_enabled
          ? 'Phủ frame_content.png'
          : 'Tháo khung → video gốc Full màn hình',
      layers.body_title_enabled ? 'giữ Tiêu đề thân' : null,
      layers.body_subtitle_enabled ? 'đốt Phụ đề Karaoke ASS' : null,
      layers.body_logo_enabled ? 'gắn Logo kênh' : null,
      layers.delogo_enabled ? 'làm mờ logo nguồn góc trên-phải' : null,
      layers.body_audio === 'voice_ai'
        ? `Voice Script AI (${layers.voice_speed.toFixed(2)}x)`
        : 'Giữ nguyên âm thanh gốc 100%',
      layers.bgm_enabled ? 'BGM -22 LUFS ducking' : 'không trộn nhạc nền',
    ].filter(Boolean);
    return parts.join(' + ');
  }, [isIntroPhase, layers, activeSpec.body.visualType, activeBeat.label]);

  const clipHelpMap: Record<ClipSelectionId, { title: string; desc: string }> = {
    frame_intro: {
      title: 'Frame Intro (00:00 – 00:04)',
      desc: layers.intro_frame_enabled
        ? 'FFmpeg phủ ảnh frame_intro.png của kênh lên toàn màn hình 1080×1920 trong 4 giây mở đầu.'
        : 'Đang tắt Frame Intro — video mở đầu hiển thị trực tiếp không phủ khung.',
    },
    frame_body: {
      title: 'Frame Content (00:04 – 00:16)',
      desc: layers.body_frame_enabled
        ? 'Từ giây thứ 4, FFmpeg chuyển sang phủ frame_content.png xuyên suốt phần thân video.'
        : 'Đang tắt Frame Content — tháo khung hoàn toàn để người xem thấy video gốc sạch full HD.',
    },
    title_intro: {
      title: 'Tiêu đề Intro (drawtext)',
      desc: layers.intro_title_enabled
        ? 'Vẽ tiêu đề lớn trên Intro theo đúng tọa độ Y, cỡ chữ, màu, viền bạn căn chỉnh cho dạng này.'
        : 'Đang tắt Tiêu đề Intro — không đốt chữ ở đoạn mở đầu.',
    },
    title_body: {
      title: 'Tiêu đề trên thân (drawtext)',
      desc: layers.body_title_enabled
        ? 'Giữ tiêu đề cố định trên Frame Content (vị trí text_y_content) xuyên suốt phần nội dung.'
        : 'Đang tắt Tiêu đề thân — phần nội dung sạch chữ tiêu đề.',
    },
    sub_body: {
      title: 'Phụ đề Karaoke / ASS',
      desc: layers.body_subtitle_enabled
        ? 'Đốt phụ đề .ass highlight từ khóa đồng bộ từng câu thoại từ giây thứ 4 đến hết.'
        : 'Đang tắt Phụ đề — bật công tắc bên dưới nếu muốn thêm phụ đề chạy chữ cho dạng này.',
    },
    fx_logo: {
      title: 'Logo thương hiệu kênh',
      desc: layers.body_logo_enabled
        ? 'Overlay file logo.png của kênh lên video để giữ nhận diện thương hiệu.'
        : 'Đang tắt Logo riêng (thường dùng khi khung Frame đã in sẵn logo).',
    },
    fx_delogo: {
      title: 'Xóa logo nguồn (Delogo Blur)',
      desc: layers.delogo_enabled
        ? 'Tự động quét góc trên-phải (44% × 25%) tìm logo nguồn và áp dụng avgblur che mượt.'
        : 'Đang tắt Delogo — giữ nguyên góc trên-phải video gốc.',
    },
    video_main: {
      title: activeSpec.body.visualType === 'broll_beats' ? 'Chuỗi ảnh / B-Roll theo Beat' : 'Track Video nguồn 9:16',
      desc:
        activeSpec.body.visualType === 'broll_beats'
          ? 'Tool Bài Báo tự ghép từng phân cảnh ảnh thật/B-Roll có chuyển động Ken Burns khớp từng câu thoại.'
          : 'Video nguồn tự động scale/crop 1080×1920 (nếu video ngang sẽ tạo nền mờ boxblur phía sau).',
    },
    voice_intro: {
      title: 'Âm thanh mở đầu (00:00 – 00:04)',
      desc:
        layers.intro_audio === 'voice_ai'
          ? `TTS voice.adsup.vn đọc câu Hook mở đầu với tốc độ ${layers.voice_speed.toFixed(2)}x.`
          : 'Giữ nguyên âm thanh gốc của video ngay từ đầu.',
    },
    voice_body: {
      title: 'Âm thanh thân video (00:04 – 00:16)',
      desc:
        layers.body_audio === 'voice_ai'
          ? `TTS đọc toàn bộ kịch bản AI mới với tốc độ ${layers.voice_speed.toFixed(2)}x, chuẩn hóa loudness -14 LUFS.`
          : 'Giữ nguyên 100% âm thanh hiện trường / giọng nói gốc của video nguồn.',
    },
    bgm: {
      title: 'Nhạc nền BGM (Auto-Ducking)',
      desc: layers.bgm_enabled
        ? 'Trộn nhạc nền có bản quyền approved và tự giảm âm lượng (-22 LUFS) mỗi khi có giọng đọc.'
        : 'Đang tắt nhạc nền — chỉ xuất giọng đọc hoặc tiếng gốc sạch.',
    },
  };

  const selectedClipInfo = clipHelpMap[selectedClip];
  const isAudioPlayingNow = isPlaying;

  const categoryTabs: Array<{ id: EditModeCategory; label: string }> = [
    { id: 'all', label: `Tất cả (${allModes.length})` },
    { id: 'facebook', label: 'FB' },
    { id: 'article', label: 'Bài Báo' },
    { id: 'vnego', label: 'Nhà Báo' },
    { id: 'tiktok', label: 'TikTok' },
    { id: 'telegram', label: 'Tele' },
  ];

  const hasFrameVisibleNow = isIntroPhase ? layers.intro_frame_enabled : layers.body_frame_enabled;
  const activeFrameImgSrc = isIntroPhase ? introImgSrc : contentImgSrc;
  const activeFrameBroken = isIntroPhase ? introImgBroken : contentImgBroken;

  const activeFootageClass =
    activeSpec.body.visualType === 'broll_beats'
      ? activeBeat.cls
      : !hasFrameVisibleNow
        ? 'cc-footage-layer--clean'
        : 'cc-footage-layer--video';

  const toolsList = editModeUsage?.by_tool || [];
  const activeSourceTool =
    toolsList.find((t) => t.tool_id === activeSourceToolId) ||
    toolsList.find((t) => t.count > 0) ||
    toolsList[0] ||
    null;

  const runAssign = async (
    key: string,
    targets: Array<{ tool_id: string; source_id?: string }>,
    label: string,
  ) => {
    if (!onApplyModeToTargets || applyingTargets || busyTargetKey) return;
    setBusyTargetKey(key);
    try {
      await onApplyModeToTargets(targets, label);
    } finally {
      setBusyTargetKey(null);
    }
  };

  const renderToolContent = (
    tool: EditModeUsageData['by_tool'][number],
    context: 'sidebar' | 'modal',
  ) => {
    const allMatchCurrent =
      tool.count > 0 &&
      tool.active_modes.length === 1 &&
      tool.active_modes[0] === activeSpec.id;
    const toolCanAssign = Boolean(onApplyModeToTargets && tool.can_assign);
    const showToolApplyBtn =
      toolCanAssign && (tool.count > 0 || tool.tool_id === 'article' || tool.tool_id === 'vnego');
    const toolBusyKey = `${tool.tool_id}:all`;
    const isAddingHere = addingToolId === `${context}:${tool.tool_id}`;
    const allCandidates = tool.available_sources || [];
    const q = addFilter.trim().toLowerCase();
    const filteredCandidates = q
      ? allCandidates.filter(
          (c) =>
            c.name.toLowerCase().includes(q) ||
            (c.from_channel || '').toLowerCase().includes(q) ||
            (c.url || '').toLowerCase().includes(q),
        )
      : allCandidates;

    const handlePickExisting = async (cand: AvailableSourceOption) => {
      if (!onQuickAddSource || addSubmittingKey) return;
      setAddError(null);
      setAddSubmittingKey(cand.key);
      try {
        await onQuickAddSource({
          tool_id: tool.tool_id,
          url: cand.url,
          name: cand.name,
          portal_id: cand.portal_id,
          apply_current_mode: addApplyMode,
        });
      } catch (err: any) {
        setAddError(err?.message || 'Không thêm được nguồn này.');
      } finally {
        setAddSubmittingKey(null);
      }
    };

    return (
      <>
        {/* Action bar: Tool-level apply + "+ Thêm" */}
        <div className="cc-tool-action-bar">
          <div className="cc-tool-action-bar__left">
            {showToolApplyBtn ? (
              allMatchCurrent ? (
                <span className="cc-assigned-badge">
                  <Check size={12} /> Cả Tool đang dùng
                </span>
              ) : (
                <button
                  type="button"
                  className="cc-assign-tool-btn"
                  disabled={applyingTargets || busyTargetKey !== null}
                  onClick={() =>
                    void runAssign(
                      toolBusyKey,
                      [{ tool_id: tool.tool_id, source_id: 'all' }],
                      tool.count > 0 ? `${tool.tool_label} (${tool.count} nguồn)` : tool.tool_label,
                    )
                  }
                >
                  <Target size={12} />
                  {busyTargetKey === toolBusyKey
                    ? 'Đang gán...'
                    : tool.count > 0
                      ? `Gán cả ${tool.count} nguồn`
                      : `Gán cho ${TOOL_SHORT_LABEL[tool.tool_id] || tool.tool_label}`}
                </button>
              )
            ) : !tool.can_assign ? (
              <span className="cc-usage-scope-note">Chọn theo lệnh #1–#4</span>
            ) : null}
            {showToolApplyBtn && !tool.per_source_assign && tool.count > 0 && (
              <span className="cc-usage-scope-note">Chung theo kênh</span>
            )}
          </div>

          {onQuickAddSource && tool.can_add && (
            <button
              type="button"
              className={`cc-add-src-trigger ${isAddingHere ? 'active' : ''}`}
              aria-expanded={isAddingHere}
              title={`Chọn thêm nguồn có sẵn vào ${tool.tool_label}`}
              onClick={() => {
                const key = `${context}:${tool.tool_id}`;
                if (addingToolId === key) {
                  setAddingToolId(null);
                  setAddFilter('');
                  setShowManualUrlForm(false);
                  setAddError(null);
                } else {
                  setAddingToolId(key);
                  setAddFilter('');
                  setShowManualUrlForm(false);
                  setAddUrl('');
                  setAddName('');
                  setAddApplyMode(true);
                  setAddError(null);
                }
              }}
            >
              {isAddingHere ? <X size={11} /> : <Plus size={11} />}
              {isAddingHere
                ? 'Đóng'
                : allCandidates.length > 0
                  ? `Thêm (${allCandidates.length})`
                  : 'Thêm'}
            </button>
          )}
        </div>

        {/* 1-Click Existing Source Picker */}
        {onQuickAddSource && isAddingHere && (
          <div className="cc-quick-add-box" role="region" aria-label={`Chọn nguồn có sẵn cho ${tool.tool_label}`}>
            <div className="cc-quick-add-top">
              <label className="cc-quick-add-check">
                <input
                  type="checkbox"
                  checked={addApplyMode}
                  onChange={(e) => setAddApplyMode(e.target.checked)}
                />
                <span>
                  Gán ngay <strong>{activeSpec.shortName}</strong>
                </span>
              </label>
            </div>

            {allCandidates.length > 4 && (
              <input
                type="search"
                className="cc-quick-add-input"
                aria-label={`Lọc nhanh nguồn ${tool.tool_label}`}
                placeholder={`Lọc trong ${allCandidates.length} nguồn có sẵn...`}
                value={addFilter}
                onChange={(e) => setAddFilter(e.target.value)}
              />
            )}

            {filteredCandidates.length > 0 ? (
              <div className="cc-avail-list">
                {filteredCandidates.map((cand) => (
                  <div key={cand.key} className="cc-avail-row">
                    <div className="cc-avail-row__info">
                      <span className="cc-avail-row__name" title={cand.url || cand.name}>
                        {cand.name}
                      </span>
                      {cand.from_channel && (
                        <span className="cc-avail-row__from">từ {cand.from_channel}</span>
                      )}
                    </div>
                    <button
                      type="button"
                      className="cc-avail-pick-btn"
                      disabled={addSubmittingKey !== null}
                      onClick={() => void handlePickExisting(cand)}
                    >
                      {addSubmittingKey === cand.key ? '...' : '+ Chọn'}
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <div className="cc-avail-empty">
                {allCandidates.length === 0
                  ? `Chưa có nguồn nào khác có sẵn của ${tool.tool_label}.`
                  : `Không tìm thấy nguồn khớp "${addFilter}".`}
              </div>
            )}

            {addError && (
              <div className="cc-quick-add-err" role="alert">
                {addError}
              </div>
            )}

            {tool.tool_id !== 'vnego' && (
              <div className="cc-manual-toggle-wrap">
                <button
                  type="button"
                  className="cc-manual-toggle-link"
                  onClick={() => {
                    setShowManualUrlForm((v) => !v);
                    setAddError(null);
                  }}
                >
                  {showManualUrlForm ? 'Ẩn ô dán link mới' : '+ Hoặc dán link mới ngoài danh sách'}
                </button>
              </div>
            )}

            {tool.tool_id !== 'vnego' && showManualUrlForm && (
              <form
                className="cc-manual-url-form"
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (addSubmittingKey) return;
                  const cleanUrl = addUrl.trim();
                  if (!cleanUrl) {
                    setAddError('Hãy dán link hoặc @ID nguồn trước khi thêm.');
                    return;
                  }
                  setAddError(null);
                  setAddSubmittingKey('__manual__');
                  try {
                    await onQuickAddSource({
                      tool_id: tool.tool_id,
                      url: cleanUrl,
                      name: addName.trim() || undefined,
                      apply_current_mode: addApplyMode,
                    });
                    setAddUrl('');
                    setAddName('');
                    setShowManualUrlForm(false);
                  } catch (err: any) {
                    setAddError(err?.message || 'Không thêm được nguồn.');
                  } finally {
                    setAddSubmittingKey(null);
                  }
                }}
              >
                <input
                  type="text"
                  className="cc-quick-add-input"
                  aria-label={QUICK_ADD_META[tool.tool_id]?.urlLabel || 'Link nguồn'}
                  placeholder={QUICK_ADD_META[tool.tool_id]?.urlPlaceholder || 'Dán link nguồn...'}
                  value={addUrl}
                  onChange={(e) => setAddUrl(e.target.value)}
                />
                {QUICK_ADD_META[tool.tool_id]?.showName && (
                  <input
                    type="text"
                    className="cc-quick-add-input"
                    aria-label={QUICK_ADD_META[tool.tool_id]?.namePlaceholder || 'Tên nguồn'}
                    placeholder={QUICK_ADD_META[tool.tool_id]?.namePlaceholder}
                    value={addName}
                    onChange={(e) => setAddName(e.target.value)}
                  />
                )}
                <div className="cc-quick-add-actions">
                  <button
                    type="submit"
                    className="cc-quick-add-submit"
                    disabled={addSubmittingKey !== null}
                  >
                    {addSubmittingKey === '__manual__' ? 'Đang thêm...' : 'Thêm link mới'}
                  </button>
                </div>
              </form>
            )}
          </div>
        )}

        {/* Active sources list (hidden only if picker is open inside narrow sidebar) */}
        {!(context === 'sidebar' && isAddingHere) && (
          tool.sources.length > 0 ? (
            <div className={`cc-usage-source-list ${context === 'sidebar' ? 'cc-usage-source-list--tall' : ''}`}>
              {tool.sources.map((src, sIdx) => {
                const srcId = src.source_id || String(sIdx);
                const srcSpec = buildResolvedModeSpec(src.mode_id, modeOverrides, customModes);
                const isSameMode = src.mode_id === activeSpec.id;
                const srcKey = `${tool.tool_id}:${srcId}`;
                const canAssignRow = Boolean(toolCanAssign && tool.per_source_assign);

                return (
                  <div
                    key={srcKey}
                    className={`cc-usage-source-row ${isSameMode ? 'is-matched' : ''}`}
                  >
                    <div className="cc-usage-source-row__info">
                      <span className="cc-usage-source-row__name" title={src.name}>
                        {src.name}
                      </span>
                      <button
                        type="button"
                        className={`cc-usage-mode-link ${isSameMode ? 'is-current' : ''}`}
                        title={`Đang dùng "${srcSpec.shortName}" — bấm để mở trên CapCut`}
                        onClick={() => onSelectMode(src.mode_id)}
                      >
                        {srcSpec.shortName}
                      </button>
                    </div>

                    {canAssignRow && (
                      isSameMode ? (
                        <span className="cc-row-done-pill" title="Nguồn này đã dùng dạng đang chọn">
                          <Check size={11} /> Đang dùng
                        </span>
                      ) : (
                        <button
                          type="button"
                          className="cc-assign-row-btn"
                          disabled={applyingTargets || busyTargetKey !== null}
                          title={`Gán riêng "${activeSpec.shortName}" cho ${src.name}`}
                          onClick={() =>
                            void runAssign(
                              srcKey,
                              [{ tool_id: tool.tool_id, source_id: srcId }],
                              `${tool.tool_label} · ${src.name}`,
                            )
                          }
                        >
                          {busyTargetKey === srcKey ? '...' : 'Gán'}
                        </button>
                      )
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="cc-tool-empty-box">
              <span>Kênh @{channelId} chưa có nguồn {TOOL_SHORT_LABEL[tool.tool_id] || tool.tool_label}.</span>
              {onQuickAddSource && tool.can_add && allCandidates.length > 0 && (
                <button
                  type="button"
                  className="cc-avail-pick-btn"
                  onClick={() => {
                    setAddingToolId(`${context}:${tool.tool_id}`);
                    setAddFilter('');
                    setAddApplyMode(true);
                    setAddError(null);
                  }}
                >
                  <Plus size={11} /> Chọn từ {allCandidates.length} nguồn có sẵn
                </button>
              )}
            </div>
          )
        )}
      </>
    );
  };

  const hasSourcesSidebar = layout === 'full' && Boolean(channelId && editModeUsage);

  return (
    <div className="cc-workbench" role="region" aria-label="Trình mô phỏng Edit kiểu CapCut">
      {/* TOP COMPACT HORIZONTAL MODES RIBBON (FULL STUDIO) */}
      {layout === 'full' && (
        <div className="cc-modes-deck" aria-label="Chọn dạng Edit">
          <div className="cc-modes-deck__single">
            <div className="cc-modes-ribbon" role="tablist" aria-label="Danh sách dạng Edit nằm ngang">
              {visibleModes.map((mode) => {
                const isSelected = mode.id === activeSpec.id;
                const isDef = savedDefaultMode === mode.id;
                return (
                  <div key={mode.id} className="cc-mode-item-wrap">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={isSelected}
                      className={`cc-mode-item cc-mode-item--compact ${isSelected ? 'active' : ''}`}
                      style={mode.isCustom && onDeleteCustomMode ? { paddingRight: '2rem' } : undefined}
                      onClick={() => {
                        setIntroImgBroken(false);
                        setContentImgBroken(false);
                        setLogoImgBroken(false);
                        onSelectMode(mode.id);
                      }}
                    >
                      <span className="cc-mode-item__name">{mode.shortName}</span>
                      {isDef && (
                        <span
                          className="cc-mode-dot cc-mode-dot--default"
                          title="Đang là dạng mặc định của kênh"
                          aria-label="Đang là dạng mặc định"
                        />
                      )}
                      {!isDef && mode.isCustomized && (
                        <span
                          className="cc-mode-dot cc-mode-dot--edited"
                          title="Đã tùy biến riêng cho kênh này"
                          aria-label="Đã tùy biến"
                        />
                      )}
                    </button>
                    {mode.isCustom && onDeleteCustomMode && (
                      <button
                        type="button"
                        className="cc-mode-item-del"
                        title={`Xóa dạng "${mode.shortName}"`}
                        aria-label={`Xóa dạng tùy biến ${mode.shortName}`}
                        onClick={() => onDeleteCustomMode(mode.id)}
                      >
                        <Trash2 size={12} />
                      </button>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="cc-modes-deck__filters">
              <div className="cc-cat-strip" role="tablist" aria-label="Lọc dạng edit theo nguồn">
                {categoryTabs.map((cat) => (
                  <button
                    key={cat.id}
                    type="button"
                    role="tab"
                    aria-selected={activeCategory === cat.id}
                    className={`cc-cat-chip ${activeCategory === cat.id ? 'active' : ''}`}
                    onClick={() => setActiveCategory(cat.id)}
                  >
                    {cat.label}
                  </button>
                ))}
              </div>
              {onCreateCustomModeClick && (
                <button
                  type="button"
                  className="cc-create-mini-btn"
                  onClick={onCreateCustomModeClick}
                >
                  <Plus size={13} /> Tạo mới
                </button>
              )}
            </div>
          </div>

          {/* COMPACT 1-LINE USAGE STRIP (CLICK PILL TO JUMP TO TOOL) */}
          {channelId && (
            <div className="cc-usage-strip">
              <div className="cc-usage-strip__left">
                <span className="cc-usage-label">
                  <MapPin size={13} color="#00d2ff" />
                  Đang áp dụng cho:
                </span>
                {editModeUsage ? (
                  (editModeUsage.by_mode?.[activeSpec.id] || []).length > 0 ? (
                    (editModeUsage.by_mode[activeSpec.id] || []).map((entry) => (
                      <button
                        key={entry.tool_id}
                        type="button"
                        className="cc-usage-pill cc-usage-pill--btn"
                        title={
                          entry.examples.length > 0
                            ? `${entry.tool_label}: ${entry.examples.join(', ')}`
                            : entry.tool_label
                        }
                        onClick={() => {
                          setActiveSourceToolId(entry.tool_id);
                          setAddingToolId(null);
                        }}
                      >
                        {renderToolIcon(entry.tool_id, 12)}
                        <span>{TOOL_SHORT_LABEL[entry.tool_id] || entry.tool_label}</span>
                        <strong>· {entry.count}</strong>
                      </button>
                    ))
                  ) : (
                    <span className="cc-usage-pill cc-usage-pill--idle">
                      Chưa gắn nguồn nào trên @{channelId} — chọn nguồn ở cột trái để gán
                    </span>
                  )
                ) : (
                  activeSpec.usedIn.map((u) => (
                    <span key={u} className="cc-usage-pill cc-usage-pill--idle">
                      {u}
                    </span>
                  ))
                )}
              </div>

              {editModeUsage && (
                <button
                  type="button"
                  className="cc-ghost-btn"
                  onClick={() => mapDialogRef.current?.showModal()}
                >
                  <LayoutGrid size={13} />
                  Toàn cảnh {editModeUsage.by_tool.length} Tool
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {/* EMBEDDED MODE STRIP (only in compact/embedded tool tabs) */}
      {layout === 'embedded' && (
        <div className="cc-embedded-modes-bar" role="tablist" aria-label="Chọn dạng edit video">
          {visibleModes.map((mode) => {
            const isSelected = mode.id === activeSpec.id;
            const isDef = savedDefaultMode === mode.id;
            return (
              <button
                key={mode.id}
                type="button"
                role="tab"
                aria-selected={isSelected}
                className={`cc-embedded-mode-pill ${isSelected ? 'active' : ''}`}
                onClick={() => {
                  setIntroImgBroken(false);
                  setContentImgBroken(false);
                  setLogoImgBroken(false);
                  onSelectMode(mode.id);
                }}
              >
                <span>{mode.shortName}</span>
                {isDef && (
                  <span
                    className="cc-mode-dot cc-mode-dot--default"
                    title="Đang là dạng mặc định của kênh"
                    aria-label="Đang là dạng mặc định"
                  />
                )}
                {!isDef && mode.isCustomized && (
                  <span
                    className="cc-mode-dot cc-mode-dot--edited"
                    title="Đã tùy biến riêng cho kênh này"
                    aria-label="Đã tùy biến"
                  />
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* ══════════ UPPER DECK (3-PANE CAPCUT DESKTOP: SOURCES | MONITOR | INSPECTOR) ══════════ */}
      <div
        className={`cc-upper ${
          layout === 'embedded'
            ? 'cc-upper--embedded'
            : hasSourcesSidebar
              ? 'cc-upper--3pane'
              : ''
        }`}
      >
        {/* LEFT PANE: ROOMY SOURCES & 1-CLICK ASSIGNMENT WORKSPACE */}
        {hasSourcesSidebar && editModeUsage && activeSourceTool && (
          <aside className="cc-sources-pane" aria-label={`Nguồn áp dụng trên kênh ${channelId}`}>
            <div className="cc-sources-pane__head">
              <span className="cc-pane-title">
                <Sparkles size={13} color="#00d2ff" /> Nguồn · @{channelId}
              </span>
              <button
                type="button"
                className="cc-icon-text-btn"
                title="Mở bảng toàn cảnh 6 Tool rộng rãi"
                onClick={() => mapDialogRef.current?.showModal()}
              >
                <LayoutGrid size={12} /> Mở rộng
              </button>
            </div>

            <div className="cc-tool-tabs-grid" role="tablist" aria-label="Chọn Tool nguồn">
              {editModeUsage.by_tool.map((tool) => {
                const isCurrentTool = tool.tool_id === activeSourceTool.tool_id;
                const usesActiveMode = tool.active_modes.includes(activeSpec.id);
                return (
                  <button
                    key={tool.tool_id}
                    type="button"
                    role="tab"
                    aria-selected={isCurrentTool}
                    className={`cc-tool-tab-btn ${isCurrentTool ? 'active' : ''}`}
                    onClick={() => {
                      setActiveSourceToolId(tool.tool_id);
                      setAddingToolId(null);
                      setAddError(null);
                    }}
                  >
                    <span className="cc-tool-tab-btn__label">
                      {renderToolIcon(tool.tool_id, 12)}
                      <span>{TOOL_SHORT_LABEL[tool.tool_id] || tool.tool_label}</span>
                    </span>
                    <span className="cc-tool-tab-btn__right">
                      {usesActiveMode && (
                        <span
                          className="cc-tool-active-dot"
                          title={`Đang có nguồn dùng "${activeSpec.shortName}"`}
                        />
                      )}
                      <span className="cc-tool-tab-btn__cnt">{tool.count}</span>
                    </span>
                  </button>
                );
              })}
            </div>

            <div className="cc-sources-pane__body">
              {renderToolContent(activeSourceTool, 'sidebar')}
            </div>
          </aside>
        )}

        {/* CENTER PANE: LIVE 9:16 CAPCUT PLAYER MONITOR */}
        <section className="cc-player-pane" aria-label="Màn hình xem trước 9:16">
          <div className="cc-player-topbar">
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', flexWrap: 'wrap' }}>
              <span
                className={`cc-phase-badge ${
                  isIntroPhase ? 'cc-phase-badge--intro' : 'cc-phase-badge--body'
                }`}
              >
                <Film size={12} />
                {isIntroPhase ? 'INTRO · 0s–4s' : 'THÂN · 4s–16s'}
              </span>
              <span style={{ fontSize: '0.8rem', fontWeight: 800, color: '#f8fafc' }}>
                {activeSpec.shortName}
              </span>
              {activeSpec.body.visualType === 'broll_beats' && (
                <span className="cc-mini-pill cc-mini-pill--custom">{activeBeat.label}</span>
              )}
            </div>

            <div className="cc-player-tools">
              <button
                type="button"
                className={`cc-ghost-btn ${showSafeZone ? 'active' : ''}`}
                aria-pressed={showSafeZone}
                onClick={() => setShowSafeZone((v) => !v)}
              >
                <Shield size={12} /> Vùng an toàn TikTok
              </button>
              {headerAction}
            </div>
          </div>

          {/* 9:16 LIVE MONITOR */}
          <div className="cc-viewport-stage">
            <div ref={monitorRef} className="cc-phone-monitor">
              {/* FOOTAGE / B-ROLL LAYER */}
              <div
                className={`cc-footage-layer ${activeFootageClass}`}
                style={
                  activeSpec.body.visualType === 'broll_beats'
                    ? {
                        transform: `scale(${(1 + ((playheadSec % 3) / 3) * 0.06).toFixed(3)})`,
                      }
                    : undefined
                }
              >
                <div className="cc-footage-scene-card">
                  <span className="cc-footage-scene-title">
                    {activeSpec.body.visualType === 'broll_beats'
                      ? activeBeat.scene
                      : hasFrameVisibleNow
                        ? 'Video lồng trong khung 9:16'
                        : 'Video gốc sạch Full màn hình'}
                  </span>
                  <span className="cc-footage-scene-sub">
                    {isIntroPhase
                      ? layers.intro_frame_enabled
                        ? 'Hiển thị Frame Intro + Hook'
                        : 'Mở đầu nguyên bản'
                      : layers.body_frame_enabled
                        ? 'Hiển thị Frame Content'
                        : 'Không phủ khung che hình'}
                  </span>
                </div>
              </div>

              {/* REAL CHANNEL FRAME PNG OVERLAY */}
              {hasFrameVisibleNow &&
                (activeFrameImgSrc && !activeFrameBroken ? (
                  <img
                    src={activeFrameImgSrc}
                    alt={isIntroPhase ? 'Frame Intro kênh' : 'Frame Content kênh'}
                    className="cc-frame-img"
                    onError={() =>
                      isIntroPhase ? setIntroImgBroken(true) : setContentImgBroken(true)
                    }
                  />
                ) : (
                  <div className="cc-frame-fallback" />
                ))}

              {/* DELOGO BLUR ZONE */}
              {layers.delogo_enabled && (
                <div className="cc-delogo-zone" title="Vùng FFmpeg tự tìm & làm mờ logo đối thủ">
                  ✂️ Blur xóa logo nguồn
                </div>
              )}

              {/* CHANNEL LOGO */}
              {layers.body_logo_enabled && logoImgSrc && !logoImgBroken && (
                <img
                  src={logoImgSrc}
                  alt="Logo kênh"
                  className="cc-logo-img"
                  onError={() => setLogoImgBroken(true)}
                />
              )}

              {/* INTRO TITLE (DIRECTLY DRAGGABLE) */}
              {isIntroPhase && layers.intro_title_enabled && (
                <div
                  className={`cc-title-overlay ${canEdit ? 'cc-title-overlay--editable' : ''} ${
                    draggingOverlay === 'title_intro' ? 'cc-overlay-dragging' : ''
                  }`}
                  title={canEdit ? 'Kéo thả trực tiếp để di chuyển Tiêu đề Intro' : undefined}
                  style={{
                    top: `${titleTopPct}%`,
                    left: `${titleLeftPct}%`,
                    width: `${titleWidthPct}%`,
                    fontSize: `${scaledTitleFontPx}px`,
                    color: titleColor,
                    textAlign: titleAlign,
                    WebkitTextStroke:
                      rawTextStroke > 0
                        ? `${Math.max(0.5, rawTextStroke * 0.25)}px ${titleStrokeColor}`
                        : undefined,
                  }}
                  onPointerDown={(e) => startOverlayDrag(e, 'title_intro')}
                  onPointerMove={moveOverlayDrag}
                  onPointerUp={endOverlayDrag}
                  onPointerCancel={endOverlayDrag}
                >
                  {draggingOverlay === 'title_intro' && (
                    <span className="cc-drag-hint-badge">
                      Y: {Math.round(titleTopPct)}% · X: {rawTextX}px
                    </span>
                  )}
                  TIÊU ĐỀ MỞ ĐẦU THU HÚT NGƯỜI XEM
                </div>
              )}

              {/* BODY PERSISTENT TITLE (DIRECTLY DRAGGABLE) */}
              {!isIntroPhase && layers.body_title_enabled && (
                <div
                  className={`cc-title-overlay ${canEdit ? 'cc-title-overlay--editable' : ''} ${
                    draggingOverlay === 'title_body' ? 'cc-overlay-dragging' : ''
                  }`}
                  title={canEdit ? 'Kéo thả trực tiếp để di chuyển Tiêu đề phần thân' : undefined}
                  style={{
                    top: `${bodyTitleTopPct}%`,
                    left: `${titleLeftPct}%`,
                    width: `${titleWidthPct}%`,
                    fontSize: `${Math.max(9, scaledTitleFontPx - 1)}px`,
                    color: titleColor,
                    textAlign: titleAlign,
                    WebkitTextStroke:
                      rawTextStroke > 0
                        ? `${Math.max(0.5, rawTextStroke * 0.25)}px ${titleStrokeColor}`
                        : undefined,
                  }}
                  onPointerDown={(e) => startOverlayDrag(e, 'title_body')}
                  onPointerMove={moveOverlayDrag}
                  onPointerUp={endOverlayDrag}
                  onPointerCancel={endOverlayDrag}
                >
                  {draggingOverlay === 'title_body' && (
                    <span className="cc-drag-hint-badge">
                      Y thân: {Math.round(bodyTitleTopPct)}% · X: {rawTextX}px
                    </span>
                  )}
                  TIÊU ĐỀ CỐ ĐỊNH TRÊN FRAME CONTENT
                </div>
              )}

              {/* LIVE SYNCED KARAOKE SUBTITLES (DIRECTLY DRAGGABLE) */}
              {!isIntroPhase && activeSubPhrase && (
                <div
                  className={`cc-sub-overlay ${canEdit ? 'cc-sub-overlay--editable' : ''} ${
                    draggingOverlay === 'sub' ? 'cc-overlay-dragging' : ''
                  }`}
                  title={canEdit ? 'Kéo thả trực tiếp để đặt vị trí Phụ đề Karaoke' : undefined}
                  style={{
                    bottom: `${subBottomPct}%`,
                    left: `${subLeftPct}%`,
                    right: `${subRightPct}%`,
                    fontSize: `${scaledSubFontPx}px`,
                    justifyContent:
                      subAlign === 'left'
                        ? 'flex-start'
                        : subAlign === 'right'
                          ? 'flex-end'
                          : 'center',
                    WebkitTextStroke:
                      rawSubStroke > 0
                        ? `${Math.max(0.5, rawSubStroke * 0.22)}px ${subStrokeColor}`
                        : undefined,
                  }}
                  onPointerDown={(e) => startOverlayDrag(e, 'sub')}
                  onPointerMove={moveOverlayDrag}
                  onPointerUp={endOverlayDrag}
                  onPointerCancel={endOverlayDrag}
                >
                  {draggingOverlay === 'sub' && (
                    <span className="cc-drag-hint-badge">
                      Cách đáy: {rawSubV}px · L:{rawSubL} R:{rawSubR}
                    </span>
                  )}
                  {activeSubPhrase.words.map((word, wIdx) => {
                    const isHighlighted =
                      wIdx === activeSubPhrase.highlightIdx || wIdx === activeSubWordIdx;
                    return (
                      <span
                        key={`${activeSubPhrase.id}_${wIdx}`}
                        className={`cc-sub-word ${wIdx <= activeSubWordIdx ? 'cc-sub-word--spoken' : ''}`}
                        style={{ color: isHighlighted ? subHighlight : subColor }}
                      >
                        {word}
                      </span>
                    );
                  })}
                </div>
              )}

              {/* TRANSITION INDICATOR AT 4.0s */}
              {isAtTransition && (
                <div className="cc-transition-flash">
                  <span>
                    ⚡ Chuyển cảnh:{' '}
                    {layers.body_frame_enabled ? 'Sang Frame Content' : 'Tháo Frame → Video sạch'}
                  </span>
                </div>
              )}

              {/* OPTIONAL TIKTOK SAFE ZONE */}
              {showSafeZone && (
                <>
                  <div className="cc-safezone-right" aria-hidden="true">
                    <span className="cc-safezone-icon" />
                    <span className="cc-safezone-icon" />
                    <span className="cc-safezone-icon" />
                  </div>
                  <div className="cc-safezone-bottom">Vùng che caption TikTok (tránh đặt chữ)</div>
                </>
              )}

              {/* LIVE AUDIO HUD */}
              <div className="cc-audio-hud">
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                  {(isIntroPhase ? layers.intro_audio : layers.body_audio) === 'voice_ai' ? (
                    <>
                      <Mic size={10} color="#38bdf8" />
                      {isIntroPhase ? 'Hook AI' : 'Script AI'} {layers.voice_speed.toFixed(2)}x
                    </>
                  ) : (
                    <>
                      <Volume2 size={10} color="#34d399" />
                      Tiếng gốc 100%
                    </>
                  )}
                  {layers.bgm_enabled && <span style={{ color: '#c084fc' }}>+ BGM</span>}
                </span>
                <span className={`cc-vu-bars ${isAudioPlayingNow ? 'cc-vu-bars--playing' : ''}`}>
                  <span className="cc-vu-bar" />
                  <span className="cc-vu-bar" />
                  <span className="cc-vu-bar" />
                  <span className="cc-vu-bar" />
                </span>
              </div>
            </div>
          </div>

          {/* CAPCUT TRANSPORT BAR + NATIVE SCRUBBER */}
          <div className="cc-transport">
            <input
              type="range"
              className="cc-scrub-slider"
              aria-label="Thanh tua thời gian mô phỏng video"
              aria-valuetext={`${formatTimecode(playheadSec)} trên ${formatTimecode(TOTAL_DURATION)} — ${isIntroPhase ? 'Đoạn Intro' : 'Đoạn Thân video'}`}
              min={0}
              max={TOTAL_DURATION}
              step={0.1}
              value={playheadSec}
              style={{ ['--cc-progress' as any]: `${playheadPct}%` }}
              onChange={(e) => {
                setIsPlaying(false);
                setPlayheadSec(Number(e.target.value));
              }}
            />

            <div className="cc-transport-row">
              <div className="cc-transport-btns">
                <button
                  type="button"
                  className="cc-icon-btn"
                  title="Về đầu video (00:00)"
                  aria-label="Về đầu video"
                  onClick={() => {
                    setIsPlaying(false);
                    setPlayheadSec(0);
                  }}
                >
                  <SkipBack size={14} />
                </button>
                <button
                  type="button"
                  className="cc-play-btn"
                  onClick={() => setIsPlaying((p) => !p)}
                >
                  {isPlaying ? <Pause size={14} /> : <Play size={14} />}
                  {isPlaying ? 'Tạm dừng' : 'Phát thử'}
                </button>
                <button
                  type="button"
                  className="cc-icon-btn"
                  title="Nhảy tới mốc chuyển cảnh Intro → Thân (00:04)"
                  aria-label="Nhảy tới mốc chuyển cảnh 4 giây"
                  onClick={() => {
                    setIsPlaying(false);
                    setPlayheadSec(INTRO_END);
                  }}
                >
                  <SkipForward size={14} />
                </button>
                <span className="cc-timecode">
                  {formatTimecode(playheadSec)} <span>/ {formatTimecode(TOTAL_DURATION)}</span>
                </span>
              </div>

              <div className="cc-jump-pills">
                <button
                  type="button"
                  className="cc-jump-pill"
                  onClick={() => {
                    setIsPlaying(false);
                    setPlayheadSec(1.5);
                  }}
                >
                  Intro (1.5s)
                </button>
                <button
                  type="button"
                  className="cc-jump-pill"
                  onClick={() => {
                    setIsPlaying(false);
                    setPlayheadSec(4.0);
                  }}
                >
                  ⚡ Chuyển cảnh (4s)
                </button>
                <button
                  type="button"
                  className="cc-jump-pill"
                  onClick={() => {
                    setIsPlaying(false);
                    setPlayheadSec(8.5);
                  }}
                >
                  Thân video (8.5s)
                </button>
              </div>
            </div>

            <div className="cc-narration-strip" aria-live="polite">
              <strong>FFmpeg tại {formatTimecode(playheadSec)}:</strong>
              <span>{liveNarration}</span>
            </div>
          </div>
        </section>

        {/* RIGHT PANE: CAPCUT INSPECTOR */}
        <aside className="cc-right-pane" aria-label="Bảng tùy biến thông số dạng Edit">
          <div className="cc-inspector-tabs" role="tablist" aria-label="Nhóm thông số tùy biến">
            <button
              type="button"
              role="tab"
              aria-selected={inspectorTab === 'visual'}
              className={`cc-inspector-tab ${inspectorTab === 'visual' ? 'active' : ''}`}
              onClick={() => setInspectorTab('visual')}
            >
              <Layers size={13} /> Khung
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={inspectorTab === 'text'}
              className={`cc-inspector-tab ${inspectorTab === 'text' ? 'active' : ''}`}
              onClick={() => setInspectorTab('text')}
            >
              <Type size={13} /> Chữ & Sub
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={inspectorTab === 'audio'}
              className={`cc-inspector-tab ${inspectorTab === 'audio' ? 'active' : ''}`}
              onClick={() => setInspectorTab('audio')}
            >
              <Volume2 size={13} /> Âm thanh
            </button>
          </div>

          <div className="cc-inspector-body">
            {/* Selected Clip Context Box */}
            <div className="cc-selected-clip-box">
              <strong>📌 {selectedClipInfo.title}</strong>
              {selectedClipInfo.desc}
            </div>

            {!canEdit ? (
              <div style={{ fontSize: '0.76rem', color: '#94a3b8', lineHeight: 1.5 }}>
                <p style={{ margin: '0 0 0.5rem' }}>{activeSpec.summary}</p>
                <p style={{ margin: 0, color: '#cbd5e1' }}>
                  👉 Bấm vào từng block trên Timeline bên dưới hoặc kéo thanh phát để xem chi tiết từng giây. Muốn bật/tắt từng lớp hoặc tạo dạng Edit mới, mở <strong>Studio Dạng Edit</strong> ở thanh menu trái.
                </p>
              </div>
            ) : inspectorTab === 'visual' ? (
              <>
                <label className="cc-dark-toggle" htmlFor="cc-sw-intro-frame">
                  <span>
                    <span className="cc-dark-toggle__label">Frame Intro (0–4s)</span>
                    <span className="cc-dark-toggle__hint">Phủ frame_intro.png mở đầu</span>
                  </span>
                  <input
                    id="cc-sw-intro-frame"
                    type="checkbox"
                    role="switch"
                    className="cc-dark-switch"
                    checked={layers.intro_frame_enabled}
                    onChange={(e) =>
                      onUpdateModeOverrides?.({ intro_frame_enabled: e.target.checked })
                    }
                  />
                </label>

                <label className="cc-dark-toggle" htmlFor="cc-sw-body-frame">
                  <span>
                    <span className="cc-dark-toggle__label">Frame Content (4–16s)</span>
                    <span className="cc-dark-toggle__hint">Tắt để phần thân full màn hình sạch</span>
                  </span>
                  <input
                    id="cc-sw-body-frame"
                    type="checkbox"
                    role="switch"
                    className="cc-dark-switch"
                    checked={layers.body_frame_enabled}
                    onChange={(e) =>
                      onUpdateModeOverrides?.({ body_frame_enabled: e.target.checked })
                    }
                  />
                </label>

                <label className="cc-dark-toggle" htmlFor="cc-sw-logo">
                  <span>
                    <span className="cc-dark-toggle__label">Logo kênh (logo.png)</span>
                    <span className="cc-dark-toggle__hint">Hiển thị logo thương hiệu trên video</span>
                  </span>
                  <input
                    id="cc-sw-logo"
                    type="checkbox"
                    role="switch"
                    className="cc-dark-switch"
                    checked={layers.body_logo_enabled}
                    onChange={(e) =>
                      onUpdateModeOverrides?.({ body_logo_enabled: e.target.checked })
                    }
                  />
                </label>

                <label className="cc-dark-toggle" htmlFor="cc-sw-delogo">
                  <span>
                    <span className="cc-dark-toggle__label">Xóa logo nguồn (Delogo)</span>
                    <span className="cc-dark-toggle__hint">Làm mờ vùng góc trên-phải đối thủ</span>
                  </span>
                  <input
                    id="cc-sw-delogo"
                    type="checkbox"
                    role="switch"
                    className="cc-dark-switch"
                    checked={layers.delogo_enabled}
                    onChange={(e) =>
                      onUpdateModeOverrides?.({ delogo_enabled: e.target.checked })
                    }
                  />
                </label>
              </>
            ) : inspectorTab === 'text' ? (
              <>
                <label className="cc-dark-toggle" htmlFor="cc-sw-intro-title">
                  <span>
                    <span className="cc-dark-toggle__label">Tiêu đề Intro (0–4s)</span>
                    <span className="cc-dark-toggle__hint">Đốt tiêu đề lớn trên đoạn mở đầu</span>
                  </span>
                  <input
                    id="cc-sw-intro-title"
                    type="checkbox"
                    role="switch"
                    className="cc-dark-switch"
                    checked={layers.intro_title_enabled}
                    onChange={(e) =>
                      onUpdateModeOverrides?.({ intro_title_enabled: e.target.checked })
                    }
                  />
                </label>

                <label className="cc-dark-toggle" htmlFor="cc-sw-body-title">
                  <span>
                    <span className="cc-dark-toggle__label">Tiêu đề cố định thân (4–16s)</span>
                    <span className="cc-dark-toggle__hint">Giữ tiêu đề trên Frame Content</span>
                  </span>
                  <input
                    id="cc-sw-body-title"
                    type="checkbox"
                    role="switch"
                    className="cc-dark-switch"
                    checked={layers.body_title_enabled}
                    onChange={(e) =>
                      onUpdateModeOverrides?.({ body_title_enabled: e.target.checked })
                    }
                  />
                </label>

                <label className="cc-dark-toggle" htmlFor="cc-sw-sub">
                  <span>
                    <span className="cc-dark-toggle__label">Phụ đề Karaoke / ASS</span>
                    <span className="cc-dark-toggle__hint">Kéo trực tiếp trên màn hình 9:16 hoặc chỉnh bên dưới</span>
                  </span>
                  <input
                    id="cc-sw-sub"
                    type="checkbox"
                    role="switch"
                    className="cc-dark-switch"
                    checked={layers.body_subtitle_enabled}
                    onChange={(e) => {
                      onUpdateModeOverrides?.({ body_subtitle_enabled: e.target.checked });
                      if (e.target.checked) {
                        setTextEditSubTab('subtitle');
                        if (playheadSec < INTRO_END) setPlayheadSec(5.5);
                      }
                    }}
                  />
                </label>

                {/* INLINE CAPCUT SUBTITLE & TITLE PROPERTY CONTROLS */}
                <div className="cc-sub-editor-box">
                  <div className="cc-sub-editor-tabs" role="tablist" aria-label="Chọn lớp chữ để căn chỉnh">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={textEditSubTab === 'subtitle'}
                      className={`cc-sub-editor-tab ${textEditSubTab === 'subtitle' ? 'active' : ''}`}
                      onClick={() => {
                        setTextEditSubTab('subtitle');
                        if (playheadSec < INTRO_END) {
                          setIsPlaying(false);
                          setPlayheadSec(5.5);
                        }
                      }}
                    >
                      💬 Chỉnh Phụ đề
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={textEditSubTab === 'title'}
                      className={`cc-sub-editor-tab ${textEditSubTab === 'title' ? 'active' : ''}`}
                      onClick={() => {
                        setTextEditSubTab('title');
                        if (layers.intro_title_enabled && playheadSec >= INTRO_END) {
                          setIsPlaying(false);
                          setPlayheadSec(1.8);
                        }
                      }}
                    >
                      T Chỉnh Tiêu đề
                    </button>
                  </div>

                  {textEditSubTab === 'subtitle' ? (
                    <>
                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <label htmlFor="cc-sub-v">Vị trí từ đáy (kéo lên/xuống)</label>
                          <span>{rawSubV}px</span>
                        </div>
                        <input
                          id="cc-sub-v"
                          type="range"
                          className="cc-scrub-slider"
                          min={40}
                          max={1550}
                          step={5}
                          value={rawSubV}
                          style={{ ['--cc-progress' as any]: `${((rawSubV - 40) / 1510) * 100}%` }}
                          onChange={(e) =>
                            onUpdateModeOverrides?.({
                              sub_margin_v: Number(e.target.value),
                              text_position_mode: 'manual',
                            })
                          }
                        />
                        <div className="cc-preset-row">
                          {[
                            { label: 'Dưới', v: 200 },
                            { label: 'An toàn', v: 420 },
                            { label: 'Giữa', v: 860 },
                            { label: 'Trên', v: 1280 },
                          ].map((p) => (
                            <button
                              key={p.label}
                              type="button"
                              className={`cc-preset-chip ${Math.abs(rawSubV - p.v) <= 25 ? 'active' : ''}`}
                              onClick={() =>
                                onUpdateModeOverrides?.({
                                  sub_margin_v: p.v,
                                  text_position_mode: 'manual',
                                })
                              }
                            >
                              {p.label}
                            </button>
                          ))}
                        </div>
                      </div>

                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <label htmlFor="cc-sub-size">Cỡ chữ phụ đề</label>
                          <span>{rawSubSize}px</span>
                        </div>
                        <input
                          id="cc-sub-size"
                          type="range"
                          className="cc-scrub-slider"
                          min={24}
                          max={120}
                          step={2}
                          value={rawSubSize}
                          style={{ ['--cc-progress' as any]: `${((rawSubSize - 24) / 96) * 100}%` }}
                          onChange={(e) =>
                            onUpdateModeOverrides?.({ sub_font_size: Number(e.target.value) })
                          }
                        />
                      </div>

                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <label htmlFor="cc-sub-ml">Lề trái / Lề phải</label>
                          <span>
                            L:{rawSubL} · R:{rawSubR}px
                          </span>
                        </div>
                        <input
                          id="cc-sub-ml"
                          type="range"
                          className="cc-scrub-slider"
                          aria-label="Lề trái phụ đề"
                          min={0}
                          max={420}
                          step={5}
                          value={rawSubL}
                          style={{ ['--cc-progress' as any]: `${(rawSubL / 420) * 100}%` }}
                          onChange={(e) =>
                            onUpdateModeOverrides?.({
                              sub_margin_l: Number(e.target.value),
                              text_position_mode: 'manual',
                            })
                          }
                        />
                        <input
                          type="range"
                          className="cc-scrub-slider"
                          aria-label="Lề phải phụ đề"
                          min={0}
                          max={420}
                          step={5}
                          value={rawSubR}
                          style={{ ['--cc-progress' as any]: `${(rawSubR / 420) * 100}%` }}
                          onChange={(e) =>
                            onUpdateModeOverrides?.({
                              sub_margin_r: Number(e.target.value),
                              text_position_mode: 'manual',
                            })
                          }
                        />
                        <div className="cc-preset-row">
                          <button
                            type="button"
                            className="cc-preset-chip"
                            onClick={() =>
                              onUpdateModeOverrides?.({
                                sub_margin_l: 60,
                                sub_margin_r: 60,
                                text_position_mode: 'manual',
                              })
                            }
                          >
                            Giữa ngang
                          </button>
                          <button
                            type="button"
                            className="cc-preset-chip"
                            onClick={() =>
                              onUpdateModeOverrides?.({
                                sub_margin_l: 60,
                                sub_margin_r: 165,
                                text_position_mode: 'manual',
                              })
                            }
                          >
                            Né nút TikTok phải
                          </button>
                        </div>
                      </div>

                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <span>Căn lề chữ</span>
                          <span>{subAlign}</span>
                        </div>
                        <div className="cc-preset-row">
                          {(['left', 'center', 'right'] as const).map((al) => (
                            <button
                              key={al}
                              type="button"
                              className={`cc-preset-chip ${subAlign === al ? 'active' : ''}`}
                              onClick={() => onUpdateModeOverrides?.({ sub_align: al })}
                            >
                              {al === 'left' ? 'Trái' : al === 'center' ? 'Giữa' : 'Phải'}
                            </button>
                          ))}
                        </div>
                      </div>

                      <div className="cc-color-row">
                        <label className="cc-color-field">
                          <span>Màu chữ</span>
                          <input
                            type="color"
                            value={subColor}
                            onChange={(e) => onUpdateModeOverrides?.({ sub_color: e.target.value })}
                          />
                        </label>
                        <label className="cc-color-field">
                          <span>Highlight</span>
                          <input
                            type="color"
                            value={subHighlight}
                            onChange={(e) =>
                              onUpdateModeOverrides?.({ sub_highlight_color: e.target.value })
                            }
                          />
                        </label>
                      </div>

                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <label htmlFor="cc-sub-stroke">Viền chữ phụ đề</label>
                          <span>{rawSubStroke}px</span>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
                          <input
                            id="cc-sub-stroke"
                            type="range"
                            className="cc-scrub-slider"
                            min={0}
                            max={10}
                            step={1}
                            value={rawSubStroke}
                            style={{ ['--cc-progress' as any]: `${(rawSubStroke / 10) * 100}%` }}
                            onChange={(e) =>
                              onUpdateModeOverrides?.({ sub_stroke: Number(e.target.value) })
                            }
                          />
                          <input
                            type="color"
                            aria-label="Màu viền phụ đề"
                            value={subStrokeColor}
                            style={{ width: 26, height: 22, padding: 0, border: '1px solid #64748b', borderRadius: 5, background: 'transparent' }}
                            onChange={(e) =>
                              onUpdateModeOverrides?.({ sub_stroke_color: e.target.value })
                            }
                          />
                        </div>
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <label htmlFor="cc-title-y">
                            {isIntroPhase ? 'Vị trí dọc Intro (Y)' : 'Vị trí dọc Thân (Y)'}
                          </label>
                          <span>{Math.round(isIntroPhase ? titleTopPct : bodyTitleTopPct)}%</span>
                        </div>
                        <input
                          id="cc-title-y"
                          type="range"
                          className="cc-scrub-slider"
                          min={4}
                          max={88}
                          step={1}
                          value={Math.round(isIntroPhase ? titleTopPct : bodyTitleTopPct)}
                          style={{
                            ['--cc-progress' as any]: `${(((isIntroPhase ? titleTopPct : bodyTitleTopPct) - 4) / 84) * 100}%`,
                          }}
                          onChange={(e) => {
                            const yRatio = Number((Number(e.target.value) / 100).toFixed(4));
                            if (isIntroPhase) {
                              const boxH = Math.max(0.08, rawTextY2 - rawTextY1);
                              onUpdateModeOverrides?.({
                                text_y1: yRatio,
                                text_y2: Number(Math.min(0.98, yRatio + boxH).toFixed(4)),
                                text_position_mode: 'manual',
                              });
                            } else {
                              onUpdateModeOverrides?.({
                                text_y_content: yRatio,
                                text_position_mode: 'manual',
                              });
                            }
                          }}
                        />
                      </div>

                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <label htmlFor="cc-title-size">Cỡ chữ tiêu đề</label>
                          <span>{rawTextSize}px</span>
                        </div>
                        <input
                          id="cc-title-size"
                          type="range"
                          className="cc-scrub-slider"
                          min={20}
                          max={120}
                          step={2}
                          value={rawTextSize}
                          style={{ ['--cc-progress' as any]: `${((rawTextSize - 20) / 100) * 100}%` }}
                          onChange={(e) =>
                            onUpdateModeOverrides?.({ text_size: Number(e.target.value) })
                          }
                        />
                      </div>

                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <label htmlFor="cc-title-w">Độ rộng khung chữ</label>
                          <span>{Math.round(titleWidthPct)}%</span>
                        </div>
                        <input
                          id="cc-title-w"
                          type="range"
                          className="cc-scrub-slider"
                          min={30}
                          max={96}
                          step={1}
                          value={Math.round(titleWidthPct)}
                          style={{ ['--cc-progress' as any]: `${((titleWidthPct - 30) / 66) * 100}%` }}
                          onChange={(e) =>
                            onUpdateModeOverrides?.({
                              text_w: Number((Number(e.target.value) / 100).toFixed(2)),
                              text_position_mode: 'manual',
                            })
                          }
                        />
                      </div>

                      <div className="cc-color-row">
                        <label className="cc-color-field">
                          <span>Màu chữ</span>
                          <input
                            type="color"
                            value={titleColor}
                            onChange={(e) =>
                              onUpdateModeOverrides?.({ text_color: e.target.value })
                            }
                          />
                        </label>
                        <label className="cc-color-field">
                          <span>Màu viền</span>
                          <input
                            type="color"
                            value={titleStrokeColor}
                            onChange={(e) =>
                              onUpdateModeOverrides?.({ text_stroke_color: e.target.value })
                            }
                          />
                        </label>
                      </div>

                      <div className="cc-ctrl-row">
                        <div className="cc-ctrl-head">
                          <span>Căn lề</span>
                          <span>{titleAlign}</span>
                        </div>
                        <div className="cc-preset-row">
                          {(['left', 'center', 'right'] as const).map((al) => (
                            <button
                              key={al}
                              type="button"
                              className={`cc-preset-chip ${titleAlign === al ? 'active' : ''}`}
                              onClick={() => onUpdateModeOverrides?.({ text_align: al })}
                            >
                              {al === 'left' ? 'Trái' : al === 'center' ? 'Giữa' : 'Phải'}
                            </button>
                          ))}
                        </div>
                      </div>
                    </>
                  )}
                </div>

                {onScrollToCanvasEditor && (
                  <button
                    type="button"
                    className="cc-create-mini-btn"
                    style={{ width: '100%', justifyContent: 'center', padding: '0.45rem' }}
                    onClick={onScrollToCanvasEditor}
                  >
                    <Sliders size={13} /> Mở khung kéo thả lớn bên dưới ↓
                  </button>
                )}
              </>
            ) : (
              <>
                <fieldset className="cc-dark-fieldset">
                  <legend>Âm thanh mở đầu (0–4s)</legend>
                  <div className="cc-dark-radios">
                    <label className="cc-dark-radio-pill">
                      <input
                        type="radio"
                        name={`cc-intro-aud-${selectedMode}`}
                        value="voice_ai"
                        checked={layers.intro_audio === 'voice_ai'}
                        onChange={() => onUpdateModeOverrides?.({ intro_audio: 'voice_ai' })}
                      />
                      Voice AI
                    </label>
                    <label className="cc-dark-radio-pill">
                      <input
                        type="radio"
                        name={`cc-intro-aud-${selectedMode}`}
                        value="original"
                        checked={layers.intro_audio === 'original'}
                        onChange={() => onUpdateModeOverrides?.({ intro_audio: 'original' })}
                      />
                      Tiếng gốc
                    </label>
                  </div>
                </fieldset>

                <fieldset className="cc-dark-fieldset">
                  <legend>Âm thanh thân video (4–16s)</legend>
                  <div className="cc-dark-radios">
                    <label className="cc-dark-radio-pill">
                      <input
                        type="radio"
                        name={`cc-body-aud-${selectedMode}`}
                        value="voice_ai"
                        checked={layers.body_audio === 'voice_ai'}
                        onChange={() => onUpdateModeOverrides?.({ body_audio: 'voice_ai' })}
                      />
                      Voice AI
                    </label>
                    <label className="cc-dark-radio-pill">
                      <input
                        type="radio"
                        name={`cc-body-aud-${selectedMode}`}
                        value="original"
                        checked={layers.body_audio === 'original'}
                        onChange={() => onUpdateModeOverrides?.({ body_audio: 'original' })}
                      />
                      Tiếng gốc
                    </label>
                  </div>
                </fieldset>

                <label className="cc-dark-toggle" htmlFor="cc-sw-bgm">
                  <span>
                    <span className="cc-dark-toggle__label">Nhạc nền BGM Ducking</span>
                    <span className="cc-dark-toggle__hint">Tự nhỏ nhạc xuống -22 LUFS khi nói</span>
                  </span>
                  <input
                    id="cc-sw-bgm"
                    type="checkbox"
                    role="switch"
                    className="cc-dark-switch"
                    checked={layers.bgm_enabled}
                    onChange={(e) => onUpdateModeOverrides?.({ bgm_enabled: e.target.checked })}
                  />
                </label>

                <div className="cc-dark-speed">
                  <div className="cc-dark-speed__top">
                    <label htmlFor="cc-voice-speed">Tốc độ giọng đọc AI</label>
                    <span className="cc-dark-speed__val">{layers.voice_speed.toFixed(2)}x</span>
                  </div>
                  <input
                    id="cc-voice-speed"
                    type="range"
                    className="cc-scrub-slider"
                    min={0.85}
                    max={1.25}
                    step={0.01}
                    value={layers.voice_speed}
                    style={{
                      ['--cc-progress' as any]: `${((layers.voice_speed - 0.85) / 0.4) * 100}%`,
                    }}
                    onChange={(e) =>
                      onUpdateModeOverrides?.({ voice_speed: Number(e.target.value) })
                    }
                  />
                </div>
              </>
            )}
          </div>

          {canEdit && (
            <div className="cc-inspector-footer">
              {onResetActiveMode &&
                (activeSpec.isCustomized ||
                  (activeSpec.isCustom &&
                    Object.keys(activeCustomRecord?.overrides || {}).length > 0)) && (
                  <button
                    type="button"
                    className="cc-ghost-btn"
                    onClick={onResetActiveMode}
                  >
                    <RotateCcw size={12} /> Khôi phục mặc định
                  </button>
                )}
              {activeSpec.isCustom && onDeleteCustomMode && (
                <button
                  type="button"
                  className="cc-ghost-btn"
                  style={{ borderColor: 'rgba(248,113,113,0.45)', color: '#fca5a5' }}
                  onClick={() => onDeleteCustomMode(activeSpec.id)}
                >
                  <Trash2 size={12} /> Xóa dạng này
                </button>
              )}
            </div>
          )}
        </aside>
      </div>

      {/* ══════════ LOWER DECK: CAPCUT MULTI-TRACK TIMELINE ══════════ */}
      <section className="cc-timeline-deck" aria-label="Timeline nhiều lớp kiểu CapCut">
        <div className="cc-tl-toolbar">
          <div className="cc-tl-toolbar-left">
            <strong style={{ color: '#e2e8f0' }}>🎞️ Timeline FFmpeg (7 Track)</strong>
            <span>Kéo thước thời gian hoặc bấm vào từng block để xem trước ngay tại mốc đó</span>
          </div>
          <div className="cc-tl-zoom">
            <button
              type="button"
              className="cc-icon-btn"
              style={{ width: 24, height: 24 }}
              aria-label="Thu nhỏ timeline"
              onClick={() => setTimelineZoom((z) => Math.max(100, z - 25))}
            >
              <ZoomOut size={12} />
            </button>
            <span style={{ fontFamily: 'monospace', minWidth: 38, textAlign: 'center' }}>
              {timelineZoom}%
            </span>
            <button
              type="button"
              className="cc-icon-btn"
              style={{ width: 24, height: 24 }}
              aria-label="Phóng to timeline"
              onClick={() => setTimelineZoom((z) => Math.min(175, z + 25))}
            >
              <ZoomIn size={12} />
            </button>
          </div>
        </div>

        <div className="cc-tl-scroll">
          <div
            className="cc-tl-grid"
            style={{ width: `${timelineZoom}%` }}
          >
            {/* LEFT TRACK HEADERS WITH LIVE EYE TOGGLES */}
            <div className="cc-tl-headers">
              <div className="cc-tl-corner">Track / Lớp</div>

              {/* Track 1: Subtitles */}
              <div className={`cc-tl-track-head ${!layers.body_subtitle_enabled ? 'cc-tl-track-head--off' : ''}`}>
                <span className="cc-tl-track-name">
                  <Type size={13} color="#c4b5fd" /> T2 Phụ đề ASS
                </span>
                {canEdit && (
                  <button
                    type="button"
                    className={`cc-eye-btn ${!layers.body_subtitle_enabled ? 'cc-eye-btn--off' : ''}`}
                    title="Bật/tắt track Phụ đề Karaoke"
                    aria-label="Bật tắt phụ đề"
                    onClick={() =>
                      onUpdateModeOverrides?.({ body_subtitle_enabled: !layers.body_subtitle_enabled })
                    }
                  >
                    {layers.body_subtitle_enabled ? <Eye size={13} /> : <EyeOff size={13} />}
                  </button>
                )}
              </div>

              {/* Track 2: Titles */}
              <div
                className={`cc-tl-track-head ${
                  !layers.intro_title_enabled && !layers.body_title_enabled
                    ? 'cc-tl-track-head--off'
                    : ''
                }`}
              >
                <span className="cc-tl-track-name">
                  <Type size={13} color="#fbbf24" /> T1 Tiêu đề
                </span>
                {canEdit && (
                  <button
                    type="button"
                    className={`cc-eye-btn ${
                      !layers.intro_title_enabled && !layers.body_title_enabled
                        ? 'cc-eye-btn--off'
                        : ''
                    }`}
                    title="Bật/tắt Tiêu đề Intro"
                    aria-label="Bật tắt tiêu đề Intro"
                    onClick={() =>
                      onUpdateModeOverrides?.({ intro_title_enabled: !layers.intro_title_enabled })
                    }
                  >
                    {layers.intro_title_enabled || layers.body_title_enabled ? (
                      <Eye size={13} />
                    ) : (
                      <EyeOff size={13} />
                    )}
                  </button>
                )}
              </div>

              {/* Track 3: Frame Overlay */}
              <div
                className={`cc-tl-track-head ${
                  !layers.intro_frame_enabled && !layers.body_frame_enabled
                    ? 'cc-tl-track-head--off'
                    : ''
                }`}
              >
                <span className="cc-tl-track-name">
                  <Layers size={13} color="#60a5fa" /> V3 Frame kênh
                </span>
                {canEdit && (
                  <button
                    type="button"
                    className={`cc-eye-btn ${!layers.body_frame_enabled ? 'cc-eye-btn--off' : ''}`}
                    title="Bật/tắt Frame Content phần thân"
                    aria-label="Bật tắt Frame Content"
                    onClick={() =>
                      onUpdateModeOverrides?.({ body_frame_enabled: !layers.body_frame_enabled })
                    }
                  >
                    {layers.body_frame_enabled ? <Eye size={13} /> : <EyeOff size={13} />}
                  </button>
                )}
              </div>

              {/* Track 4: Logo & Delogo */}
              <div
                className={`cc-tl-track-head ${
                  !layers.body_logo_enabled && !layers.delogo_enabled ? 'cc-tl-track-head--off' : ''
                }`}
              >
                <span className="cc-tl-track-name">
                  <Sparkles size={13} color="#5eead4" /> V2 Logo / Delogo
                </span>
                {canEdit && (
                  <button
                    type="button"
                    className={`cc-eye-btn ${!layers.delogo_enabled ? 'cc-eye-btn--off' : ''}`}
                    title="Bật/tắt xóa logo nguồn (Delogo)"
                    aria-label="Bật tắt xóa logo nguồn"
                    onClick={() =>
                      onUpdateModeOverrides?.({ delogo_enabled: !layers.delogo_enabled })
                    }
                  >
                    {layers.delogo_enabled ? <Eye size={13} /> : <EyeOff size={13} />}
                  </button>
                )}
              </div>

              {/* Track 5: Main Video / B-Roll */}
              <div className="cc-tl-track-head">
                <span className="cc-tl-track-name">
                  <Film size={13} color="#cbd5e1" /> V1 Video chính
                </span>
              </div>

              {/* Track 6: Voice / Audio */}
              <div className="cc-tl-track-head">
                <span className="cc-tl-track-name">
                  <Mic size={13} color="#38bdf8" /> A1 Giọng đọc
                </span>
              </div>

              {/* Track 7: BGM */}
              <div className={`cc-tl-track-head ${!layers.bgm_enabled ? 'cc-tl-track-head--off' : ''}`}>
                <span className="cc-tl-track-name">
                  <Music size={13} color="#c084fc" /> A2 Nhạc BGM
                </span>
                {canEdit && (
                  <button
                    type="button"
                    className={`cc-eye-btn ${!layers.bgm_enabled ? 'cc-eye-btn--off' : ''}`}
                    title="Bật/tắt Nhạc nền BGM"
                    aria-label="Bật tắt nhạc nền BGM"
                    onClick={() => onUpdateModeOverrides?.({ bgm_enabled: !layers.bgm_enabled })}
                  >
                    {layers.bgm_enabled ? <Eye size={13} /> : <EyeOff size={13} />}
                  </button>
                )}
              </div>
            </div>

            {/* RIGHT INTERACTIVE TIMELINE CANVAS + RULER + PLAYHEAD */}
            <div
              ref={tlCanvasRef}
              className="cc-tl-canvas"
              onPointerDown={handleTimelinePointerDown}
              onPointerMove={handleTimelinePointerMove}
              onPointerUp={handleTimelinePointerUp}
            >
              {/* RULER */}
              <div className="cc-tl-ruler">
                {[0, 2, 4, 6, 8, 10, 12, 14].map((sec) => (
                  <div
                    key={sec}
                    className={`cc-ruler-tick ${sec === INTRO_END ? 'cc-ruler-tick--cut' : ''}`}
                    style={{ left: `${(sec / TOTAL_DURATION) * 100}%` }}
                  >
                    {sec === INTRO_END ? '00:04 ⚡ Chuyển cảnh' : `00:${String(sec).padStart(2, '0')}`}
                  </div>
                ))}
              </div>

              {/* VERTICAL CUT GUIDE AT 4s */}
              <div className="cc-cut-guide" style={{ left: `${(INTRO_END / TOTAL_DURATION) * 100}%` }} />

              {/* DRAGGABLE PLAYHEAD NEEDLE */}
              <div className="cc-playhead" style={{ left: `${playheadPct}%` }}>
                <div className="cc-playhead-head" />
              </div>

              {/* LANE 1: T2 SUBTITLES */}
              <div className={`cc-tl-lane ${!layers.body_subtitle_enabled ? 'cc-tl-lane--off' : ''}`}>
                {layers.body_subtitle_enabled ? (
                  SAMPLE_SUBTITLE_PHRASES.map((phrase, idx) => (
                    <button
                      key={phrase.id}
                      type="button"
                      className={`cc-clip cc-clip--sub ${selectedClip === 'sub_body' ? 'selected' : ''}`}
                      style={{
                        left: `${(phrase.start / TOTAL_DURATION) * 100 + 0.3}%`,
                        width: `${((phrase.end - phrase.start) / TOTAL_DURATION) * 100 - 0.6}%`,
                      }}
                      onClick={() => handleClipClick('sub_body', phrase.start + 0.8, 'text')}
                    >
                      <span className="cc-clip__label">
                        💬 {phrase.words.slice(0, 3).join(' ')}…
                      </span>
                      <span className="cc-clip__tag">#{idx + 1}</span>
                    </button>
                  ))
                ) : (
                  <button
                    type="button"
                    className="cc-clip cc-clip--ghost"
                    style={{ left: '25.3%', width: '74%' }}
                    onClick={() => handleClipClick('sub_body', 6, 'text')}
                  >
                    <span className="cc-clip__label">Phụ đề ASS đang tắt (bấm 👁 bên trái để bật)</span>
                  </button>
                )}
              </div>

              {/* LANE 2: T1 TITLES */}
              <div className="cc-tl-lane">
                {layers.intro_title_enabled ? (
                  <button
                    type="button"
                    className={`cc-clip cc-clip--title ${selectedClip === 'title_intro' ? 'selected' : ''}`}
                    style={{ left: '0.4%', width: '24.2%' }}
                    onClick={() => handleClipClick('title_intro', 1.8, 'text')}
                  >
                    <span className="cc-clip__label">T Tiêu đề Intro</span>
                    <span className="cc-clip__tag">0–4s</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    className="cc-clip cc-clip--ghost"
                    style={{ left: '0.4%', width: '24.2%' }}
                    onClick={() => handleClipClick('title_intro', 1.8, 'text')}
                  >
                    <span className="cc-clip__label">Không tiêu đề Intro</span>
                  </button>
                )}

                {layers.body_title_enabled ? (
                  <button
                    type="button"
                    className={`cc-clip cc-clip--title ${selectedClip === 'title_body' ? 'selected' : ''}`}
                    style={{ left: '25.4%', width: '74%' }}
                    onClick={() => handleClipClick('title_body', 7.5, 'text')}
                  >
                    <span className="cc-clip__label">T Tiêu đề cố định trên Frame Content</span>
                    <span className="cc-clip__tag">4–16s</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    className="cc-clip cc-clip--ghost"
                    style={{ left: '25.4%', width: '74%' }}
                    onClick={() => handleClipClick('title_body', 7.5, 'text')}
                  >
                    <span className="cc-clip__label">Không chèn tiêu đề đè lên thân video</span>
                  </button>
                )}
              </div>

              {/* LANE 3: V3 FRAMES */}
              <div className="cc-tl-lane">
                {layers.intro_frame_enabled ? (
                  <button
                    type="button"
                    className={`cc-clip cc-clip--frame-intro ${selectedClip === 'frame_intro' ? 'selected' : ''}`}
                    style={{ left: '0.4%', width: '24.2%' }}
                    onClick={() => handleClipClick('frame_intro', 1.5, 'visual')}
                  >
                    <span className="cc-clip__label">🖼️ frame_intro.png</span>
                    <span className="cc-clip__tag">0–4s</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    className="cc-clip cc-clip--ghost"
                    style={{ left: '0.4%', width: '24.2%' }}
                    onClick={() => handleClipClick('frame_intro', 1.5, 'visual')}
                  >
                    <span className="cc-clip__label">Tắt Frame Intro</span>
                  </button>
                )}

                <div className="cc-transition-marker" style={{ left: '25%' }} />

                {layers.body_frame_enabled ? (
                  <button
                    type="button"
                    className={`cc-clip cc-clip--frame-body ${selectedClip === 'frame_body' ? 'selected' : ''}`}
                    style={{ left: '25.4%', width: '74%' }}
                    onClick={() => handleClipClick('frame_body', 8.0, 'visual')}
                  >
                    <span className="cc-clip__label">🖼️ frame_content.png (Khung phần nội dung)</span>
                    <span className="cc-clip__tag">4–16s</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    className="cc-clip cc-clip--ghost"
                    style={{ left: '25.4%', width: '74%' }}
                    onClick={() => handleClipClick('frame_body', 8.0, 'visual')}
                  >
                    <span className="cc-clip__label">✨ Tháo Frame → Hiển thị video gốc sạch Full màn hình</span>
                  </button>
                )}
              </div>

              {/* LANE 4: V2 LOGO & DELOGO */}
              <div className="cc-tl-lane">
                {layers.delogo_enabled && (
                  <button
                    type="button"
                    className={`cc-clip cc-clip--fx ${selectedClip === 'fx_delogo' ? 'selected' : ''}`}
                    style={{
                      left: '0.4%',
                      width: layers.body_logo_enabled ? '48.8%' : '99%',
                    }}
                    onClick={() => handleClipClick('fx_delogo', 5.5, 'visual')}
                  >
                    <span className="cc-clip__label">✂️ Delogo · Blur tự động logo nguồn góc trên-phải</span>
                    <span className="cc-clip__tag">0–16s</span>
                  </button>
                )}
                {layers.body_logo_enabled && (
                  <button
                    type="button"
                    className={`cc-clip cc-clip--fx ${selectedClip === 'fx_logo' ? 'selected' : ''}`}
                    style={{
                      left: layers.delogo_enabled ? '49.8%' : '0.4%',
                      width: layers.delogo_enabled ? '49.6%' : '99%',
                    }}
                    onClick={() => handleClipClick('fx_logo', 6.5, 'visual')}
                  >
                    <span className="cc-clip__label">🏷️ Logo thương hiệu kênh (logo.png)</span>
                    <span className="cc-clip__tag">Overlay</span>
                  </button>
                )}
                {!layers.delogo_enabled && !layers.body_logo_enabled && (
                  <button
                    type="button"
                    className="cc-clip cc-clip--ghost"
                    style={{ left: '0.4%', width: '99%' }}
                    onClick={() => handleClipClick('fx_delogo', 5.5, 'visual')}
                  >
                    <span className="cc-clip__label">Không gắn Logo rời & không bật Delogo</span>
                  </button>
                )}
              </div>

              {/* LANE 5: V1 MAIN VIDEO / B-ROLL BEATS */}
              <div className="cc-tl-lane">
                {activeSpec.body.visualType === 'broll_beats' ? (
                  BROLL_BEATS.map((beat) => (
                    <button
                      key={beat.id}
                      type="button"
                      className={`cc-clip cc-clip--broll ${selectedClip === 'video_main' ? 'selected' : ''}`}
                      style={{
                        left: `${(beat.start / TOTAL_DURATION) * 100 + 0.3}%`,
                        width: `${((beat.end - beat.start) / TOTAL_DURATION) * 100 - 0.6}%`,
                      }}
                      onClick={() => handleClipClick('video_main', beat.start + 1.0, 'visual')}
                    >
                      <span className="cc-clip__label">🎞️ {beat.label}</span>
                    </button>
                  ))
                ) : (
                  <>
                    <button
                      type="button"
                      className={`cc-clip cc-clip--video ${selectedClip === 'video_main' ? 'selected' : ''}`}
                      style={{ left: '0.4%', width: '24.2%' }}
                      onClick={() => handleClipClick('video_main', 2.0, 'visual')}
                    >
                      <span className="cc-clip__label">🎬 Video nguồn (Intro)</span>
                    </button>
                    <button
                      type="button"
                      className={`cc-clip cc-clip--video ${selectedClip === 'video_main' ? 'selected' : ''}`}
                      style={{ left: '25.4%', width: '74%' }}
                      onClick={() => handleClipClick('video_main', 9.0, 'visual')}
                    >
                      <span className="cc-clip__label">
                        🎬 Video nguồn 1080×1920 ({layers.body_frame_enabled ? 'lồng trong Frame' : 'sạch Full màn hình'})
                      </span>
                      <span className="cc-clip__tag">H.264 30fps</span>
                    </button>
                  </>
                )}
              </div>

              {/* LANE 6: A1 VOICE / ORIGINAL AUDIO */}
              <div className="cc-tl-lane">
                <button
                  type="button"
                  className={`cc-clip ${
                    layers.intro_audio === 'voice_ai' ? 'cc-clip--voice-ai' : 'cc-clip--audio-orig'
                  } ${selectedClip === 'voice_intro' ? 'selected' : ''}`}
                  style={{ left: '0.4%', width: '24.2%' }}
                  onClick={() => handleClipClick('voice_intro', 2.0, 'audio')}
                >
                  <WaveformSvg />
                  <span className="cc-clip__label">
                    {layers.intro_audio === 'voice_ai'
                      ? `🎙️ Voice Hook AI (${layers.voice_speed.toFixed(2)}x)`
                      : '🔊 Tiếng gốc'}
                  </span>
                </button>

                <button
                  type="button"
                  className={`cc-clip ${
                    layers.body_audio === 'voice_ai' ? 'cc-clip--voice-ai' : 'cc-clip--audio-orig'
                  } ${selectedClip === 'voice_body' ? 'selected' : ''}`}
                  style={{ left: '25.4%', width: '74%' }}
                  onClick={() => handleClipClick('voice_body', 8.5, 'audio')}
                >
                  <WaveformSvg />
                  <span className="cc-clip__label">
                    {layers.body_audio === 'voice_ai'
                      ? `🎙️ Voice Script AI đọc kịch bản mới (${layers.voice_speed.toFixed(2)}x)`
                      : '🔊 Giữ nguyên âm thanh gốc 100%'}
                  </span>
                  <span className="cc-clip__tag">-14 LUFS</span>
                </button>
              </div>

              {/* LANE 7: A2 BGM DUCKING */}
              <div className={`cc-tl-lane ${!layers.bgm_enabled ? 'cc-tl-lane--off' : ''}`}>
                {layers.bgm_enabled ? (
                  <button
                    type="button"
                    className={`cc-clip cc-clip--bgm ${selectedClip === 'bgm' ? 'selected' : ''}`}
                    style={{ left: '0.4%', width: '99%' }}
                    onClick={() => handleClipClick('bgm', 6.0, 'audio')}
                  >
                    <WaveformSvg ducked />
                    <span className="cc-clip__label">
                      🎵 Nhạc nền BGM (tự giảm âm -22 LUFS dưới giọng đọc
                      {activeSpec.body.visualType === 'broll_beats' ? ' + SFX chuyển beat' : ''})
                    </span>
                    <span className="cc-clip__tag">Auto-Duck</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    className="cc-clip cc-clip--ghost"
                    style={{ left: '0.4%', width: '99%' }}
                    onClick={() => handleClipClick('bgm', 6.0, 'audio')}
                  >
                    <span className="cc-clip__label">Nhạc nền BGM đang tắt (bấm 👁 bên trái để bật)</span>
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* NATIVE MODAL DIALOG: SPACIOUS 6-TOOL OVERVIEW & ASSIGNMENT MAP */}
      {layout === 'full' && channelId && editModeUsage && (
        <dialog
          ref={mapDialogRef}
          {...({ closedby: 'any' } as Record<string, string>)}
          className="cc-map-dialog"
          aria-labelledby="cc-map-dialog-title"
          onClose={() => {
            setAddingToolId(null);
            setAddError(null);
          }}
        >
          <div className="cc-map-dialog__head">
            <div>
              <h1 id="cc-map-dialog-title" className="cc-map-dialog__title">
                <LayoutGrid size={17} color="#00d2ff" />
                Toàn cảnh {editModeUsage.by_tool.length} Tool &amp; Gán dạng Edit — @{channelId}
              </h1>
              <p className="cc-map-dialog__sub">
                Dạng đang chọn: <strong>{activeSpec.shortName}</strong> · Bấm <strong>Gán</strong> cạnh từng nguồn, <strong>Gán cả Tool</strong>, hoặc <strong>+ Thêm</strong> để chọn nguồn có sẵn.
              </p>
            </div>
            <button
              type="button"
              className="cc-map-dialog__close"
              aria-label="Đóng bảng toàn cảnh 6 Tool"
              onClick={() => mapDialogRef.current?.close()}
            >
              <X size={16} /> Đóng
            </button>
          </div>

          <div className="cc-map-dialog__grid">
            {editModeUsage.by_tool.map((tool) => {
              const usesCurrent = tool.active_modes.includes(activeSpec.id);
              return (
                <div
                  key={tool.tool_id}
                  className={`cc-usage-tool-card ${usesCurrent ? 'cc-usage-tool-card--active' : ''}`}
                >
                  <div className="cc-usage-tool-card__head">
                    <span className="cc-usage-tool-card__title">
                      {renderToolIcon(tool.tool_id, 14)}
                      <span>{tool.tool_label}</span>
                    </span>
                    <span className="cc-usage-tool-card__count">
                      {tool.count > 0 ? `${tool.count} nguồn` : 'Chưa có'}
                    </span>
                  </div>
                  {renderToolContent(tool, 'modal')}
                </div>
              );
            })}
          </div>
        </dialog>
      )}
    </div>
  );
}
