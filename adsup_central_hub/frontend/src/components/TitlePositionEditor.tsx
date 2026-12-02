import { useState, useRef, useEffect, useCallback } from 'react';
import type { ReactNode } from 'react';
import {
  AlignLeft,
  AlignCenter,
  AlignRight,
  Crosshair,
  ShieldAlert,
} from 'lucide-react';

interface TitlePositionEditorProps {
  channelId: string;
  label?: string;
  frameFilename?: string;
  frameUrl?: string;
  sampleText?: string;
  yStart: number;
  yEnd?: number;
  xOffset: number;
  boxWidth: number;
  fontSize: number;
  color?: string;
  strokeWidth?: number;
  strokeColor?: string;
  textAlign?: 'left' | 'center' | 'right';
  fontFilename?: string;
  extraHeaderAction?: ReactNode;
  onChange: (updates: Record<string, number | string>) => void;
}

// Canvas dimensions (exact 1:4 preview scale of 1080x1920 — identical to VisualTextEditor)
const CANVAS_W = 270;
const CANVAS_H = 480;
const REAL_W = 1080;
const REAL_H = 1920;
const SCALE = CANVAS_W / REAL_W;

const COLOR_PRESETS = ['#FFFFFF', '#FFD54A', '#00FFFF', '#FF3B30', '#22C55E', '#FF9500', '#000000'];
const STROKE_PRESETS = ['#000000', '#FFFFFF', '#B91C1C', '#1E3A8A'];

function wrapCanvasLines(ctx: CanvasRenderingContext2D, text: string, maxWidth: number): string[] {
  const words = text.split(/\s+/).filter(Boolean);
  if (!words.length) return [''];
  const lines: string[] = [];
  let current = words[0];
  for (let i = 1; i < words.length; i++) {
    const test = `${current} ${words[i]}`;
    if (ctx.measureText(test).width <= maxWidth) {
      current = test;
    } else {
      lines.push(current);
      current = words[i];
    }
  }
  lines.push(current);
  return lines;
}

export default function TitlePositionEditor({
  channelId,
  label = '🎬 Frame Title — Căn text Tiêu đề',
  frameFilename = '',
  frameUrl: customFrameUrl = '',
  sampleText = 'Tiêu đề mẫu nhiều dòng để căn chỉnh đẹp',
  yStart,
  yEnd,
  xOffset,
  boxWidth,
  fontSize,
  color = '#FFFFFF',
  strokeWidth = 0,
  strokeColor = '#000000',
  textAlign = 'center',
  fontFilename,
  extraHeaderAction,
  onChange,
}: TitlePositionEditorProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [frameImg, setFrameImg] = useState<HTMLImageElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [resizing, setResizing] = useState(false);
  const [dragOffset, setDragOffset] = useState({ x: 0, y: 0 });
  const [showSafeZone, setShowSafeZone] = useState(true);
  const [previewText, setPreviewText] = useState(sampleText);

  useEffect(() => {
    setPreviewText(sampleText);
  }, [sampleText]);

  const safeWidth = Math.max(0.25, Math.min(0.98, Number(boxWidth) || 0.75));
  const safeY1 = Math.max(0, Math.min(0.92, Number(yStart) || 0.7));
  const defaultHeightRatio = Math.max(0.14, Math.min(0.32, ((Number(fontSize) || 50) * 2.8) / REAL_H));
  const safeY2 =
    yEnd !== undefined && Number.isFinite(Number(yEnd)) && Number(yEnd) > safeY1 + 0.05
      ? Math.min(0.98, Number(yEnd))
      : Math.min(0.98, safeY1 + defaultHeightRatio);
  const safeXOffset = Number.isFinite(Number(xOffset)) ? Number(xOffset) : 0;
  const safeFontSize = Math.max(16, Math.min(140, Number(fontSize) || 50));
  const safeStroke = Math.max(0, Math.min(12, Number(strokeWidth ?? 0)));
  const safeColor = color || '#FFFFFF';
  const safeStrokeColor = strokeColor || '#000000';
  const safeAlign: 'left' | 'center' | 'right' =
    textAlign === 'left' || textAlign === 'right' ? textAlign : 'center';

  const getBoxFromProps = useCallback(() => {
    const w = safeWidth * CANVAS_W;
    const x = Math.max(0, Math.min(CANVAS_W - w, ((REAL_W - REAL_W * safeWidth) / 2 + safeXOffset) * SCALE));
    const y = safeY1 * CANVAS_H;
    const h = Math.max(24, Math.min(CANVAS_H - y, (safeY2 - safeY1) * CANVAS_H));
    return { x, y, w, h };
  }, [safeWidth, safeXOffset, safeY1, safeY2]);

  const [box, setBox] = useState(getBoxFromProps);

  useEffect(() => {
    if (!dragging && !resizing) {
      setBox(getBoxFromProps());
    }
  }, [getBoxFromProps, dragging, resizing]);

  // Load frame image onto HTML5 Canvas (never squished, strict 9:16 270x480)
  useEffect(() => {
    if (!channelId || channelId === '-- Chọn kênh --') {
      setFrameImg(null);
      return;
    }
    const baseUrl =
      customFrameUrl ||
      (frameFilename
        ? `/api/tiktok/frame-image/${encodeURIComponent(frameFilename)}`
        : `/api/article/channel-image/${encodeURIComponent(channelId)}/frame_intro.png`);
    const sep = baseUrl.includes('?') ? '&' : '?';
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => setFrameImg(img);
    img.onerror = () => setFrameImg(null);
    img.src = `${baseUrl}${sep}t=${Date.now()}`;
  }, [channelId, frameFilename, customFrameUrl]);

  // Draw 9:16 canvas preview (identical engine to VisualTextEditor)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.fillStyle = '#1a1a2e';
    ctx.fillRect(0, 0, CANVAS_W, CANVAS_H);

    // Subtle grid lines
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

    // Frame PNG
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

    // Draggable box fill & border
    ctx.fillStyle = dragging || resizing ? 'rgba(59, 130, 246, 0.25)' : 'rgba(59, 130, 246, 0.14)';
    ctx.fillRect(b.x, b.y, b.w, b.h);
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 2;
    ctx.setLineDash(dragging || resizing ? [] : [5, 3]);
    ctx.strokeRect(b.x, b.y, b.w, b.h);
    ctx.setLineDash([]);

    // Real multi-line wrapped text preview
    const previewFontSize = Math.max(7, safeFontSize * SCALE);
    ctx.font = `bold ${previewFontSize}px sans-serif`;
    ctx.fillStyle = safeColor;
    ctx.textAlign = safeAlign;
    ctx.textBaseline = 'top';

    const padX = 6;
    const lines = wrapCanvasLines(ctx, previewText || 'Tiêu đề mẫu', Math.max(20, b.w - padX * 2));
    const lineHeight = previewFontSize * 1.25;
    const totalTextH = lines.length * lineHeight;
    const startY = b.y + Math.max(2, (b.h - totalTextH) / 2);
    const drawX =
      safeAlign === 'left' ? b.x + padX : safeAlign === 'right' ? b.x + b.w - padX : b.x + b.w / 2;

    for (let i = 0; i < lines.length; i++) {
      const ly = startY + i * lineHeight;
      if (safeStroke > 0) {
        ctx.strokeStyle = safeStrokeColor;
        ctx.lineWidth = Math.max(1, safeStroke * SCALE * 1.6);
        ctx.lineJoin = 'round';
        ctx.strokeText(lines[i], drawX, ly);
      }
      ctx.fillText(lines[i], drawX, ly);
    }

    // Bottom-right yellow resize handle
    const handleSize = 12;
    ctx.fillStyle = '#facc15';
    ctx.fillRect(b.x + b.w - handleSize, b.y + b.h - handleSize, handleSize, handleSize);
    ctx.strokeStyle = '#854d0e';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(b.x + b.w - handleSize, b.y + b.h - handleSize, handleSize, handleSize);
  }, [box, frameImg, showSafeZone, dragging, resizing, previewText, safeFontSize, safeColor, safeStroke, safeStrokeColor, safeAlign]);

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
      const box_width_percentage = parseFloat((box.w / CANVAS_W).toFixed(4));
      const box_y_start = parseFloat((box.y / CANVAS_H).toFixed(4));
      const box_y_end = parseFloat(((box.y + box.h) / CANVAS_H).toFixed(4));
      const center_x = box.x + box.w / 2;
      const box_x_offset = Math.round((center_x - CANVAS_W / 2) / SCALE);
      onChange({
        box_width_percentage,
        box_y_start,
        box_y_end,
        box_x_offset,
        position_mode: 'manual',
      });
    }
    setDragging(false);
    setResizing(false);
  };

  const setQuickY = (y1: number) => {
    const heightRatio = Math.max(0.1, safeY2 - safeY1);
    const nextY1 = Number(Math.max(0, Math.min(0.92, y1)).toFixed(4));
    const nextY2 = Number(Math.min(0.98, nextY1 + heightRatio).toFixed(4));
    onChange({ box_y_start: nextY1, box_y_end: nextY2, position_mode: 'manual' });
  };

  return (
    <div className="visual-editor-card">
      <div className="visual-editor-header">
        <h4>{label}</h4>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          {extraHeaderAction}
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
          <span className={`status-badge ${frameImg ? 'active' : 'inactive'}`}>
            {frameImg ? '✅ Có Frame' : '❌ Chưa có'}
          </span>
        </div>
      </div>

      <div className="visual-editor-body">
        {/* Strict 9:16 270x480 Canvas — identical to Bài Báo */}
        <div className="canvas-wrapper">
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
          ) : null}
        </div>

        {/* Full Pro Controls — 100% identical to Bài Báo */}
        <div className="editor-controls">
          <div className="control-group">
            <label>Chữ thử nghiệm (xem xuống dòng)</label>
            <input
              type="text"
              className="form-input compact"
              value={previewText}
              onChange={(e) => setPreviewText(e.target.value)}
            />
          </div>

          <div className="control-group">
            <label>Căn nhanh vị trí</label>
            <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
              <button
                type="button"
                onClick={() => onChange({ box_x_offset: 0, position_mode: 'manual' })}
                style={btnStyle(Math.abs(safeXOffset) <= 2)}
              >
                <Crosshair size={11} /> Giữa ngang
              </button>
              <button type="button" onClick={() => setQuickY(0.14)} style={btnStyle(Math.abs(safeY1 - 0.14) < 0.03)}>
                Trên
              </button>
              <button type="button" onClick={() => setQuickY(0.46)} style={btnStyle(Math.abs(safeY1 - 0.46) < 0.03)}>
                Giữa
              </button>
              <button type="button" onClick={() => setQuickY(0.72)} style={btnStyle(Math.abs(safeY1 - 0.72) < 0.03)}>
                Dưới
              </button>
            </div>
          </div>

          <div className="control-group">
            <label>Vị trí dọc Y ({Math.round(safeY1 * 100)}%)</label>
            <div className="slider-row">
              <input
                type="range"
                min="0"
                max="92"
                value={Math.round(safeY1 * 100)}
                onChange={(e) => setQuickY(Number(e.target.value) / 100)}
              />
              <span className="slider-value">{Math.round(safeY1 * REAL_H)}px</span>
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
                value={Math.round(safeXOffset)}
                onChange={(e) => onChange({ box_x_offset: parseInt(e.target.value, 10), position_mode: 'manual' })}
              />
              <span className="slider-value">{Math.round(safeXOffset)}px</span>
            </div>
            <div className="slider-row" style={{ marginTop: '4px' }}>
              <input
                type="range"
                min="25"
                max="98"
                value={Math.round(safeWidth * 100)}
                onChange={(e) =>
                  onChange({
                    box_width_percentage: Number((parseInt(e.target.value, 10) / 100).toFixed(2)),
                    position_mode: 'manual',
                  })
                }
              />
              <span className="slider-value">{Math.round(safeWidth * 100)}%</span>
            </div>
          </div>

          <div className="control-group">
            <label>Căn lề chữ trong khung</label>
            <div style={{ display: 'flex', gap: '4px' }}>
              {(
                [
                  { id: 'left', label: 'Trái', icon: AlignLeft },
                  { id: 'center', label: 'Giữa', icon: AlignCenter },
                  { id: 'right', label: 'Phải', icon: AlignRight },
                ] as const
              ).map((al) => {
                const Icon = al.icon;
                return (
                  <button
                    key={al.id}
                    type="button"
                    onClick={() => onChange({ text_align: al.id, position_mode: 'manual' })}
                    style={{ ...btnStyle(safeAlign === al.id), flex: 1, justifyContent: 'center' }}
                  >
                    <Icon size={12} /> {al.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="control-group">
            <label>Kích thước chữ (16–140px)</label>
            <div className="slider-row" style={{ gap: '8px' }}>
              <input
                type="range"
                min="16"
                max="140"
                value={safeFontSize}
                onChange={(e) => onChange({ font_size: parseInt(e.target.value, 10), position_mode: 'manual' })}
              />
              <input
                type="number"
                min="16"
                max="140"
                value={safeFontSize}
                onChange={(e) =>
                  onChange({
                    font_size: Math.max(16, Math.min(140, parseInt(e.target.value, 10) || 50)),
                    position_mode: 'manual',
                  })
                }
                style={{ width: 58, padding: '3px 6px', borderRadius: 6, border: '1px solid #cbd5e1', fontSize: 12, fontWeight: 700 }}
              />
            </div>
            <div style={{ display: 'flex', gap: '4px', marginTop: '5px', flexWrap: 'wrap' }}>
              {[36, 48, 60, 72].map((sz) => (
                <button
                  key={sz}
                  type="button"
                  onClick={() => onChange({ font_size: sz, position_mode: 'manual' })}
                  style={btnStyle(safeFontSize === sz)}
                >
                  {sz}px
                </button>
              ))}
            </div>
          </div>

          <div className="control-group">
            <label>Màu chữ ({safeColor.toUpperCase()})</label>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
              <input
                type="color"
                value={safeColor.startsWith('#') ? safeColor : '#FFFFFF'}
                onChange={(e) => onChange({ text_color: e.target.value })}
                style={{ width: 28, height: 24, padding: 0, border: '1px solid #cbd5e1', borderRadius: 5, cursor: 'pointer' }}
              />
              {COLOR_PRESETS.map((hex) => (
                <button
                  key={hex}
                  type="button"
                  onClick={() => onChange({ text_color: hex })}
                  style={{
                    width: 20,
                    height: 20,
                    borderRadius: '50%',
                    background: hex,
                    border: safeColor.toLowerCase() === hex.toLowerCase() ? '2px solid #4f46e5' : '1px solid #94a3b8',
                    cursor: 'pointer',
                  }}
                />
              ))}
            </div>
          </div>

          <div className="control-group">
            <label>Viền chữ ({safeStroke}px) & Màu viền</label>
            <div className="slider-row">
              <input
                type="range"
                min="0"
                max="12"
                value={safeStroke}
                onChange={(e) => onChange({ stroke_width: parseInt(e.target.value, 10) })}
              />
              <span className="slider-value">{safeStroke}px</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginTop: '4px' }}>
              <input
                type="color"
                value={safeStrokeColor.startsWith('#') ? safeStrokeColor : '#000000'}
                onChange={(e) => onChange({ stroke_color: e.target.value })}
                style={{ width: 26, height: 22, padding: 0, border: '1px solid #cbd5e1', borderRadius: 5, cursor: 'pointer' }}
              />
              {STROKE_PRESETS.map((hex) => (
                <button
                  key={hex}
                  type="button"
                  onClick={() => onChange({ stroke_color: hex })}
                  style={{
                    width: 18,
                    height: 18,
                    borderRadius: '50%',
                    background: hex,
                    border: safeStrokeColor.toLowerCase() === hex.toLowerCase() ? '2px solid #4f46e5' : '1px solid #94a3b8',
                    cursor: 'pointer',
                  }}
                />
              ))}
            </div>
          </div>

          {fontFilename !== undefined && (
            <div className="control-group">
              <label>Font</label>
              <input
                type="text"
                className="form-input compact"
                value={fontFilename || 'RobotoCondensed-Bold.ttf'}
                onChange={(e) => onChange({ font_filename: e.target.value })}
              />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function btnStyle(active: boolean): React.CSSProperties {
  return {
    display: 'inline-flex',
    alignItems: 'center',
    gap: '4px',
    padding: '4px 8px',
    borderRadius: '6px',
    fontSize: '11px',
    fontWeight: active ? 700 : 600,
    border: active ? '1px solid #4f46e5' : '1px solid #cbd5e1',
    background: active ? '#eef2ff' : '#ffffff',
    color: active ? '#4338ca' : '#334155',
    cursor: 'pointer',
  };
}
