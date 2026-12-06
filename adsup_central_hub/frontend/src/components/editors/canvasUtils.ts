import type React from 'react';

// Canvas dimensions (exact 1:4 preview scale of 1080x1920)
export const CANVAS_W = 270;
export const CANVAS_H = 480;
export const REAL_W = 1080;
export const REAL_H = 1920;
export const SCALE = CANVAS_W / REAL_W;

export const COLOR_PRESETS = ['#FFFFFF', '#FFD54A', '#00FFFF', '#FF3B30', '#22C55E', '#FF9500', '#000000'];
export const STROKE_PRESETS = ['#000000', '#FFFFFF', '#B91C1C', '#1E3A8A'];

export function wrapCanvasLines(ctx: CanvasRenderingContext2D, text: string, maxWidth: number): string[] {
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

export function editorBtnStyle(active: boolean): React.CSSProperties {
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
