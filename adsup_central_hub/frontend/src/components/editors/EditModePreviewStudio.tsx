import CapCutEditWorkbench from './CapCutEditWorkbench';
import type {
  CustomEditModeRecord,
  EditModeId,
  EditModeOverrides,
} from './editModesCatalog';
import './EditModePreviewStudio.css';

export interface PreviewVisualConfig {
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
  sub_margin_v?: number;
  sub_margin_l?: number;
  sub_margin_r?: number;
  sub_font_size?: number;
  sub_color?: string;
  sub_highlight_color?: string;
  sub_stroke?: number;
  sub_stroke_color?: string;
  sub_align?: 'left' | 'center' | 'right';
  has_frame_intro?: boolean;
  has_frame_content?: boolean;
  has_logo?: boolean;
}

interface EditModePreviewStudioProps {
  /** Currently selected edit mode ID (built-in or custom_*) */
  selectedMode: EditModeId;
  /** Callback when user clicks a different edit mode pill/card */
  onSelectMode: (modeId: EditModeId) => void;
  /** Channel ID whose real frame_intro.png / frame_content.png / logo.png will be previewed */
  channelId?: string;
  /** Live visual typography config to reflect on the 9:16 preview */
  config?: PreviewVisualConfig;
  /** Per-mode overrides map from channel config (`edit_mode_overrides`) */
  modeOverrides?: Record<string, EditModeOverrides>;
  /** User-created custom edit modes (`custom_edit_modes`) */
  customModes?: CustomEditModeRecord[];
  /** Optional custom frame URLs (e.g. from TikTok channel render_settings) */
  introFrameUrlOverride?: string;
  contentFrameUrlOverride?: string;
  /** Restrict shown modes (e.g. only Facebook or TikTok modes when embedded) */
  allowedModes?: EditModeId[];
  /** Retained for backwards compatibility */
  showCategoryFilter?: boolean;
  /** Compact embedded density inside tool tabs */
  compact?: boolean;
  /** Optional header action */
  headerAction?: React.ReactNode;
  /** Saved default edit mode ID for badge indication */
  savedDefaultMode?: string;
  /** Optional callback to open "+ Tạo dạng Edit tùy biến mới" form */
  onCreateCustomModeClick?: () => void;
  /** Optional callback to delete a custom edit mode */
  onDeleteCustomMode?: (modeId: string) => void;
}

export default function EditModePreviewStudio({
  selectedMode,
  onSelectMode,
  channelId = '',
  config = {},
  modeOverrides,
  customModes,
  introFrameUrlOverride,
  contentFrameUrlOverride,
  allowedModes,
  compact = true,
  headerAction,
  savedDefaultMode,
  onCreateCustomModeClick,
  onDeleteCustomMode,
}: EditModePreviewStudioProps) {
  return (
    <CapCutEditWorkbench
      layout={compact ? 'embedded' : 'full'}
      selectedMode={selectedMode}
      onSelectMode={onSelectMode}
      channelId={channelId}
      config={config}
      modeOverrides={modeOverrides}
      customModes={customModes}
      allowedModes={allowedModes}
      savedDefaultMode={savedDefaultMode}
      introFrameUrlOverride={introFrameUrlOverride}
      contentFrameUrlOverride={contentFrameUrlOverride}
      headerAction={headerAction}
      onCreateCustomModeClick={onCreateCustomModeClick}
      onDeleteCustomMode={onDeleteCustomMode}
    />
  );
}
