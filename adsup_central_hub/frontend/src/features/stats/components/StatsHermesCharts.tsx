import { useId, useMemo, useState } from 'react';
import {
  fmtNum,
  fmtSignedNum,
  type HermesDailyRow,
} from '../types';

export type SimpleChartMetric = 'views' | 'likes' | 'comments' | 'followers_gained';

const METRIC_META: Record<
  SimpleChartMetric,
  { label: string; color: string; signed?: boolean }
> = {
  views: { label: 'View', color: '#4f46e5' },
  likes: { label: 'Like', color: '#e11d48' },
  comments: { label: 'Comment', color: '#d97706' },
  followers_gained: { label: 'Follow', color: '#059669', signed: true },
};

function computeNiceScale(minRaw: number, maxRaw: number): {
  min: number;
  max: number;
  ticks: number[];
} {
  const safeMin = Math.min(0, minRaw);
  const safeMax = Math.max(0, maxRaw);
  if (safeMax - safeMin <= 0) {
    return { min: 0, max: 10, ticks: [0, 5, 10] };
  }
  const paddedMax = safeMax > 0 ? safeMax * 1.18 : 0;
  const paddedMin = safeMin < 0 ? safeMin * 1.18 : 0;
  const roughStep = (paddedMax - paddedMin) / 3;
  const mag = Math.pow(10, Math.floor(Math.log10(roughStep)));
  const norm = roughStep / mag;
  const niceNorm = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10;
  const step = niceNorm * mag;
  const niceMin = Math.floor(paddedMin / step) * step;
  const niceMax = Math.ceil(paddedMax / step) * step;
  const ticks: number[] = [];
  const count = Math.min(6, Math.round((niceMax - niceMin) / step));
  for (let i = 0; i <= count; i++) {
    ticks.push(Number((niceMin + i * step).toFixed(4)));
  }
  return { min: niceMin, max: niceMax, ticks };
}

function fmtAxis(n: number): string {
  if (Math.abs(n) < 1e-6) return '0';
  const abs = Math.abs(n);
  const sign = n < 0 ? '-' : '';
  if (abs >= 1_000_000) {
    const m = abs / 1_000_000;
    return `${sign}${Number.isInteger(m) ? m : m.toFixed(1)}M`;
  }
  if (abs >= 1_000) {
    const k = abs / 1_000;
    return `${sign}${Number.isInteger(k) ? k : k.toFixed(1)}K`;
  }
  return `${sign}${Number.isInteger(abs) ? abs : abs.toFixed(1)}`;
}

function readVal(row: HermesDailyRow, metric: SimpleChartMetric): number {
  if (metric === 'followers_gained') return Number(row.followers_gained ?? 0);
  return Number(row[metric] ?? 0);
}

/**
 * Single ultra-clean 14-day chart that simultaneously shows:
 * - Daily progression (Hôm nay / Hôm qua / các ngày trước)
 * - Soft-shaded TRƯỚC vs SAU split right at the Hermes Prompt change date!
 */
export function HermesTimelineChart({
  timelineNewestFirst,
  cutoffDateVn,
  cutoffLabel,
  scopeLabel,
}: {
  timelineNewestFirst: HermesDailyRow[];
  cutoffDateVn: string;
  cutoffLabel: string;
  scopeLabel: string;
}) {
  const [metric, setMetric] = useState<SimpleChartMetric>('views');
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const svgTitleId = useId();

  const rows = useMemo(() => [...timelineNewestFirst].reverse(), [timelineNewestFirst]);
  if (rows.length === 0) return null;

  const meta = METRIC_META[metric];
  const values = rows.map((r) => readVal(r, metric));
  const scale = computeNiceScale(Math.min(0, ...values), Math.max(0, ...values));
  const span = Math.max(1e-6, scale.max - scale.min);

  // Locate the prompt-change split index inside the 14-day window
  let splitIdx = -1;
  if (cutoffDateVn) {
    splitIdx = rows.findIndex((r) => r.date >= cutoffDateVn);
  }
  if (splitIdx < 0) {
    for (let i = rows.length - 1; i >= 0; i--) {
      if (rows[i].prompt_content_changed_today) {
        splitIdx = i;
        break;
      }
    }
  }

  // Average before vs after split to tint the "SAU" zone green (up) or soft neutral/rose
  const beforeVals = splitIdx > 0 ? values.slice(0, splitIdx) : [];
  const afterVals = splitIdx >= 0 ? values.slice(splitIdx) : [];
  const avgBefore = beforeVals.length ? beforeVals.reduce((a, b) => a + b, 0) / beforeVals.length : 0;
  const avgAfter = afterVals.length ? afterVals.reduce((a, b) => a + b, 0) / afterVals.length : 0;
  const afterIsHigher = avgAfter >= avgBefore;

  const W = 900;
  const H = 264;
  const padL = 52;
  const padR = 20;
  const padT = 36;
  const padB = 42;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const yOf = (v: number) => padT + (1 - (v - scale.min) / span) * plotH;
  const zeroY = yOf(0);
  const stepX = plotW / Math.max(1, rows.length);
  const xCenter = (i: number) => padL + stepX * i + stepX / 2;
  const barW = Math.max(18, Math.min(34, stepX * 0.54));

  const splitX = splitIdx > 0 ? padL + stepX * splitIdx : -1;
  const linePts = rows.map((_, i) => `${xCenter(i).toFixed(1)},${yOf(values[i]).toFixed(1)}`).join(' ');

  const defaultIdx = rows.length >= 2 ? rows.length - 2 : rows.length - 1;
  const activeIdx = hoveredIdx !== null && hoveredIdx < rows.length ? hoveredIdx : defaultIdx;
  const activeRow = rows[activeIdx];
  const splitDateShort =
    splitIdx >= 0 && rows[splitIdx]?.date.length >= 10
      ? `${rows[splitIdx].date.slice(8, 10)}/${rows[splitIdx].date.slice(5, 7)}`
      : '';

  return (
    <figure className="hmini-chart-card">
      <div className="hmini-chart-top">
        <div className="hmini-metric-pills" role="group" aria-label="Chọn chỉ số biểu đồ">
          {(Object.keys(METRIC_META) as SimpleChartMetric[]).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={metric === key}
              className={`hmini-pill ${metric === key ? 'is-active' : ''}`}
              style={metric === key ? { background: METRIC_META[key].color, borderColor: METRIC_META[key].color } : undefined}
              onClick={() => setMetric(key)}
            >
              {METRIC_META[key].label}
            </button>
          ))}
        </div>

        {/* Single compact hover/active readout on right */}
        {activeRow && (
          <figcaption className="hmini-readout">
            <strong>{activeRow.day_label}</strong>: {fmtNum(activeRow.views)} view · {fmtNum(activeRow.likes)} like ·{' '}
            {fmtNum(activeRow.comments)} cmt ·{' '}
            {activeRow.followers_gained !== null && activeRow.followers_gained !== undefined
              ? `${fmtSignedNum(activeRow.followers_gained)} follow`
              : '— follow'}
          </figcaption>
        )}
      </div>

      <div className="hmini-svg-wrap">
        <svg
          role="img"
          aria-labelledby={svgTitleId}
          viewBox={`0 0 ${W} ${H}`}
          className="hmini-svg"
          onMouseLeave={() => setHoveredIdx(null)}
        >
          <title id={svgTitleId}>
            Biểu đồ 14 ngày {meta.label} của {scopeLabel} chia vùng Trước và Sau đổi Prompt Hermes
          </title>

          {/* Soft Before / After Shaded Zones */}
          {splitX > padL && (
            <g>
              <rect
                x={padL}
                y={padT}
                width={splitX - padL}
                height={plotH}
                fill="#f8fafc"
              />
              <rect
                x={splitX}
                y={padT}
                width={W - padR - splitX}
                height={plotH}
                fill={afterIsHigher ? '#f0fdf4' : '#fef2f2'}
                opacity="0.75"
              />
              <text
                x={padL + 10}
                y={padT + 16}
                fontSize="10.5"
                fontWeight="800"
                fill="#94a3b8"
              >
                TRƯỚC ĐỔI PROMPT
              </text>
              <text
                x={Math.min(W - padR - 10, splitX + 10)}
                y={padT + 16}
                fontSize="10.5"
                fontWeight="800"
                fill={afterIsHigher ? '#059669' : '#dc2626'}
              >
                SAU ĐỔI PROMPT
              </text>
            </g>
          )}

          {/* Clean Round Y-Axis Gridlines */}
          {scale.ticks.map((tick, idx) => {
            const y = yOf(tick);
            const isZero = Math.abs(tick) < 1e-6;
            return (
              <g key={idx}>
                <line
                  x1={padL}
                  x2={W - padR}
                  y1={y}
                  y2={y}
                  stroke={isZero ? '#cbd5e1' : '#e2e8f0'}
                  strokeWidth={isZero ? 1.2 : 1}
                  strokeDasharray={isZero ? undefined : '4 4'}
                />
                <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fontWeight="600" fill="#64748b">
                  {fmtAxis(tick)}
                </text>
              </g>
            );
          })}

          {/* Vertical Prompt-Change Split Line */}
          {splitX > padL && (
            <g>
              <line
                x1={splitX}
                x2={splitX}
                y1={padT - 8}
                y2={padT + plotH}
                stroke="#7c3aed"
                strokeWidth="2"
                strokeDasharray="5 4"
              />
              <rect
                x={Math.max(padL, Math.min(W - padR - 136, splitX - 68))}
                y={6}
                width="136"
                height="20"
                rx="10"
                fill="#7c3aed"
              />
              <text
                x={Math.max(padL + 68, Math.min(W - padR - 68, splitX))}
                y={19.5}
                textAnchor="middle"
                fontSize="10.5"
                fontWeight="800"
                fill="#ffffff"
              >
                ★ {cutoffLabel || 'Đổi Prompt'} ({splitDateShort})
              </text>
            </g>
          )}

          {/* Bars */}
          {rows.map((row, i) => {
            const v = values[i];
            const cx = xCenter(i);
            const yTop = v >= 0 ? yOf(v) : zeroY;
            const yBot = v >= 0 ? zeroY : yOf(v);
            const barH = Math.max(3, yBot - yTop);
            const isActive = i === activeIdx;
            const isAfter = splitIdx >= 0 && i >= splitIdx;
            return (
              <g key={`b-${row.date}`}>
                <rect
                  x={cx - barW / 2}
                  y={yTop}
                  width={barW}
                  height={barH}
                  rx="5"
                  fill={v < 0 ? '#fda4af' : isAfter ? meta.color : '#94a3b8'}
                  opacity={isActive ? 0.95 : isAfter ? 0.55 : 0.42}
                />
                {isActive && (
                  <text
                    x={cx}
                    y={Math.max(padT + 14, yTop - 7)}
                    textAnchor="middle"
                    fontSize="11.5"
                    fontWeight="800"
                    fill="#0f172a"
                  >
                    {meta.signed ? fmtSignedNum(v) : fmtAxis(v)}
                  </text>
                )}
              </g>
            );
          })}

          {/* Smooth Trend Line */}
          <polyline
            fill="none"
            stroke={meta.color}
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
            points={linePts}
          />

          {/* Dots & X-Axis Dates */}
          {rows.map((row, i) => {
            const cx = xCenter(i);
            const cy = yOf(values[i]);
            const isActive = i === activeIdx;
            const shortDate = row.date.length >= 10 ? `${row.date.slice(8, 10)}/${row.date.slice(5, 7)}` : row.date;
            return (
              <g key={`x-${row.date}`}>
                <circle
                  cx={cx}
                  cy={cy}
                  r={isActive ? 5.5 : 3.4}
                  fill={meta.color}
                  stroke="#ffffff"
                  strokeWidth="2"
                />
                <text
                  x={cx}
                  y={H - 20}
                  textAnchor="middle"
                  fontSize="11"
                  fontWeight={isActive || row.is_today || row.is_yesterday ? '800' : '600'}
                  fill={row.is_today ? '#0284c7' : isActive ? '#0f172a' : '#64748b'}
                >
                  {shortDate}
                </text>
                {(row.is_today || row.is_yesterday) && (
                  <text
                    x={cx}
                    y={H - 6}
                    textAnchor="middle"
                    fontSize="9.5"
                    fontWeight="700"
                    fill={row.is_today ? '#0284c7' : '#475569'}
                  >
                    {row.is_today ? 'Hôm nay' : 'Hôm qua'}
                  </text>
                )}
                <rect
                  x={padL + stepX * i}
                  y={padT - 8}
                  width={stepX}
                  height={plotH + padB}
                  fill="transparent"
                  style={{ cursor: 'pointer' }}
                  onMouseEnter={() => setHoveredIdx(i)}
                  onClick={() => setHoveredIdx(i)}
                />
              </g>
            );
          })}
        </svg>
      </div>
    </figure>
  );
}
