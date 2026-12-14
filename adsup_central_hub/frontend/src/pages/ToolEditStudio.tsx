import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  AlertCircle,
  Layers,
  Plus,
  PlusCircle,
  Save,
  SlidersHorizontal,
  Info,
  Wand2,
  X,
} from 'lucide-react';
import { articleApi } from '../api/articleApi';
import { channelsApi } from '../api/channelsApi';
import { useAuth } from '../context/AuthContext';
import VisualTextEditor from '../components/editors/VisualTextEditor';
import TitlePositionEditor from '../components/editors/TitlePositionEditor';
import CapCutEditWorkbench, {
  type EditModeUsageData,
  type QuickAddSourceInput,
} from '../components/editors/CapCutEditWorkbench';
import '../components/editors/EditModePreviewStudio.css';
import {
  EDIT_MODES_CATALOG,
  TEXT_AND_SUB_OVERRIDE_KEYS,
  buildResolvedModeSpec,
  createCustomModeId,
  type BuiltinEditModeId,
  type CustomEditModeRecord,
  type EditModeId,
  type EditModeOverrides,
} from '../components/editors/editModesCatalog';
import { DEFAULT_ARTICLE_CONFIG, normalizeContentProfile, type ArticleConfig } from '../features/article/types';

interface StudioChannelConfig extends ArticleConfig {
  default_edit_mode?: EditModeId;
  text_y_content?: number;
  voice_speed?: number;
  edit_mode_overrides?: Record<string, EditModeOverrides>;
  custom_edit_modes?: CustomEditModeRecord[];
  tool_edit_modes?: Record<string, string>;
  source_edit_modes?: Record<string, string>;
}

const ACCENT_PRESETS = [
  '#2563eb',
  '#7c3aed',
  '#059669',
  '#dc2626',
  '#d97706',
  '#0891b2',
];

const EMPTY_OVERRIDES: Record<string, EditModeOverrides> = {};
const EMPTY_CUSTOM_MODES: CustomEditModeRecord[] = [];

export default function ToolEditStudio() {
  const { isAdmin, user } = useAuth();
  const canvasSectionRef = useRef<HTMLElement | null>(null);

  const [channels, setChannels] = useState<string[]>([]);
  const [loadingChannels, setLoadingChannels] = useState(true);
  const [selectedChannel, setSelectedChannel] = useState<string>('');
  const [config, setConfig] = useState<StudioChannelConfig>({
    ...DEFAULT_ARTICLE_CONFIG,
    default_edit_mode: 'full_ai_voiceover',
    text_y_content: 0,
    voice_speed: 1.03,
    edit_mode_overrides: {},
    custom_edit_modes: [],
  });
  const [selectedMode, setSelectedMode] = useState<EditModeId>('full_ai_voiceover');
  const [savedDefaultMode, setSavedDefaultMode] = useState<string>('full_ai_voiceover');
  const [loadingConfig, setLoadingConfig] = useState(false);
  const [editModeUsage, setEditModeUsage] = useState<EditModeUsageData | null>(null);
  const [applyingTargets, setApplyingTargets] = useState(false);
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [notice, setNotice] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  // Create Custom Edit Mode Form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [showFrameEditor, setShowFrameEditor] = useState(false);
  const [newModeName, setNewModeName] = useState('');
  const [newModeBase, setNewModeBase] = useState<BuiltinEditModeId>('full_ai_voiceover');
  const [newModeSummary, setNewModeSummary] = useState('');
  const [newModeAccent, setNewModeAccent] = useState('#7c3aed');

  const loadChannelConfig = useCallback(async (ch: string) => {
    if (!ch) return;
    setLoadingConfig(true);
    setNotice(null);
    try {
      const [data, usageData] = await Promise.all([
        articleApi.getConfig(ch),
        articleApi.getEditModeUsage(ch).catch(() => null),
      ]);
      const merged: StudioChannelConfig = {
        ...DEFAULT_ARTICLE_CONFIG,
        ...data,
        edit_mode_overrides:
          data?.edit_mode_overrides && typeof data.edit_mode_overrides === 'object'
            ? data.edit_mode_overrides
            : {},
        custom_edit_modes: Array.isArray(data?.custom_edit_modes) ? data.custom_edit_modes : [],
        content_profile: normalizeContentProfile(data?.content_profile),
      };
      setConfig(merged);
      setEditModeUsage(usageData);
      const savedMode = (merged.default_edit_mode || 'full_ai_voiceover') as EditModeId;
      setSelectedMode(savedMode);
      setSavedDefaultMode(savedMode);
      setDirty(false);
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không tải được cấu hình kênh.' });
    } finally {
      setLoadingConfig(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    setLoadingChannels(true);
    const owned = (user?.owned_channels || []).filter(Boolean);
    const adminDefaults = isAdmin ? ['Adsupnews'] : [];

    Promise.all([
      channelsApi.getRegistered().catch(() => ({ items: [] })),
      articleApi.getSources().catch(() => []),
    ])
      .then(([regData, artSources]) => {
        if (!active) return;
        const fromReg = (regData?.items || [])
          .map((it: any) => String(it?.channel_id || '').trim())
          .filter(Boolean);
        const fromArt = Array.isArray(artSources)
          ? artSources.map((it: any) => String(it?.id_tiktok || '').trim()).filter(Boolean)
          : [];
        const all = Array.from(new Set([...adminDefaults, ...owned, ...fromReg, ...fromArt]));
        setChannels(all);
        if (all.length > 0) {
          setSelectedChannel((prev) => (prev && all.includes(prev) ? prev : all[0]));
        } else {
          setSelectedChannel('');
        }
      })
      .finally(() => {
        if (active) setLoadingChannels(false);
      });

    return () => {
      active = false;
    };
  }, [isAdmin, user?.username, user?.owned_channels]);

  useEffect(() => {
    if (selectedChannel) {
      void loadChannelConfig(selectedChannel);
    }
  }, [selectedChannel, loadChannelConfig]);

  const modeOverridesMap = config.edit_mode_overrides ?? EMPTY_OVERRIDES;
  const customModes = config.custom_edit_modes ?? EMPTY_CUSTOM_MODES;

  const activeSpec = useMemo(
    () => buildResolvedModeSpec(selectedMode, modeOverridesMap, customModes),
    [selectedMode, modeOverridesMap, customModes],
  );

  const activeCustomRecord = useMemo(
    () => customModes.find((m) => m.id === selectedMode),
    [customModes, selectedMode],
  );

  const effectiveCanvasConfig: StudioChannelConfig = useMemo(
    () => ({
      ...config,
      ...(activeCustomRecord?.overrides || {}),
      ...(modeOverridesMap[selectedMode] || {}),
    }),
    [config, activeCustomRecord, modeOverridesMap, selectedMode],
  );

  const updateActiveModeOverrides = useCallback(
    (patch: Partial<EditModeOverrides>) => {
      setConfig((prev) => {
        const prevCustoms = prev.custom_edit_modes || [];
        const isCustom = prevCustoms.some((c) => c.id === selectedMode);
        if (isCustom) {
          return {
            ...prev,
            custom_edit_modes: prevCustoms.map((c) =>
              c.id === selectedMode
                ? { ...c, overrides: { ...(c.overrides || {}), ...patch } }
                : c,
            ),
          };
        }
        const prevMap = prev.edit_mode_overrides || {};
        return {
          ...prev,
          edit_mode_overrides: {
            ...prevMap,
            [selectedMode]: {
              ...(prevMap[selectedMode] || {}),
              ...patch,
            },
          },
        };
      });
      setDirty(true);
      setNotice(null);
    },
    [selectedMode],
  );

  const handleResetActiveMode = () => {
    setConfig((prev) => {
      const prevCustoms = prev.custom_edit_modes || [];
      const isCustom = prevCustoms.some((c) => c.id === selectedMode);
      if (isCustom) {
        return {
          ...prev,
          custom_edit_modes: prevCustoms.map((c) =>
            c.id === selectedMode ? { ...c, overrides: {} } : c,
          ),
        };
      }
      const nextMap = { ...(prev.edit_mode_overrides || {}) };
      delete nextMap[selectedMode];
      return { ...prev, edit_mode_overrides: nextMap };
    });
    setDirty(true);
    setNotice({
      type: 'ok',
      text: `Đã khôi phục thông số mặc định cho dạng "${activeSpec.shortName}". Bấm Lưu để áp dụng.`,
    });
  };

  const handleCreateCustomMode = (e: FormEvent) => {
    e.preventDefault();
    const cleanName = newModeName.trim();
    if (!cleanName) {
      setNotice({ type: 'err', text: 'Hãy nhập tên cho dạng Edit tùy biến mới.' });
      return;
    }
    const existingIds = [
      ...EDIT_MODES_CATALOG.map((m) => m.id),
      ...customModes.map((c) => c.id),
    ];
    const newId = createCustomModeId(cleanName, existingIds);
    const clonedOverrides = { ...(modeOverridesMap[newModeBase] || {}) };
    const newRecord: CustomEditModeRecord = {
      id: newId,
      name: cleanName,
      base_mode: newModeBase,
      summary: newModeSummary.trim(),
      accent_color: newModeAccent,
      overrides: clonedOverrides,
    };
    setConfig((prev) => ({
      ...prev,
      custom_edit_modes: [...(prev.custom_edit_modes || []), newRecord],
    }));
    setSelectedMode(newId);
    setShowCreateForm(false);
    setNewModeName('');
    setNewModeSummary('');
    setDirty(true);
    setNotice({
      type: 'ok',
      text: `Đã tạo dạng Edit tùy biến "${cleanName}". Hãy bật/tắt các track trên timeline rồi bấm Lưu cấu hình kênh.`,
    });
  };

  const handleDeleteCustomMode = (modeId: string) => {
    const target = customModes.find((c) => c.id === modeId);
    if (!target) return;
    setConfig((prev) => {
      const nextCustoms = (prev.custom_edit_modes || []).filter((c) => c.id !== modeId);
      const nextOverrides = { ...(prev.edit_mode_overrides || {}) };
      delete nextOverrides[modeId];
      const nextDefault =
        prev.default_edit_mode === modeId ? target.base_mode : prev.default_edit_mode;
      const nextToolModes = Object.fromEntries(
        Object.entries(prev.tool_edit_modes || {}).filter(([, val]) => val !== modeId),
      );
      const nextSourceModes = Object.fromEntries(
        Object.entries(prev.source_edit_modes || {}).filter(([, val]) => val !== modeId),
      );
      return {
        ...prev,
        custom_edit_modes: nextCustoms,
        edit_mode_overrides: nextOverrides,
        tool_edit_modes: nextToolModes,
        source_edit_modes: nextSourceModes,
        default_edit_mode: nextDefault,
      };
    });
    if (selectedMode === modeId) {
      setSelectedMode(target.base_mode);
    }
    if (savedDefaultMode === modeId) {
      setSavedDefaultMode(target.base_mode);
    }
    setDirty(true);
    setNotice({
      type: 'ok',
      text: `Đã xóa dạng tùy biến "${target.name}". Nhớ bấm Lưu để ghi vào kênh.`,
    });
  };

  const handleCanvasTypographyUpdate = (updates: Record<string, any>) => {
    const patch: Partial<EditModeOverrides> = {};
    for (const key of TEXT_AND_SUB_OVERRIDE_KEYS) {
      if (updates[key] !== undefined) {
        (patch as any)[key] = updates[key];
      }
    }
    if (Object.keys(patch).length > 0) {
      updateActiveModeOverrides(patch);
    }
  };

  const handleContentTitleChange = (updates: Record<string, number | string>) => {
    const patch: Partial<EditModeOverrides> = {
      ...(updates.yStart !== undefined ? { text_y_content: Number(updates.yStart) } : {}),
      ...(updates.boxWidth !== undefined ? { text_w: Number(updates.boxWidth) } : {}),
      ...(updates.xOffset !== undefined ? { text_x: Number(updates.xOffset) } : {}),
      ...(updates.fontSize !== undefined ? { text_size: Number(updates.fontSize) } : {}),
      ...(updates.color !== undefined ? { text_color: String(updates.color) } : {}),
      ...(updates.strokeWidth !== undefined ? { text_stroke: Number(updates.strokeWidth) } : {}),
      ...(updates.strokeColor !== undefined ? { text_stroke_color: String(updates.strokeColor) } : {}),
      ...(updates.textAlign !== undefined ? { text_align: updates.textAlign as 'left' | 'center' | 'right' } : {}),
      ...(updates.fontFilename !== undefined ? { text_font: String(updates.fontFilename) } : {}),
    };
    updateActiveModeOverrides(patch);
  };

  const persistConfig = async (setAsChannelDefault: boolean) => {
    if (!selectedChannel) return;
    setSaving(true);
    setNotice(null);
    try {
      const nextDefaultMode = setAsChannelDefault
        ? selectedMode
        : (savedDefaultMode || config.default_edit_mode || 'full_ai_voiceover');

      const defaultCustom = (config.custom_edit_modes || []).find((c) => c.id === nextDefaultMode);
      const defaultOverrides = {
        ...(defaultCustom?.overrides || {}),
        ...((config.edit_mode_overrides || {})[nextDefaultMode] || {}),
      };
      const flatFallbackPatch: Record<string, any> = {};
      for (const key of TEXT_AND_SUB_OVERRIDE_KEYS) {
        if (defaultOverrides[key] !== undefined) {
          flatFallbackPatch[key] = defaultOverrides[key];
        }
      }

      const payload: StudioChannelConfig = {
        ...config,
        ...flatFallbackPatch,
        default_edit_mode: nextDefaultMode,
      };
      const { ok, status, data } = await articleApi.saveConfig(selectedChannel, payload);
      if (!ok || data?.status !== 'success') {
        throw new Error(data?.detail || data?.error || `HTTP ${status}`);
      }
      setConfig(payload);
      setSavedDefaultMode(nextDefaultMode);
      setDirty(false);
      void articleApi.getEditModeUsage(selectedChannel).then((u) => setEditModeUsage(u)).catch(() => {});
      setNotice({
        type: 'ok',
        text: setAsChannelDefault
          ? `Đã lưu tất cả tùy biến & đặt "${activeSpec.shortName}" làm dạng Edit mặc định cho kênh ${selectedChannel}.`
          : `Đã lưu toàn bộ tùy biến riêng cho từng dạng Edit của kênh ${selectedChannel}.`,
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Lưu cấu hình thất bại.' });
    } finally {
      setSaving(false);
    }
  };

  const handleApplyModeToTargets = async (
    targets: Array<{ tool_id: string; source_id?: string }>,
    targetLabel: string,
  ) => {
    if (!selectedChannel || targets.length === 0) return;
    setApplyingTargets(true);
    setNotice(null);
    try {
      // Auto-save unsaved custom modes / overrides first so mode_id & latest settings exist on disk
      if (dirty) {
        const nextDefaultMode = savedDefaultMode || config.default_edit_mode || 'full_ai_voiceover';
        const savePayload: StudioChannelConfig = {
          ...config,
          default_edit_mode: nextDefaultMode,
        };
        const saveRes = await articleApi.saveConfig(selectedChannel, savePayload);
        if (!saveRes.ok || saveRes.data?.status !== 'success') {
          throw new Error(saveRes.data?.detail || saveRes.data?.error || `Lưu cấu hình lỗi HTTP ${saveRes.status}`);
        }
        setDirty(false);
      }

      const { ok, status, data } = await articleApi.applyEditMode(selectedChannel, selectedMode, targets);
      if (!ok || data?.status !== 'success') {
        throw new Error(data?.detail || `HTTP ${status}`);
      }
      if (data.usage) {
        setEditModeUsage(data.usage);
      }
      setConfig((prev) => ({
        ...prev,
        tool_edit_modes: data.tool_edit_modes ?? prev.tool_edit_modes,
        source_edit_modes: data.source_edit_modes ?? prev.source_edit_modes,
      }));
      setNotice({
        type: 'ok',
        text: `Đã áp dụng dạng "${activeSpec.shortName}" cho ${targetLabel} trên kênh @${selectedChannel}. Lần render tiếp theo sẽ chạy đúng dạng này!`,
      });
    } catch (err: any) {
      setNotice({ type: 'err', text: err?.message || 'Không áp dụng được dạng Edit cho nguồn.' });
    } finally {
      setApplyingTargets(false);
    }
  };

  const handleQuickAddSource = async (input: QuickAddSourceInput) => {
    if (!selectedChannel) return;
    setNotice(null);
    // Auto-save unsaved custom edit modes first if applying current mode
    if (dirty && input.apply_current_mode) {
      const nextDefaultMode = savedDefaultMode || config.default_edit_mode || 'full_ai_voiceover';
      const savePayload: StudioChannelConfig = {
        ...config,
        default_edit_mode: nextDefaultMode,
      };
      const saveRes = await articleApi.saveConfig(selectedChannel, savePayload);
      if (!saveRes.ok || saveRes.data?.status !== 'success') {
        throw new Error(saveRes.data?.detail || saveRes.data?.error || `Lưu cấu hình lỗi HTTP ${saveRes.status}`);
      }
      setDirty(false);
    }

    const { ok, status, data } = await articleApi.quickAddSource(selectedChannel, {
      tool_id: input.tool_id,
      url: input.url,
      name: input.name,
      portal_id: input.portal_id,
      mode_id: selectedMode,
      apply_current_mode: input.apply_current_mode,
    });
    if (!ok || data?.status !== 'success') {
      throw new Error(data?.detail || `HTTP ${status}`);
    }
    if (data.usage) {
      setEditModeUsage(data.usage);
    }
    setConfig((prev) => ({
      ...prev,
      tool_edit_modes: data.tool_edit_modes ?? prev.tool_edit_modes,
      source_edit_modes: data.source_edit_modes ?? prev.source_edit_modes,
    }));
    setNotice({
      type: 'ok',
      text: input.apply_current_mode
        ? `Đã thêm nguồn "${data.added_name}" vào kênh @${selectedChannel} & gán ngay dạng "${activeSpec.shortName}"!`
        : `Đã thêm nguồn "${data.added_name}" vào kênh @${selectedChannel}.`,
    });
  };

  const rawContentY = Number(effectiveCanvasConfig.text_y_content ?? 0);
  const contentY =
    Number.isFinite(rawContentY) && rawContentY > 0
      ? Math.max(0, Math.min(0.92, rawContentY))
      : Math.min(0.92, (Number(effectiveCanvasConfig.text_y1) || 0.73) + 220 / 1920);

  const layers = activeSpec.resolvedOverrides;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.7rem', padding: '0.15rem 0 0.5rem' }}>
      {/* UNIFIED COMPACT STUDIO COMMAND BAR (REPLACES BULKY 2-TIER HEADER) */}
      <header className="cc-studio-cmdbar" aria-label="Thanh điều khiển Studio Dạng Edit">
        <div className="cc-studio-cmdbar__left">
          <div className="cc-studio-brand">
            <span className="cc-studio-brand__icon">
              <Layers size={15} />
            </span>
            <h1 className="cc-studio-brand__title">Studio Dạng Edit</h1>
          </div>

          <div className="cc-studio-ch-wrap">
            <label htmlFor="studio-channel-select" className="cc-studio-ch-label">
              Kênh
            </label>
            <select
              id="studio-channel-select"
              className="cc-studio-ch-select"
              value={selectedChannel}
              disabled={loadingChannels || channels.length === 0}
              onChange={(e) => setSelectedChannel(e.target.value)}
            >
              {channels.length === 0 ? (
                <option value="">
                  {loadingChannels ? 'Đang tải...' : '-- Chưa có kênh --'}
                </option>
              ) : (
                channels.map((ch) => (
                  <option key={ch} value={ch}>
                    @{ch}
                  </option>
                ))
              )}
            </select>
          </div>
        </div>

        <div className="cc-studio-cmdbar__actions">
          <button
            type="button"
            className={`cc-cmd-btn cc-cmd-btn--save ${dirty ? 'is-dirty' : ''}`}
            disabled={!selectedChannel || saving || loadingConfig}
            onClick={() => void persistConfig(false)}
          >
            <Save size={14} />
            {saving ? 'Đang lưu...' : dirty ? 'Lưu thay đổi' : 'Lưu cấu hình'}
          </button>

          <button
            type="button"
            className={`cc-cmd-btn ${savedDefaultMode === selectedMode ? 'cc-cmd-btn--is-def' : 'cc-cmd-btn--default'}`}
            disabled={!selectedChannel || saving || loadingConfig}
            onClick={() => void persistConfig(true)}
          >
            <CheckCircle2 size={14} />
            {savedDefaultMode === selectedMode ? 'Đang là mặc định' : 'Đặt làm mặc định'}
          </button>

          <button
            type="button"
            className="cc-cmd-btn cc-cmd-btn--ghost"
            disabled={!selectedChannel}
            aria-expanded={showCreateForm}
            aria-controls="create-custom-mode-panel"
            onClick={() => setShowCreateForm((v) => !v)}
          >
            <Plus size={14} /> Tạo dạng mới
          </button>

          {!isAdmin && channels.length === 0 && !loadingChannels && (
            <Link
              to="/channels"
              className="cc-cmd-btn cc-cmd-btn--default"
              style={{ textDecoration: 'none' }}
            >
              <PlusCircle size={14} /> Đăng Ký Kênh
            </Link>
          )}
        </div>
      </header>

      {notice && (
        <div
          role={notice.type === 'err' ? 'alert' : 'status'}
          aria-live="polite"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            padding: '0.7rem 1rem',
            borderRadius: '12px',
            fontSize: '0.86rem',
            fontWeight: 600,
            background: notice.type === 'ok' ? '#ecfdf5' : '#fef2f2',
            border: `1px solid ${notice.type === 'ok' ? '#a7f3d0' : '#fecaca'}`,
            color: notice.type === 'ok' ? '#047857' : '#b91c1c',
          }}
        >
          {notice.type === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
          <span>{notice.text}</span>
        </div>
      )}

      {/* INLINE FORM: CREATE NEW CUSTOM EDIT MODE */}
      {showCreateForm && (
        <section
          id="create-custom-mode-panel"
          className="ems-create-panel"
          aria-labelledby="create-custom-mode-heading"
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
            <h3
              id="create-custom-mode-heading"
              style={{ margin: 0, fontSize: '0.96rem', fontWeight: 800, display: 'flex', alignItems: 'center', gap: '7px', color: '#0f172a' }}
            >
              <Wand2 size={17} color="#2563eb" />
              Tạo dạng Edit tùy biến mới cho kênh @{selectedChannel}
            </h3>
            <button
              type="button"
              className="btn btn-ghost"
              style={{ padding: '4px 8px' }}
              aria-label="Đóng biểu mẫu tạo dạng Edit"
              onClick={() => setShowCreateForm(false)}
            >
              <X size={16} />
            </button>
          </div>

          <form onSubmit={handleCreateCustomMode} aria-labelledby="create-custom-mode-heading">
            <div className="ems-create-grid">
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="new-mode-name">
                  Tên dạng Edit mới <span aria-hidden="true" style={{ color: '#dc2626' }}>*</span>
                </label>
                <input
                  id="new-mode-name"
                  name="mode_name"
                  type="text"
                  className="form-input"
                  required
                  maxLength={80}
                  placeholder="VD: Tin nóng + Thân sạch + Phụ đề Karaoke"
                  value={newModeName}
                  onChange={(e) => setNewModeName(e.target.value)}
                />
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="new-mode-base">
                  Nhân bản từ dạng gốc (Base Engine)
                </label>
                <select
                  id="new-mode-base"
                  name="base_mode"
                  className="form-select"
                  value={newModeBase}
                  onChange={(e) => setNewModeBase(e.target.value as BuiltinEditModeId)}
                >
                  {EDIT_MODES_CATALOG.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.shortName} ({m.code})
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="new-mode-summary">
                  Mô tả ngắn (không bắt buộc)
                </label>
                <input
                  id="new-mode-summary"
                  name="mode_summary"
                  type="text"
                  className="form-input"
                  maxLength={240}
                  placeholder="VD: Intro có frame + thân video full màn hình + chạy phụ đề vàng"
                  value={newModeSummary}
                  onChange={(e) => setNewModeSummary(e.target.value)}
                />
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <span className="form-label" style={{ display: 'block', marginBottom: '0.45rem' }}>
                  Màu thẻ nhận diện
                </span>
                <div className="ems-color-swatches" role="group" aria-label="Chọn màu thẻ nhận diện">
                  {ACCENT_PRESETS.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      className={`ems-color-swatch ${newModeAccent === hex ? 'active' : ''}`}
                      style={{ background: hex }}
                      aria-label={`Chọn màu ${hex}`}
                      aria-pressed={newModeAccent === hex}
                      onClick={() => setNewModeAccent(hex)}
                    />
                  ))}
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: '0.6rem', marginTop: '0.9rem' }}>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => setShowCreateForm(false)}
              >
                Hủy
              </button>
              <button type="submit" className="btn btn-primary">
                <Plus size={15} /> Tạo & Mở ngay trên Timeline
              </button>
            </div>
          </form>
        </section>
      )}

      {/* 1. CAPCUT 3-PANE DESKTOP WORKBENCH + INTERACTIVE 7-TRACK TIMELINE */}
      <CapCutEditWorkbench
        layout="full"
        selectedMode={selectedMode}
        onSelectMode={(next) => {
          setSelectedMode(next);
          setNotice(null);
        }}
        channelId={selectedChannel}
        config={config}
        modeOverrides={modeOverridesMap}
        customModes={customModes}
        savedDefaultMode={savedDefaultMode}
        editModeUsage={editModeUsage}
        onUpdateModeOverrides={updateActiveModeOverrides}
        onResetActiveMode={handleResetActiveMode}
        onDeleteCustomMode={selectedChannel ? handleDeleteCustomMode : undefined}
        onApplyModeToTargets={selectedChannel ? handleApplyModeToTargets : undefined}
        onQuickAddSource={selectedChannel ? handleQuickAddSource : undefined}
        applyingTargets={applyingTargets}
        onScrollToCanvasEditor={() => {
          setShowFrameEditor(true);
          window.setTimeout(() => {
            canvasSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }, 40);
        }}
      />

      {/* 2. COLLAPSIBLE PIXEL-ACCURATE REAL-FRAME TYPOGRAPHY EDITOR */}
      <section ref={canvasSectionRef} className="cc-frame-editor-drawer">
        <div className="cc-frame-editor-drawer__bar">
          <button
            type="button"
            className="cc-frame-editor-drawer__toggle"
            aria-expanded={showFrameEditor}
            onClick={() => setShowFrameEditor((v) => !v)}
          >
            <SlidersHorizontal size={15} color="#00d2ff" />
            <span>
              Căn chỉnh chi tiết trên ảnh Frame thật cho: <strong>{activeSpec.shortName}</strong>
            </span>
            <span className="cc-frame-editor-drawer__hint">
              (Kéo thả tiêu đề &amp; phụ đề trực tiếp trên file PNG 1080×1920)
            </span>
            {showFrameEditor ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          </button>

          {showFrameEditor && selectedChannel && (
            <button
              type="button"
              className="cc-cmd-btn cc-cmd-btn--save"
              disabled={saving || loadingConfig}
              onClick={() => void persistConfig(false)}
            >
              <Save size={14} /> {saving ? 'Đang lưu...' : 'Lưu cấu hình'}
            </button>
          )}
        </div>

        {showFrameEditor && (
          <div className="cc-frame-editor-drawer__body">
            {!selectedChannel ? (
              <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b', fontSize: '0.9rem' }}>
                Hãy chọn một kênh ở thanh phía trên (hoặc tạo kênh mới) để kéo thả căn chỉnh trực tiếp trên Frame của kênh.
              </div>
            ) : !activeSpec.editableLayers.introTitle &&
              !activeSpec.editableLayers.bodyTitle &&
              !activeSpec.editableLayers.bodySubtitle ? (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  padding: '1.25rem',
                  borderRadius: '12px',
                  background: '#f8fafc',
                  border: '1px dashed #cbd5e1',
                  color: '#475569',
              fontSize: '0.9rem',
            }}
          >
            <Info size={20} color="#475569" />
            <div>
              <strong>Dạng "{activeSpec.shortName}" hiện đang tắt cả Tiêu đề và Phụ đề.</strong> Muốn bật chữ hoặc phụ đề, hãy bấm biểu tượng con mắt 👁 trên track <em>T1 Tiêu đề</em> / <em>T2 Phụ đề ASS</em> ở Timeline CapCut phía trên.
            </div>
          </div>
        ) : (
          <div className="visual-editors-grid">
            {activeSpec.editableLayers.introTitle && (
              <VisualTextEditor
                channelId={selectedChannel}
                frameType="intro"
                config={effectiveCanvasConfig}
                hasFrame={layers.intro_frame_enabled && config.has_frame_intro}
                onConfigChange={handleCanvasTypographyUpdate}
                label={`🎬 Frame Intro (${activeSpec.shortName}) — Kéo thả căn Tiêu đề mở đầu`}
              />
            )}

            {activeSpec.editableLayers.bodyTitle && (
              <TitlePositionEditor
                channelId={selectedChannel}
                label={`📝 Frame Content (${activeSpec.shortName}) — Kéo thả căn Tiêu đề phần Thân`}
                frameUrl={
                  layers.body_frame_enabled
                    ? `/api/article/channel-image/${encodeURIComponent(selectedChannel)}/frame_content.png`
                    : ''
                }
                sampleText="Tiêu đề cố định hiển thị trên phần thân video"
                yStart={contentY}
                xOffset={Number(effectiveCanvasConfig.text_x ?? 0)}
                boxWidth={Number(effectiveCanvasConfig.text_w ?? 0.72)}
                fontSize={Number(effectiveCanvasConfig.text_size ?? 50)}
                color={String(effectiveCanvasConfig.text_color || '#ffffff')}
                strokeWidth={Number(effectiveCanvasConfig.text_stroke ?? 0)}
                strokeColor={String(effectiveCanvasConfig.text_stroke_color || '#000000')}
                textAlign={(effectiveCanvasConfig.text_align as 'left' | 'center' | 'right') || 'center'}
                fontFilename={String(effectiveCanvasConfig.text_font || 'RobotoCondensed-Bold.ttf')}
                onChange={handleContentTitleChange}
              />
            )}

            {activeSpec.editableLayers.bodySubtitle && (
              <VisualTextEditor
                channelId={selectedChannel}
                frameType="content"
                config={effectiveCanvasConfig}
                hasFrame={layers.body_frame_enabled && config.has_frame_content}
                onConfigChange={handleCanvasTypographyUpdate}
                label={`💬 Thân Video (${activeSpec.shortName}) — Kéo thả căn Phụ đề Karaoke / ASS`}
              />
            )}

            {activeSpec.editableLayers.introTitle &&
              !activeSpec.editableLayers.bodyTitle &&
              !activeSpec.editableLayers.bodySubtitle && (
                <div
                  style={{
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'center',
                    gap: '0.75rem',
                    padding: '1.5rem',
                    borderRadius: '14px',
                    background: '#f8fafc',
                    border: '1px dashed #cbd5e1',
                    color: '#334155',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 800, fontSize: '0.96rem' }}>
                    <Info size={18} color={activeSpec.accentColor} />
                    Phần Thân Video (4s → Hết) ở dạng "{activeSpec.shortName}"
                  </div>
                  <p style={{ margin: 0, fontSize: '0.86rem', lineHeight: 1.55, color: '#475569' }}>
                    {activeSpec.body.description}. Muốn thêm <strong>Tiêu đề thân</strong> hoặc{' '}
                    <strong>Phụ đề Karaoke/ASS</strong> cho dạng này, chỉ cần bấm biểu tượng mắt 👁 hoặc bật công tắc ở tab <em>Chữ &amp; Sub</em> trên thanh CapCut phía trên!
                  </p>
                </div>
              )}
          </div>
        )}
          </div>
        )}
      </section>
    </div>
  );
}
