import { AlignLeft, AlignCenter, AlignRight, Crosshair } from 'lucide-react';
import { COLOR_PRESETS, STROKE_PRESETS, editorBtnStyle } from './canvasUtils';

export function QuickVerticalPositionBar({
  xOffset,
  y1,
  onCenterX,
  onSetY,
}: {
  xOffset: number;
  y1: number;
  onCenterX: () => void;
  onSetY: (y: number) => void;
}) {
  return (
    <div className="control-group">
      <label>Căn nhanh vị trí</label>
      <div style={{ display: 'flex', gap: '4px', flexWrap: 'wrap' }}>
        <button type="button" onClick={onCenterX} style={editorBtnStyle(Math.abs(xOffset) <= 2)}>
          <Crosshair size={11} /> Giữa ngang
        </button>
        <button type="button" onClick={() => onSetY(0.14)} style={editorBtnStyle(Math.abs(y1 - 0.14) < 0.03)}>
          Trên
        </button>
        <button type="button" onClick={() => onSetY(0.46)} style={editorBtnStyle(Math.abs(y1 - 0.46) < 0.03)}>
          Giữa
        </button>
        <button type="button" onClick={() => onSetY(0.72)} style={editorBtnStyle(Math.abs(y1 - 0.72) < 0.03)}>
          Dưới
        </button>
      </div>
    </div>
  );
}

export function AlignmentPicker({
  label,
  value,
  onChange,
}: {
  label: string;
  value: 'left' | 'center' | 'right';
  onChange: (align: 'left' | 'center' | 'right') => void;
}) {
  return (
    <div className="control-group">
      <label>{label}</label>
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
              onClick={() => onChange(al.id)}
              style={{ ...editorBtnStyle(value === al.id), flex: 1, justifyContent: 'center' }}
            >
              <Icon size={12} /> {al.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function FontSizeControl({
  label,
  value,
  fallback,
  onChange,
}: {
  label: string;
  value: number;
  fallback: number;
  onChange: (size: number) => void;
}) {
  return (
    <div className="control-group">
      <label>{label}</label>
      <div className="slider-row" style={{ gap: '8px' }}>
        <input
          type="range"
          min="16"
          max="140"
          value={value}
          onChange={(e) => onChange(parseInt(e.target.value, 10))}
        />
        <input
          type="number"
          min="16"
          max="140"
          value={value}
          onChange={(e) => onChange(Math.max(16, Math.min(140, parseInt(e.target.value, 10) || fallback)))}
          style={{ width: 58, padding: '3px 6px', borderRadius: 6, border: '1px solid #cbd5e1', fontSize: 12, fontWeight: 700 }}
        />
      </div>
      <div style={{ display: 'flex', gap: '4px', marginTop: '5px', flexWrap: 'wrap' }}>
        {[36, 48, 60, 72].map((sz) => (
          <button key={sz} type="button" onClick={() => onChange(sz)} style={editorBtnStyle(value === sz)}>
            {sz}px
          </button>
        ))}
      </div>
    </div>
  );
}

export function ColorSwatchControl({
  label,
  value,
  fallback = '#FFFFFF',
  onChange,
}: {
  label: string;
  value: string;
  fallback?: string;
  onChange: (hex: string) => void;
}) {
  const safeVal = value || fallback;
  return (
    <div className="control-group">
      <label>{label}</label>
      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
        <input
          type="color"
          value={safeVal.startsWith('#') ? safeVal : fallback}
          onChange={(e) => onChange(e.target.value)}
          style={{ width: 28, height: 24, padding: 0, border: '1px solid #cbd5e1', borderRadius: 5, cursor: 'pointer' }}
        />
        {COLOR_PRESETS.map((hex) => (
          <button
            key={hex}
            type="button"
            onClick={() => onChange(hex)}
            style={{
              width: 20,
              height: 20,
              borderRadius: '50%',
              background: hex,
              border: safeVal.toLowerCase() === hex.toLowerCase() ? '2px solid #4f46e5' : '1px solid #94a3b8',
              cursor: 'pointer',
            }}
          />
        ))}
      </div>
    </div>
  );
}

export function StrokeControl({
  label,
  strokeWidth,
  strokeColor,
  onStrokeWidthChange,
  onStrokeColorChange,
}: {
  label: string;
  strokeWidth: number;
  strokeColor: string;
  onStrokeWidthChange: (width: number) => void;
  onStrokeColorChange: (hex: string) => void;
}) {
  const safeColor = strokeColor || '#000000';
  return (
    <div className="control-group">
      <label>{label}</label>
      <div className="slider-row">
        <input
          type="range"
          min="0"
          max="12"
          value={strokeWidth}
          onChange={(e) => onStrokeWidthChange(parseInt(e.target.value, 10))}
        />
        <span className="slider-value">{strokeWidth}px</span>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginTop: '4px' }}>
        <input
          type="color"
          value={safeColor.startsWith('#') ? safeColor : '#000000'}
          onChange={(e) => onStrokeColorChange(e.target.value)}
          style={{ width: 26, height: 22, padding: 0, border: '1px solid #cbd5e1', borderRadius: 5, cursor: 'pointer' }}
        />
        {STROKE_PRESETS.map((hex) => (
          <button
            key={hex}
            type="button"
            onClick={() => onStrokeColorChange(hex)}
            style={{
              width: 18,
              height: 18,
              borderRadius: '50%',
              background: hex,
              border: safeColor.toLowerCase() === hex.toLowerCase() ? '2px solid #4f46e5' : '1px solid #94a3b8',
              cursor: 'pointer',
            }}
          />
        ))}
      </div>
    </div>
  );
}
