import { useId } from 'react';
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  RefreshCw,
  Sparkles,
  XCircle,
} from 'lucide-react';
import {
  fmtDateCompact,
  fmtDec,
  fmtNum,
  fmtSignedNum,
  fmtSignedPct,
  fmtTimeShort,
  type HermesChannelImpact,
  type HermesImpactWindow,
  type HermesPromptImpactResponse,
} from '../types';
import './StatsHermesPromptComparison.css';
import { HermesTimelineChart } from './StatsHermesCharts';

interface StatsHermesPromptComparisonProps {
  data: HermesPromptImpactResponse | null;
  loading: boolean;
  refreshing: boolean;
  syncingApi: boolean;
  syncNotice: string;
  error: string;
  selectedChannel: string;
  setSelectedChannel: (channelId: string) => void;
  windowRange: HermesImpactWindow;
  setWindowRange: (w: HermesImpactWindow) => void;
  onSelectChannelMilestone: (channelId: string, changeId: string) => void;
  onSyncAnalytics: () => void;
  onNavigate: (path: string) => void;
}

const WINDOW_OPTIONS: { id: HermesImpactWindow; label: string }[] = [
  { id: '3d', label: '±3 ngày' },
  { id: '7d', label: '±7 ngày' },
  { id: 'all', label: 'Toàn bộ' },
];

function PctTag({ pct, lowSample = false }: { pct: number | null | undefined; lowSample?: boolean }) {
  if (lowSample) return <span className="hmini-tag is-flat">Ít mẫu</span>;
  if (pct === null || pct === undefined || Number.isNaN(pct)) {
    return <span className="hmini-tag is-flat">—</span>;
  }
  const cls = pct > 2 ? 'is-up' : pct < -2 ? 'is-down' : 'is-flat';
  return <span className={`hmini-tag ${cls}`}>{fmtSignedPct(pct)}</span>;
}

function BeforeAfterKpiCard({
  label,
  beforeVal,
  afterVal,
  pct,
  digits = 0,
  signed = false,
  footnote,
  lowSample = false,
}: {
  label: string;
  beforeVal: number | null;
  afterVal: number | null;
  pct: number | null;
  digits?: number;
  signed?: boolean;
  footnote: string;
  lowSample?: boolean;
}) {
  const bNum = beforeVal ?? 0;
  const aNum = afterVal ?? 0;
  const maxV = Math.max(1e-6, Math.abs(bNum), Math.abs(aNum));
  const bPct = Math.max(6, Math.round((Math.abs(bNum) / maxV) * 100));
  const aPct = Math.max(6, Math.round((Math.abs(aNum) / maxV) * 100));
  const afterColor = lowSample
    ? '#94a3b8'
    : (pct ?? 0) > 2
      ? '#10b981'
      : (pct ?? 0) < -2
        ? '#ef4444'
        : '#6366f1';

  const fmt = (v: number | null) => {
    if (v === null) return '—';
    if (signed) return fmtSignedNum(v, digits);
    return digits > 0 ? fmtDec(v, digits) : fmtNum(v);
  };

  return (
    <div className="hmini-kpi-card">
      <div className="hmini-kpi-head">
        <span className="hmini-kpi-label">{label}</span>
        <PctTag pct={pct} lowSample={lowSample} />
      </div>

      <div className="hmini-kpi-nums">
        <span className="hmini-kpi-before">{fmt(beforeVal)}</span>
        <span className="hmini-kpi-arrow">→</span>
        <span className="hmini-kpi-after">{fmt(afterVal)}</span>
      </div>

      <div className="hmini-kpi-bars" aria-hidden="true">
        <div className="hmini-bar-row">
          <span>Trước</span>
          <div className="hmini-bar-track">
            <div className="hmini-bar-fill is-before" style={{ width: `${bPct}%` }} />
          </div>
        </div>
        <div className="hmini-bar-row">
          <span>Sau</span>
          <div className="hmini-bar-track">
            <div className="hmini-bar-fill" style={{ width: `${aPct}%`, background: afterColor }} />
          </div>
        </div>
      </div>

      <div className="hmini-kpi-foot">{footnote}</div>
    </div>
  );
}

function ChannelOverviewCard({
  ch,
  onOpen,
}: {
  ch: HermesChannelImpact;
  onOpen: () => void;
}) {
  const b = ch.before?.tiktok;
  const a = ch.after?.tiktok;
  const d = ch.delta;
  const m = ch.selected_milestone;
  const lowSample = !a || a.videos_count < 3;

  const isGood = !lowSample && ((d?.avg_views_pct ?? 0) > 5 || ch.verdict === 'improved_strong' || ch.verdict === 'improved');
  const isBad = !lowSample && !isGood && (ch.verdict === 'declined' || (d?.avg_views_pct ?? 0) < -10);
  const statusCls = lowSample ? 'is-flat' : isGood ? 'is-up' : isBad ? 'is-down' : 'is-flat';
  const statusText = lowSample
    ? `Mới ${a?.videos_count ?? 0} video`
    : isGood
      ? 'Đang tăng'
      : isBad
        ? 'Cần xem lại'
        : 'Ổn định';

  return (
    <button type="button" className="hmini-ch-card" onClick={onOpen}>
      <div className="hmini-ch-card-head">
        <div>
          <div className="hmini-ch-card-name">{ch.channel_name}</div>
          <div className="hmini-ch-card-sub">
            {m ? `${m.label} (${m.changed_at.slice(8, 10)}/${m.changed_at.slice(5, 7)})` : 'Chưa đổi Prompt'}
          </div>
        </div>
        <span className={`hmini-tag ${statusCls}`}>{statusText}</span>
      </div>

      {b && a && d ? (
        <div className="hmini-ch-metrics">
          <div className="hmini-ch-m">
            <span>View/v</span>
            <strong>
              {fmtNum(b.avg_views)} → {fmtNum(a.avg_views)}
            </strong>
          </div>
          <div className="hmini-ch-m">
            <span>Like/v</span>
            <strong>
              {fmtDec(b.avg_likes, 1)} → {fmtDec(a.avg_likes, 1)}
            </strong>
          </div>
          <div className="hmini-ch-m">
            <span>Cmt/v</span>
            <strong>
              {fmtDec(b.avg_comments, 1)} → {fmtDec(a.avg_comments, 1)}
            </strong>
          </div>
          <div className="hmini-ch-m">
            <span>Follow/d</span>
            <strong>
              {b.followers_per_day !== null ? fmtDec(b.followers_per_day, 1) : '—'} →{' '}
              {a.followers_per_day !== null ? fmtDec(a.followers_per_day, 1) : '—'}
            </strong>
          </div>
        </div>
      ) : (
        <div style={{ fontSize: '12px', color: '#94a3b8' }}>Chưa có đủ dữ liệu so sánh.</div>
      )}

      <div className="hmini-ch-card-foot">
        <span>Xem bài học Nên làm / Tránh</span>
        <ArrowRight size={13} aria-hidden="true" />
      </div>
    </button>
  );
}

export function StatsHermesPromptComparison({
  data,
  loading,
  refreshing,
  syncingApi,
  syncNotice,
  error,
  selectedChannel,
  setSelectedChannel,
  windowRange,
  setWindowRange,
  onSelectChannelMilestone,
  onSyncAnalytics,
  onNavigate,
}: StatsHermesPromptComparisonProps) {
  const headingId = useId();

  const activeCh =
    data && selectedChannel
      ? data.channels.find((c) => c.channel_id === selectedChannel) || null
      : null;

  // Compute Block 1 KPI values for either ALL channels or the selected channel
  const lowSample = Boolean(activeCh && activeCh.after && activeCh.after.tiktok.videos_count < 3);
  const dailyToday = activeCh ? activeCh.daily_comparison.today : data?.daily_comparison.today;
  const dailyYesterday = activeCh
    ? activeCh.daily_comparison.yesterday
    : data?.daily_comparison.yesterday;

  const viewBefore = activeCh ? (activeCh.before?.tiktok.avg_views ?? null) : (data?.summary.before_avg_views ?? null);
  const viewAfter = activeCh ? (activeCh.after?.tiktok.avg_views ?? null) : (data?.summary.after_avg_views ?? null);
  const viewPct = activeCh ? (activeCh.delta?.avg_views_pct ?? null) : (data?.summary.avg_views_pct ?? null);

  const likeBefore = activeCh ? (activeCh.before?.tiktok.avg_likes ?? null) : (data?.summary.before_avg_likes ?? null);
  const likeAfter = activeCh ? (activeCh.after?.tiktok.avg_likes ?? null) : (data?.summary.after_avg_likes ?? null);
  const likePct = activeCh ? (activeCh.delta?.avg_likes_pct ?? null) : (data?.summary.avg_likes_pct ?? null);

  const cmtBefore = activeCh
    ? (activeCh.before?.tiktok.avg_comments ?? null)
    : (data?.summary.before_avg_comments ?? null);
  const cmtAfter = activeCh
    ? (activeCh.after?.tiktok.avg_comments ?? null)
    : (data?.summary.after_avg_comments ?? null);
  const cmtPct = activeCh
    ? (activeCh.delta?.avg_comments_pct ?? null)
    : (data?.summary.avg_comments_pct ?? null);

  const folBefore = activeCh
    ? (activeCh.before?.tiktok.followers_per_day ?? null)
    : (data?.summary.before_followers_per_day ?? null);
  const folAfter = activeCh
    ? (activeCh.after?.tiktok.followers_per_day ?? null)
    : (data?.summary.after_followers_per_day ?? null);
  const folPct = activeCh
    ? (activeCh.delta?.followers_per_day_pct ?? null)
    : (data?.summary.followers_per_day_pct ?? null);

  const timeline = activeCh ? activeCh.daily_timeline : (data?.daily_timeline || []);
  const cutoffDateVn = activeCh?.selected_milestone?.changed_date_vn || '';
  const cutoffLabel = activeCh?.selected_milestone?.label || 'Đổi Prompt';

  const activeDoRules = activeCh?.daily_comparison.today?.do_rules || [];
  const activeAvoidRules = activeCh?.daily_comparison.today?.avoid_rules || [];

  return (
    <section className="hmini-shell" aria-labelledby={headingId}>
      {/* Single Clean Header */}
      <div className="hmini-header">
        <div>
          <h3 id={headingId} className="hmini-title">
            Hiệu Quả Tự Học Hermes (Trước vs Sau Đổi Prompt)
          </h3>
          <p className="hmini-sub">
            So sánh tăng trưởng View · Like · Comment · Follow theo ngày và trước/sau khi đổi Prompt
            {data?.analytics_synced_at ? ` · Cập nhật ${fmtTimeShort(data.analytics_synced_at)}` : ''}
            {refreshing ? ' · Đang tải...' : ''}
          </p>
        </div>

        <div className="hmini-header-actions">
          <div className="hmini-win-group" role="group" aria-label="Khoảng so sánh Trước và Sau">
            {WINDOW_OPTIONS.map((w) => (
              <button
                key={w.id}
                type="button"
                aria-pressed={windowRange === w.id}
                className={`hmini-win-btn ${windowRange === w.id ? 'is-active' : ''}`}
                onClick={() => setWindowRange(w.id)}
              >
                {w.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            className="hmini-btn-sync"
            onClick={onSyncAnalytics}
            disabled={syncingApi}
          >
            <RefreshCw size={13} className={syncingApi ? 'spin' : ''} aria-hidden="true" />
            {syncingApi ? 'Đang đồng bộ...' : 'Đồng bộ'}
          </button>

          <button type="button" className="hmini-btn-link" onClick={() => onNavigate('/ai-learning')}>
            <Sparkles size={13} aria-hidden="true" />
            AI Tự Học
            <ExternalLink size={11} aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Single Channel Filter Bar */}
      {data && (
        <div className="hmini-ch-bar" role="group" aria-label="Chọn kênh">
          <button
            type="button"
            aria-pressed={selectedChannel === ''}
            className={`hmini-ch-btn ${selectedChannel === '' ? 'is-active' : ''}`}
            onClick={() => setSelectedChannel('')}
          >
            Tất cả {data.channels.length} kênh
          </button>
          {data.channels.map((ch) => (
            <button
              key={ch.channel_id}
              type="button"
              aria-pressed={selectedChannel === ch.channel_id}
              className={`hmini-ch-btn ${selectedChannel === ch.channel_id ? 'is-active' : ''}`}
              onClick={() => setSelectedChannel(ch.channel_id)}
            >
              {ch.channel_name}
            </button>
          ))}
        </div>
      )}

      <div className="hmini-body">
        {syncNotice && <div className="hmini-notice is-ok">{syncNotice}</div>}
        {error && (
          <div role="alert" className="hmini-notice is-err">
            <AlertCircle size={15} aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        {loading && !data ? (
          <div style={{ padding: '28px', textAlign: 'center', color: '#64748b', fontSize: '13px' }}>
            Đang tải số liệu hiệu quả Prompt Hermes...
          </div>
        ) : data ? (
          <>
            {/* BLOCK 1: 4 Simple Before -> After Cards (View, Like, Comment, Follow) */}
            <div className="hmini-kpi-grid">
              <BeforeAfterKpiCard
                label="VIEW TB / VIDEO"
                beforeVal={viewBefore}
                afterVal={viewAfter}
                pct={viewPct}
                lowSample={lowSample}
                footnote={`Hôm qua (24h): ${fmtNum(dailyYesterday?.views || 0)} view`}
              />
              <BeforeAfterKpiCard
                label="LIKE TB / VIDEO"
                beforeVal={likeBefore}
                afterVal={likeAfter}
                pct={likePct}
                digits={1}
                lowSample={lowSample}
                footnote={`Hôm qua (24h): ${fmtNum(dailyYesterday?.likes || 0)} like`}
              />
              <BeforeAfterKpiCard
                label="COMMENT TB / VIDEO"
                beforeVal={cmtBefore}
                afterVal={cmtAfter}
                pct={cmtPct}
                digits={1}
                lowSample={lowSample}
                footnote={`Hôm qua (24h): ${fmtNum(dailyYesterday?.comments || 0)} cmt`}
              />
              <BeforeAfterKpiCard
                label="FOLLOW TĂNG / NGÀY"
                beforeVal={folBefore}
                afterVal={folAfter}
                pct={folPct}
                digits={1}
                signed
                footnote={`Hôm nay: ${dailyToday?.followers_gained !== null && dailyToday?.followers_gained !== undefined ? fmtSignedNum(dailyToday.followers_gained) : '—'} · Hôm qua: ${dailyYesterday?.followers_gained !== null && dailyYesterday?.followers_gained !== undefined ? fmtSignedNum(dailyYesterday.followers_gained) : '—'}`}
              />
            </div>

            {/* BLOCK 2: ONE Clean 14-Day Chart shaded Before vs After Prompt Change */}
            <HermesTimelineChart
              timelineNewestFirst={timeline}
              cutoffDateVn={cutoffDateVn}
              cutoffLabel={cutoffLabel}
              scopeLabel={activeCh ? activeCh.channel_name : `Tất cả ${data.channels.length} kênh`}
            />

            {/* BLOCK 3: 6-Channel Grid (All) OR Do/Avoid Rules (Single Channel) */}
            {!activeCh ? (
              <div>
                <div className="hmini-block-label">
                  Tình hình từng kênh (bấm vào 1 kênh để xem chi tiết &amp; bài học Nên làm / Tránh)
                </div>
                <div className="hmini-ch-grid">
                  {data.channels.map((ch) => (
                    <ChannelOverviewCard
                      key={ch.channel_id}
                      ch={ch}
                      onOpen={() => setSelectedChannel(ch.channel_id)}
                    />
                  ))}
                </div>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                {lowSample && activeCh.selected_milestone && (
                  <div className="hmini-notice is-warn">
                    Mốc <strong>{activeCh.selected_milestone.label}</strong> mới có{' '}
                    <strong>{activeCh.after?.tiktok.videos_count ?? 0} video</strong> sau khi đổi — hãy chờ thêm dữ liệu hoặc chọn mốc cũ hơn ở mục chi tiết bên dưới.
                  </div>
                )}

                <div className="hmini-rules-grid">
                  <div className="hmini-rule-card is-do">
                    <div className="hmini-rule-title is-do">
                      <CheckCircle2 size={15} aria-hidden="true" />
                      Hermes khuyên NÊN LÀM ({activeCh.channel_name})
                    </div>
                    {activeDoRules.length === 0 ? (
                      <div style={{ fontSize: '12.5px', color: '#64748b' }}>Chưa có quy tắc.</div>
                    ) : (
                      <ul className="hmini-bullets">
                        {activeDoRules.map((rule, idx) => (
                          <li key={idx}>{rule}</li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="hmini-rule-card is-avoid">
                    <div className="hmini-rule-title is-avoid">
                      <XCircle size={15} aria-hidden="true" />
                      Hermes khuyên KHÔNG NÊN LÀM ({activeCh.channel_name})
                    </div>
                    {activeAvoidRules.length === 0 ? (
                      <div style={{ fontSize: '12.5px', color: '#64748b' }}>Chưa có quy tắc.</div>
                    ) : (
                      <ul className="hmini-bullets">
                        {activeAvoidRules.map((rule, idx) => (
                          <li key={idx}>{rule}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                {/* Single optional collapsed details for changing milestone / viewing prompt diff */}
                {activeCh.selected_milestone && (
                  <details className="hmini-details">
                    <summary>
                      <span>
                        Đổi mốc phiên bản ({activeCh.selected_milestone.label} ·{' '}
                        {fmtDateCompact(activeCh.selected_milestone.changed_at)}) &amp; xem nội dung Prompt
                      </span>
                    </summary>
                    <div className="hmini-details-body">
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                        <label style={{ fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
                          Chọn mốc so sánh:{' '}
                          <select
                            className="hmini-select"
                            value={activeCh.selected_milestone.change_id}
                            onChange={(e) =>
                              onSelectChannelMilestone(activeCh.channel_id, e.target.value)
                            }
                          >
                            {activeCh.milestones.map((m) => (
                              <option key={m.change_id} value={m.change_id}>
                                {m.label} · {fmtDateCompact(m.changed_at)}{' '}
                                {m.content_changed ? '★ Đổi Prompt' : '(Gia hạn)'}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>

                      <div className="hmini-rules-grid">
                        <div className="hmini-rule-card">
                          <div className="hmini-rule-title">Prompt TRƯỚC</div>
                          <ul className="hmini-bullets">
                            {(activeCh.selected_milestone.diff.before_lessons.length
                              ? activeCh.selected_milestone.diff.before_lessons
                              : ['Prompt mặc định trước Hermes']
                            ).map((item, i) => (
                              <li key={i}>{item}</li>
                            ))}
                          </ul>
                        </div>
                        <div className="hmini-rule-card is-do">
                          <div className="hmini-rule-title is-do">
                            Prompt SAU ({activeCh.selected_milestone.label})
                          </div>
                          <ul className="hmini-bullets">
                            {activeCh.selected_milestone.diff.after_lessons.map((item, i) => (
                              <li key={i}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      </div>
                    </div>
                  </details>
                )}
              </div>
            )}
          </>
        ) : null}
      </div>
    </section>
  );
}
