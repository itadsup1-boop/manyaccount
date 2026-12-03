import type { CSSProperties } from 'react';
import { CheckCircle2 } from 'lucide-react';
import {
  BREAKDOWN_LABELS,
  LOWER_IS_BETTER_METRICS,
  METRIC_LABELS,
  decimalFormatter,
  formatInteger,
  formatMetric,
  formatTimestamp,
  type BreakdownKey,
  type BreakdownRow,
  type DashboardPayload,
  type MetricKey,
} from '../types';

interface DashboardAnalysisPanelsProps {
  data: DashboardPayload;
  breakdownKey: BreakdownKey;
  setBreakdownKey: (key: BreakdownKey) => void;
  metricKey: MetricKey;
  setMetricKey: (key: MetricKey) => void;
  comparisonRows: BreakdownRow[];
  comparisonMax: number;
}

export function DashboardAnalysisPanels({
  data,
  breakdownKey,
  setBreakdownKey,
  metricKey,
  setMetricKey,
  comparisonRows,
  comparisonMax,
}: DashboardAnalysisPanelsProps) {
  return (
    <>
      <div className="dashboard-layout">
        <section className="card dashboard-panel dashboard-panel--comparison">
          <div className="dashboard-panel__header">
            <div>
              <span className="dashboard-panel__eyebrow">So sánh sáng tạo</span>
              <h3>Yếu tố nào đang hiệu quả?</h3>
            </div>
            <div className="dashboard-panel__controls">
              <label>
                <span className="sr-only">Nhóm so sánh</span>
                <select
                  className="form-select"
                  value={breakdownKey}
                  onChange={(event) => setBreakdownKey(event.target.value as BreakdownKey)}
                >
                  {Object.entries(BREAKDOWN_LABELS).map(([value, label]) => (
                    <option value={value} key={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span className="sr-only">Chỉ số so sánh</span>
                <select
                  className="form-select"
                  value={metricKey}
                  onChange={(event) => setMetricKey(event.target.value as MetricKey)}
                >
                  {Object.entries(METRIC_LABELS).map(([value, label]) => (
                    <option value={value} key={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </div>
          <div className="dashboard-bars">
            {comparisonRows.length === 0 && (
              <p className="dashboard-muted">Chưa có nhóm dữ liệu để so sánh.</p>
            )}
            {comparisonRows.map((row) => {
              const metricValue = Number(row[metricKey]) || 0;
              const normalizedWidth = LOWER_IS_BETTER_METRICS.has(metricKey)
                ? ((comparisonMax - metricValue) / comparisonMax) * 100
                : (metricValue / comparisonMax) * 100;
              const width = Math.max(2, normalizedWidth);
              return (
                <div className="dashboard-bar-row" key={row.value}>
                  <div className="dashboard-bar-row__meta">
                    <strong title={row.value}>{row.value}</strong>
                    <span>
                      {formatMetric(Number(row[metricKey]), metricKey)} · {row.sample_size} video
                      {!row.eligible && ' · chưa đủ mẫu'}
                    </span>
                  </div>
                  <div
                    className="dashboard-bar-track"
                    role="meter"
                    aria-label={`${row.value}: ${formatMetric(Number(row[metricKey]), metricKey)}`}
                    aria-valuenow={Number(row[metricKey])}
                    aria-valuemin={0}
                    aria-valuemax={comparisonMax}
                  >
                    <span
                      className={row.eligible ? 'dashboard-bar' : 'dashboard-bar dashboard-bar--pending'}
                      style={{ '--dashboard-bar-width': `${width}%` } as CSSProperties}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <section className="card dashboard-panel dashboard-panel--quality">
          <div className="dashboard-panel__header">
            <div>
              <span className="dashboard-panel__eyebrow">Chất lượng dữ liệu</span>
              <h3>Telemetry & pipeline</h3>
            </div>
            <span className={`dashboard-failure-count ${data.pipeline.failures.total ? 'is-alert' : ''}`}>
              {data.pipeline.failures.total} lỗi
            </span>
          </div>
          <dl className="dashboard-quality-grid">
            <div><dt>Sự kiện pipeline</dt><dd>{formatInteger(data.pipeline.total_events)}</dd></div>
            <div><dt>Video mới nhất</dt><dd>{formatInteger(data.data_quality.latest_video_count)}</dd></div>
            <div><dt>Snapshot bất thường</dt><dd>{formatInteger(data.data_quality.anomaly_count)}</dd></div>
            <div><dt>Dòng log lỗi định dạng</dt><dd>{formatInteger(data.data_quality.malformed_quality_lines)}</dd></div>
            <div><dt>Retention 2s có dữ liệu</dt><dd>{formatInteger(data.overview.data_quality?.with_retention_2s ?? 0)}</dd></div>
            <div><dt>Retention 6s có dữ liệu</dt><dd>{formatInteger(data.overview.data_quality?.with_retention_6s ?? 0)}</dd></div>
            <div><dt>Watch time theo view</dt><dd>{decimalFormatter.format(data.overview.data_quality?.watch_time_view_coverage ?? 0)}%</dd></div>
          </dl>
          <div className="dashboard-stage-list">
            <span className="dashboard-small-title">Lỗi theo stage</span>
            {data.pipeline.failures.by_stage.length === 0 ? (
              <p className="dashboard-success-copy">
                <CheckCircle2 size={16} aria-hidden="true" /> Không ghi nhận lỗi trong phạm vi lọc.
              </p>
            ) : (
              data.pipeline.failures.by_stage.slice(0, 6).map((item) => (
                <div className="dashboard-stage" key={item.value}>
                  <span>{item.value}</span>
                  <strong>{item.count}</strong>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      <section className="card dashboard-panel">
        <div className="dashboard-panel__header">
          <div>
            <span className="dashboard-panel__eyebrow">Diễn biến theo ngày</span>
            <h3>Giữ chân và hoàn thành</h3>
          </div>
          <span className="dashboard-panel__hint">Snapshot mới nhất · múi giờ Việt Nam</span>
        </div>
        <div className="dashboard-table-wrap">
          <table className="dashboard-table">
            <thead>
              <tr>
                <th>Ngày đo</th><th>Video</th><th>View</th><th>Thời gian xem</th><th>Xem hết</th><th>Giữ chân 6s</th><th>Rơi 2s→6s</th><th>Chia sẻ / 1.000</th>
              </tr>
            </thead>
            <tbody>
              {data.trends.length === 0 && (
                <tr><td colSpan={8} className="dashboard-table-empty">Chưa có dữ liệu theo ngày.</td></tr>
              )}
              {data.trends.slice(-14).reverse().map((row) => (
                <tr key={row.date}>
                  <td>{row.date}</td>
                  <td>{formatInteger(row.sample_size)}</td>
                  <td>{formatInteger(row.total_views)}</td>
                  <td>{decimalFormatter.format(row.median_watch_percentage)}%</td>
                  <td>{decimalFormatter.format(row.median_watched_full_rate)}%</td>
                  <td>{decimalFormatter.format(row.median_retention_6s)}%</td>
                  <td>{decimalFormatter.format(row.median_retention_drop_2s_to_6s)} điểm</td>
                  <td>{decimalFormatter.format(row.shares_per_1000)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card dashboard-panel">
        <div className="dashboard-panel__header">
          <div>
            <span className="dashboard-panel__eyebrow">Video dẫn đầu</span>
            <h3>Top 10 theo lượt xem</h3>
          </div>
          <span className="dashboard-panel__hint">Dùng để tìm pattern, không tự kết luận khi chưa đủ mẫu</span>
        </div>
        <div className="dashboard-table-wrap">
          <table className="dashboard-table dashboard-table--videos">
            <thead>
              <tr>
                <th>Video</th><th>Kênh</th><th>Nội dung</th><th>Hook</th><th>Mood nhạc</th><th>View</th><th>Xem hết</th><th>Chia sẻ / 1.000</th>
              </tr>
            </thead>
            <tbody>
              {data.top_videos.length === 0 && (
                <tr><td colSpan={8} className="dashboard-table-empty">Chưa có video để xếp hạng.</td></tr>
              )}
              {data.top_videos.map((video) => (
                <tr key={`${video.channel_id}-${video.video_id}`}>
                  <td className="dashboard-video-title" title={video.title || video.video_id}>{video.title || video.video_id}</td>
                  <td>@{video.channel_id}</td>
                  <td>{video.story_type}</td>
                  <td>{video.hook_type}</td>
                  <td>{video.music_mood}</td>
                  <td>{formatInteger(video.views)}</td>
                  <td>{decimalFormatter.format(video.median_watched_full_rate)}%</td>
                  <td>{decimalFormatter.format(video.shares_per_1000)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card dashboard-panel">
        <div className="dashboard-panel__header">
          <div>
            <span className="dashboard-panel__eyebrow">Chẩn đoán vận hành</span>
            <h3>Lỗi pipeline gần đây</h3>
          </div>
          <span className="dashboard-panel__hint">Tối đa 20 lỗi mới nhất</span>
        </div>
        <div className="dashboard-table-wrap">
          <table className="dashboard-table dashboard-table--errors">
            <thead>
              <tr>
                <th>Thời gian</th><th>Pipeline</th><th>Kênh</th><th>Stage</th><th>Mã lỗi</th><th>Thử lại</th><th>Thông báo</th>
              </tr>
            </thead>
            <tbody>
              {data.pipeline.failures.recent.length === 0 && (
                <tr><td colSpan={7} className="dashboard-table-empty">Không có lỗi trong phạm vi lọc.</td></tr>
              )}
              {data.pipeline.failures.recent.map((failure, index) => (
                <tr key={`${failure.ts}-${failure.item_id}-${index}`}>
                  <td>{formatTimestamp(failure.ts)}</td>
                  <td>{failure.pipeline}</td>
                  <td>{failure.channel_id || '-'}</td>
                  <td><span className="dashboard-code">{failure.stage}</span></td>
                  <td><span className="dashboard-code dashboard-code--danger">{failure.error_code}</span></td>
                  <td>{failure.retryable ? 'Có' : 'Không'}</td>
                  <td className="dashboard-error-message" title={failure.message}>{failure.message || '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
