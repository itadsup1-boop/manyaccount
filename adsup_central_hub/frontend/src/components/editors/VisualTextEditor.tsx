import { useState, useRef, useEffect, useCallback } from 'react';
import { Crosshair, ShieldAlert } from 'lucide-react';
import { CANVAS_W, CANVAS_H, REAL_W, SCALE, wrapCanvasLines, editorBtnStyle } from './canvasUtils';
import {
  AlignmentPicker,
  ColorSwatchControl,
  FontSizeControl,
  QuickVerticalPositionBar,
  StrokeControl,
} from './EditorControlWidgets';

interface VisualTextEditorProps {
  channelId: string;
  frameType: 'intro' | 'content'; // intro = frame_intro.png, content = frame_content.png
  config: {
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
    // Content subtitle config (separate)
    sub_margin_v?: number;
    sub_margin_l?: number;
    sub_margin_r?: number;
    sub_font_size?: number;
    sub_color?: string;
    sub_highlight_color?: string;
    sub_stroke?: number;
    sub_stroke_color?: string;
    sub_align?: 'left' | 'center' | 'right';
  };
  hasFrame: boolean;
  onConfigChange: (updates: Record<string, any>) => void;
  label: string;
}

export default function VisualTextEditor({
  channelId,
  frameType,
  config,
  hasFrame,
  onConfigChange,
  label,
}: VisualTextEditorProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const [frameImg, setFrameImg] = useState<HTMLImageElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [resizing, setResizing] = useState(false);
  const [dragOffset, setDragOffset] = useState({ x: 0, y: 0 });
  const [showSafeZone, setShowSafeZone] = useState(true);
  const [sampleText, setSampleText] = useState(
    frameType === 'intro' ? 'Tiêu đề bài báo mẫu nhiều dòng để căn chỉnh đẹp' : 'Phụ đề nội dung mẫu hiển thị ở đây',
  );

  const safeTextW = Math.max(0.25, Math.min(0.98, Number(config.text_w) || 0.7));
  const safeTextY1 = Math.max(0, Math.min(0.92, Number(config.text_y1) || 0.73));
  const safeTextY2 = Math.max(safeTextY1 + 0.06, Math.min(0.98, Number(config.text_y2) || safeTextY1 + 0.14));
  const safeTextSize = Math.max(16, Math.min(140, Number(config.text_size) || 45));
  const safeSubSize = Math.max(16, Math.min(140, Number(config.sub_font_size) || 70));
  const safeStroke = Math.max(0, Math.min(12, Number(config.text_stroke ?? 0)));
  const safeStrokeColor = config.text_stroke_color || '#000000';
  const safeSubStroke = Math.max(0, Math.min(12, Number(config.sub_stroke ?? 4)));
  const safeSubStrokeColor = config.sub_stroke_color || '#000000';
  const safeAlign: 'left' | 'center' | 'right' =
    config.text_align === 'left' || config.text_align === 'right' ? config.text_align : 'center';
  const safeSubAlign: 'left' | 'center' | 'right' =
    config.sub_align === 'left' || config.sub_align === 'right' ? config.sub_align : 'center';

  // Convert config to pixel positions on canvas
  const getBoxFromConfig = useCallback(() => {
    if (frameType === 'intro') {
      const w = safeTextW * CANVAS_W;
      const x = Math.max(0, Math.min(CANVAS_W - w, ((REAL_W - REAL_W * safeTextW) / 2 + (config.text_x || 0)) * SCALE));
      const y = safeTextY1 * CANVAS_H;
      const h = (safeTextY2 - safeTextY1) * CANVAS_H;
      return { x, y, w, h };
    } else {
      const marginV = config.sub_margin_v ?? 150;
      const marginL = Math.max(0, Math.min(600, config.sub_margin_l ?? 60));
      const marginR = Math.max(0, Math.min(600, config.sub_margin_r ?? 60));
      const fontSize = config.sub_font_size ?? 70;
      const textH = fontSize * 2.5 * SCALE;
      const realW = Math.max(240, REAL_W - marginL - marginR);
      const textW = realW * SCALE;
      const x = Math.min(CANVAS_W - textW, marginL * SCALE);
      const y = Math.max(0, CANVAS_H - marginV * SCALE - textH);
      return { x, y, w: textW, h: textH };
    }
  }, [config.sub_font_size, config.sub_margin_l, config.sub_margin_r, config.sub_margin_v, config.text_x, frameType, safeTextW, safeTextY1, safeTextY2]);

  const [box, setBox] = useState(getBoxFromConfig);

  useEffect(() => {
    setBox(getBoxFromConfig());
  }, [getBoxFromConfig]);

  // Load frame image
  useEffect(() => {
    if (!channelId || channelId === '-- Chọn kênh --') {
      setFrameImg(null);
      return;
    }
    const imgName = frameType === 'intro' ? 'frame_intro.png' : 'frame_content.png';
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => setFrameImg(img);
    img.onerror = () => setFrameImg(null);
    img.src = `/api/article/channel-image/${channelId}/${imgName}?t=${Date.now()}`;
  }, [channelId, frameType]);

  // Draw canvas with multi-line wrapping & safe-zone
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.fillStyle = '#1a1a2e';
    ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);

    // Grid lines
    ctx.strokeStyle = 'rgba(255,255,255,0.05)';
    ctx.lineWidth = 1;
    for (let i = 0; i < CANVAS_H; i += CANVAS_H / 10) {
      ctx.beginPath();
      ctx.moveTo(0, i);
      ctx.lineTo(CANVAS_W, i);
      ctx.stroke();
    }
    for (let i = 0; i < CANVAS_W; i += CANVAS_W / 6) {
      ctx.beginPath();
      ctx.moveTo(i, 0);
      ctx.lineTo(i, CANVAS_H);
      ctx.stroke();
    }

    // Frame image
    if (frameImg) {
      ctx.drawImage(frameImg, 0, 0, CANVAS_W, CANVAS_H);
    }

    // Safe-Zone TikTok danger overlay
    if (showSafeZone) {
      ctx.fillStyle = 'rgba(239, 68, 68, 0.16)';
      ctx.fillRect(CANVAS_W * 0.86, CANVAS_H * 0.42, CANVAS_W * 0.14, CANVAS_H * 0.44);
      ctx.fillRect(0, CANVAS_H * 0.87, CANVAS_W, CANVAS_H * 0.13);
      ctx.strokeStyle = 'rgba(248, 113, 113, 0.65)';
      ctx.setLineDash([4, 3]);
      ctx.strokeRect(CANVAS_W * 0.86, CANVAS_H * 0.42, CANVAS_W * 0.14, CANVAS_H * 0.44);
      ctx.beginPath();
      ctx.moveTo(0, CANVAS_H * 0.87);
      ctx.lineTo(CANVAS_W, CANVAS_H * 0.87);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    const b = box;

    // Center vertical snap guide
    const boxCenterX = b.x + b.w / 2;
    const isCentered = Math.abs(boxCenterX - CANVAS_W / 2) <= 3;
    if (dragging || isCentered) {
      ctx.strokeStyle = isCentered ? '#22c55e' : 'rgba(255,255,255,0.35)';
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(CANVAS_W / 2, 0);
      ctx.lineTo(CANVAS_W / 2, CANVAS_H);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // Box fill & border
    ctx.fillStyle = dragging || resizing ? 'rgba(59, 130, 246, 0.25)' : 'rgba(59, 130, 246, 0.14)';
    ctx.fillRect(b.x, b.y, b.w, b.h);
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 2;
    ctx.setLineDash(dragging || resizing ? [] : [5, 3]);
    ctx.strokeRect(b.x, b.y, b.w, b.h);
    ctx.setLineDash([]);

    // Real multi-line wrapped text preview
    const fontSize =
      frameType === 'intro'
        ? Math.max(7, safeTextSize * SCALE)
        : Math.max(7, safeSubSize * SCALE);
    const textColor =
      frameType === 'intro' ? config.text_color || '#ffffff' : config.sub_color || '#00FFFF';
    const stroke = frameType === 'intro' ? safeStroke : safeSubStroke;
    const strokeCol = frameType === 'intro' ? safeStrokeColor : safeSubStrokeColor;
    const align = frameType === 'intro' ? safeAlign : safeSubAlign;

    ctx.font = `bold ${fontSize}px sans-serif`;
    ctx.fillStyle = textColor;
    ctx.textAlign = align;
    ctx.textBaseline = 'top';

    const padX = 6;
    const lines = wrapCanvasLines(ctx, sampleText || 'Tiêu đề mẫu', Math.max(20, b.w - padX * 2));
    const lineHeight = fontSize * 1.25;
    const totalTextH = lines.length * lineHeight;
    const startY = b.y + Math.max(2, (b.h - totalTextH) / 2);
    const drawX =
      align === 'left' ? b.x + padX : align === 'right' ? b.x + b.w - padX : b.x + b.w / 2;

    for (let i = 0; i < lines.length; i++) {
      const ly = startY + i * lineHeight;
      if (stroke > 0) {
        ctx.strokeStyle = strokeCol;
        ctx.lineWidth = Math.max(1, stroke * SCALE * 1.6);
        ctx.lineJoin = 'round';
        ctx.strokeText(lines[i], drawX, ly);
      }
      ctx.fillText(lines[i], drawX, ly);
    }

    // Resize handle (bottom-right)
    const handleSize = 12;
    ctx.fillStyle = '#facc15';
    ctx.fillRect(b.x + b.w - handleSize, b.y + b.h - handleSize, handleSize, handleSize);
    ctx.strokeStyle = '#854d0e';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(b.x + b.w - handleSize, b.y + b.h - handleSize, handleSize, handleSize);
  }, [box, frameImg, config, frameType, showSafeZone, dragging, resizing, sampleText, safeTextSize, safeSubSize, safeStroke, safeStrokeColor, safeSubStroke, safeSubStrokeColor, safeAlign, safeSubAlign]);

  const getCanvasPos = (e: React.MouseEvent) => {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    return {
      x: (e.clientX - rect.left) * (CANVAS_W / rect.width),
      y: (e.clientY - rect.top) * (CANVAS_H / rect.height),
    };
  };

  const isInResizeHandle = (mx: number, my: number) =>
    mx >= box.x + box.w - 16 && mx <= box.x + box.w + 4 && my >= box.y + box.h - 16 && my <= box.y + box.h + 4;

  const isInBox = (mx: number, my: number) =>
    mx >= box.x && mx <= box.x + box.w && my >= box.y && my <= box.y + box.h;

  const handleMouseDown = (e: React.MouseEvent) => {
    const pos = getCanvasPos(e);
    if (isInResizeHandle(pos.x, pos.y)) {
      setResizing(true);
    } else if (isInBox(pos.x, pos.y)) {
      setDragging(true);
      setDragOffset({ x: pos.x - box.x, y: pos.y - box.y });
    }
  };

  const handleMouseMove = (e: React.MouseEvent) => {
    const pos = getCanvasPos(e);
    const canvas = canvasRef.current;
    if (canvas) {
      if (isInResizeHandle(pos.x, pos.y)) canvas.style.cursor = 'nwse-resize';
      else if (isInBox(pos.x, pos.y)) canvas.style.cursor = 'move';
      else canvas.style.cursor = 'default';
    }

    if (dragging) {
      let newX = Math.max(0, Math.min(pos.x - dragOffset.x, CANVAS_W - box.w));
      const centeredX = (CANVAS_W - box.w) / 2;
      if (Math.abs(newX - centeredX) <= 4) newX = centeredX;
      const newY = Math.max(0, Math.min(pos.y - dragOffset.y, CANVAS_H - box.h));
      setBox((prev) => ({ ...prev, x: newX, y: newY }));
    } else if (resizing) {
      const newW = Math.max(CANVAS_W * 0.25, Math.min(pos.x - box.x, CANVAS_W - box.x));
      const newH = Math.max(24, Math.min(pos.y - box.y, CANVAS_H - box.y));
      setBox((prev) => ({ ...prev, w: newW, h: newH }));
    }
  };

  const handleMouseUp = () => {
    if (dragging || resizing) {
      if (frameType === 'intro') {
        const text_w = parseFloat((box.w / CANVAS_W).toFixed(4));
        const text_y1 = parseFloat((box.y / CANVAS_H).toFixed(4));
        const text_y2 = parseFloat(((box.y + box.h) / CANVAS_H).toFixed(4));
        const center_x = box.x + box.w / 2;
        const text_x = Math.round((center_x - CANVAS_W / 2) / SCALE);
        onConfigChange({ text_w, text_y1, text_y2, text_x, text_position_mode: 'manual' });
      } else {
        const marginV = Math.round((CANVAS_H - box.y - box.h) / SCALE);
        const marginL = Math.max(0, Math.round(box.x / SCALE));
        const marginR = Math.max(0, Math.round((CANVAS_W - box.x - box.w) / SCALE));
        onConfigChange({
          sub_margin_v: Math.max(0, marginV),
          sub_margin_l: marginL,
          sub_margin_r: marginR,
          text_position_mode: 'manual',
        });
      }
    }
    setDragging(false);
    setResizing(false);
  };

  const setQuickY = (y1: number) => {
    const heightRatio = Math.max(0.1, safeTextY2 - safeTextY1);
    const nextY1 = Number(y1.toFixed(4));
    const nextY2 = Number(Math.min(0.98, nextY1 + heightRatio).toFixed(4));
    onConfigChange({ text_y1: nextY1, text_y2: nextY2, text_position_mode: 'manual' });
  };

  return (
    <div className="visual-editor-card">
      <div className="visual-editor-header">
        <h4>{label}</h4>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <button
            type="button"
            onClick={() => setShowSafeZone((v) => !v)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '4px',
              padding: '3px 8px',
              borderRadius: '6px',
              fontSize: '11px',
              fontWeight: 600,
              border: '1px solid #cbd5e1',
              background: showSafeZone ? '#fef2f2' : '#ffffff',
              color: showSafeZone ? '#b91c1c' : '#475569',
              cursor: 'pointer',
            }}
          >
            <ShieldAlert size={12} /> Safe-Zone
          </button>
          <span className={`status-badge ${hasFrame ? 'active' : 'inactive'}`}>
            {hasFrame ? '✅ Có Frame' : '❌ Chưa có'}
          </span>
        </div>
      </div>

      <div className="visual-editor-body">
        {/* Canvas */}
        <div className="canvas-wrapper" ref={containerRef}>
          <canvas
            ref={canvasRef}
            width={CANVAS_W}
            height={CANVAS_H}
            onMouseDown={handleMouseDown}
            onMouseMove={handleMouseMove}
            onMouseUp={handleMouseUp}
            onMouseLeave={handleMouseUp}
          />
          {!channelId || channelId === '-- Chọn kênh --' ? (
            <div className="canvas-overlay">
              <p>👆 Vui lòng chọn kênh</p>
            </div>
          ) : !frameImg ? (
            <div
              style={{
                position: 'absolute',
                top: 8,
                left: 8,
                right: 8,
                padding: '4px 8px',
                borderRadius: '8px',
                background: 'rgba(15, 23, 42, 0.78)',
                border: '1px dashed rgba(148, 163, 184, 0.55)',
                color: '#cbd5e1',
                fontSize: '11px',
                fontWeight: 600,
                textAlign: 'center',
                pointerEvents: 'none',
              }}
            >
              Chưa có {frameType === 'intro' ? 'frame_intro.png' : 'frame_content.png'} — vẫn kéo thả chữ trực tiếp bình thường
            </div>
          ) : null}
        </div>

        {/* Full Pro Controls */}
        <div className="editor-controls">
          <div className="control-group">
            <label>Chữ thử nghiệm (xem xuống dòng)</label>
            <input
              type="text"
              className="form-input compact"
              value={sampleText}
              onChange={(e) => setSampleText(e.target.value)}
            />
          </div>

          {frameType === 'intro' ? (
            <>
              <QuickVerticalPositionBar
                xOffset={config.text_x || 0}
                y1={safeTextY1}
                onCenterX={() => onConfigChange({ text_x: 0, text_position_mode: 'manual' })}
                onSetY={setQuickY}
              />

              {/* Y, X, Width sliders */}
              <div className="control-group">
                <label>Vị trí dọc Y ({Math.round(safeTextY1 * 100)}%)</label>
                <div className="slider-row">
                  <input
                    type="range"
                    min="0"
                    max="90"
                    value={Math.round(safeTextY1 * 100)}
                    onChange={(e) => setQuickY(Number(e.target.value) / 100)}
                  />
                  <span className="slider-value">{Math.round(safeTextY1 * 1920)}px</span>
                </div>
              </div>

              <div className="control-group">
                <label>Lệch ngang X & Rộng khung</label>
                <div className="slider-row">
                  <input
                    type="range"
                    min="-350"
                    max="350"
                    step="2"
                    value={Math.round(config.text_x || 0)}
                    onChange={(e) => onConfigChange({ text_x: parseInt(e.target.value, 10), text_position_mode: 'manual' })}
                  />
                  <span className="slider-value">{Math.round(config.text_x || 0)}px</span>
                </div>
                <div className="slider-row" style={{ marginTop: '4px' }}>
                  <input
                    type="range"
                    min="25"
                    max="98"
                    value={Math.round(safeTextW * 100)}
                    onChange={(e) => onConfigChange({ text_w: Number((parseInt(e.target.value, 10) / 100).toFixed(2)), text_position_mode: 'manual' })}
                  />
                  <span className="slider-value">{Math.round(safeTextW * 100)}%</span>
                </div>
              </div>

              <AlignmentPicker
                label="Căn lề chữ trong khung"
                value={safeAlign}
                onChange={(align) => onConfigChange({ text_align: align })}
              />
              <FontSizeControl
                label="Kích thước chữ (16–140px)"
                value={safeTextSize}
                fallback={45}
                onChange={(size) => onConfigChange({ text_size: size })}
              />
              <ColorSwatchControl
                label={`Màu chữ (${(config.text_color || '#ffffff').toUpperCase()})`}
                value={config.text_color || '#ffffff'}
                fallback="#ffffff"
                onChange={(hex) => onConfigChange({ text_color: hex })}
              />
              <StrokeControl
                label={`Viền chữ (${safeStroke}px) & Màu viền`}
                strokeWidth={safeStroke}
                strokeColor={safeStrokeColor}
                onStrokeWidthChange={(w) => onConfigChange({ text_stroke: w })}
                onStrokeColorChange={(hex) => onConfigChange({ text_stroke_color: hex })}
              />

              <div className="control-group">
                <label>Font</label>
                <input
                  type="text"
                  className="form-input compact"
                  value={config.text_font || 'RobotoCondensed-Bold.ttf'}
                  onChange={(e) => onConfigChange({ text_font: e.target.value })}
                />
              </div>
            </>
          ) : (
            <>
              <div className="control-group">
                <label>Căn nhanh chiều ngang phụ đề</label>
                <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    onClick={() => {
                      const ml = config.sub_margin_l ?? 60;
                      const mr = config.sub_margin_r ?? 60;
                      const avg = Math.round((ml + mr) / 2);
                      onConfigChange({ sub_margin_l: avg, sub_margin_r: avg, text_position_mode: 'manual' });
                    }}
                    style={editorBtnStyle(Math.abs((config.sub_margin_l ?? 60) - (config.sub_margin_r ?? 60)) <= 6)}
                  >
                    <Crosshair size={11} /> Giữa ngang
                  </button>
                  <button
                    type="button"
                    onClick={() => onConfigChange({ sub_margin_l: 60, sub_margin_r: 165, text_position_mode: 'manual' })}
                    style={editorBtnStyle((config.sub_margin_r ?? 60) >= 150)}
                  >
                    Né nút TikTok phải
                  </button>
                  <button
                    type="button"
                    onClick={() => onConfigChange({ sub_margin_l: 60, sub_margin_r: 60, text_position_mode: 'manual' })}
                    style={editorBtnStyle((config.sub_margin_l ?? 60) === 60 && (config.sub_margin_r ?? 60) === 60)}
                  >
                    Full 90%
                  </button>
                </div>
              </div>

              <div className="control-group">
                <label>Lề trái phụ đề ({config.sub_margin_l ?? 60}px)</label>
                <div className="slider-row">
                  <input
                    type="range"
                    min="0"
                    max="450"
                    step="5"
                    value={config.sub_margin_l ?? 60}
                    onChange={(e) => onConfigChange({ sub_margin_l: parseInt(e.target.value, 10), text_position_mode: 'manual' })}
                  />
                  <span className="slider-value">{config.sub_margin_l ?? 60}px</span>
                </div>
              </div>

              <div className="control-group">
                <label>Lề phải phụ đề ({config.sub_margin_r ?? 60}px) · Rộng còn {Math.max(240, 1080 - (config.sub_margin_l ?? 60) - (config.sub_margin_r ?? 60))}px</label>
                <div className="slider-row">
                  <input
                    type="range"
                    min="0"
                    max="450"
                    step="5"
                    value={config.sub_margin_r ?? 60}
                    onChange={(e) => onConfigChange({ sub_margin_r: parseInt(e.target.value, 10), text_position_mode: 'manual' })}
                  />
                  <span className="slider-value">{config.sub_margin_r ?? 60}px</span>
                </div>
              </div>

              <AlignmentPicker
                label="Căn lề chữ phụ đề"
                value={safeSubAlign}
                onChange={(align) => onConfigChange({ sub_align: align })}
              />
              <FontSizeControl
                label="Kích thước chữ phụ đề (16–140px)"
                value={safeSubSize}
                fallback={70}
                onChange={(size) => onConfigChange({ sub_font_size: size })}
              />
              <ColorSwatchControl
                label="Màu phụ đề"
                value={config.sub_color || '#00ffff'}
                fallback="#00ffff"
                onChange={(hex) => onConfigChange({ sub_color: hex })}
              />
              <ColorSwatchControl
                label="Màu từ khóa nổi bật (Highlight)"
                value={config.sub_highlight_color || '#ffd54a'}
                fallback="#ffd54a"
                onChange={(hex) => onConfigChange({ sub_highlight_color: hex })}
              />
              <StrokeControl
                label={`Viền phụ đề (${safeSubStroke}px) & Màu viền`}
                strokeWidth={safeSubStroke}
                strokeColor={safeSubStrokeColor}
                onStrokeWidthChange={(w) => onConfigChange({ sub_stroke: w })}
                onStrokeColorChange={(hex) => onConfigChange({ sub_stroke_color: hex })}
              />
              <div className="control-group">
                <label>Khoảng cách từ đáy (40–1550px)</label>
                <div className="slider-row">
                  <input
                    type="range"
                    min="40"
                    max="1550"
                    step="5"
                    value={config.sub_margin_v ?? 150}
                    onChange={(e) =>
                      onConfigChange({
                        sub_margin_v: parseInt(e.target.value, 10),
                        text_position_mode: 'manual',
                      })
                    }
                  />
                  <span className="slider-value">{config.sub_margin_v ?? 150}px</span>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
