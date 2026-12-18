import {
  Check,
  ExternalLink,
  Play,
  PlaySquare,
  Search,
  Settings2,
  Square,
  Terminal,
  Trash2,
} from 'lucide-react';
import { EDIT_MODES_CATALOG } from '../../../components/editors/editModesCatalog';
import type { YouTubeSourceRecord } from '../../../api/youtubeApi';
import { BATCH_PRESETS, LOOKBACK_PRESETS } from '../types';
import type { YouTubeController } from '../useYouTubeController';

interface YouTubeSourceCardProps {
  src: YouTubeSourceRecord;
  ctrl: YouTubeController;
}

export default function YouTubeSourceCard({ src, ctrl }: YouTubeSourceCardProps) {
  const isAllChannels = !src.target_channels || src.target_channels.length === 0;
  const effectiveTargets = isAllChannels ? ctrl.allChannels : src.target_channels;
  const preview = ctrl.previewsBySource[src.id];
  const isEditingCh = ctrl.editingChannelsId === src.id;
  const isSelected = ctrl.selectedSourceIds.includes(src.id);
  const srcRunning = ctrl.isSourceRunning(src);
  const srcWorker = ctrl.workerBySourceId.get(src.id);
  const srcPid = srcWorker?.pid ?? src.worker_pid ?? null;
  const sourceLimit = ctrl.getSourceLimit(src);

  return (
    <article
      className={`yt-source-card ${isSelected ? 'yt-source-card--selected' : ''} ${!src.is_active ? 'yt-source-card--paused' : ''}`}
    >
      <div className="yt-source-card__top">
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: '0.35rem', minWidth: 0 }}>
          <label
            className="yt-source-select-label"
            htmlFor={`yt-src-check-${src.id}`}
            title={isSelected ? `Bỏ chọn nguồn ${src.name}` : `Chọn nguồn ${src.name} để chạy đa luồng`}
          >
            <input
              id={`yt-src-check-${src.id}`}
              type="checkbox"
              className="yt-checkbox yt-source-select-checkbox"
              checked={isSelected}
              onChange={() => ctrl.toggleSelectSource(src.id)}
              aria-label={`Chọn nguồn ${src.name} chạy đa luồng`}
            />
          </label>

          <div className="yt-source-card__meta">
            <div className="yt-source-card__name">
              <PlaySquare size={16} color="#dc2626" />
              <span>{src.name}</span>
              {srcRunning && (
                <span className="yt-badge yt-badge--all">
                  <span className="yt-live-dot" /> Đang chạy luồng riêng{srcPid ? ` (PID ${srcPid})` : ''}
                </span>
              )}
              {!srcRunning && isSelected && (
                <span className="yt-badge yt-badge--all">Đã chọn chạy đa luồng</span>
              )}
              <span className={`yt-badge ${isAllChannels ? 'yt-badge--all' : 'yt-badge--blue'}`}>
                {isAllChannels
                  ? `Tất cả ${ctrl.allChannels.length} kênh`
                  : `${src.target_channels.length} kênh riêng`}
              </span>
              <span
                className={`yt-badge ${
                  src.distribution_mode === 'auto_route' ? 'yt-badge--blue' : 'yt-badge--red'
                }`}
              >
                {src.distribution_mode === 'broadcast'
                  ? 'Up cùng video lên mọi kênh'
                  : src.distribution_mode === 'auto_route'
                    ? 'Tự chia theo đúng chủ đề kênh'
                    : 'Chia đều luân phiên'}
              </span>
            </div>

            <a
              href={src.channel_url}
              target="_blank"
              rel="noreferrer"
              className="yt-source-card__url"
            >
              {src.channel_url} <ExternalLink size={11} style={{ verticalAlign: '-1px' }} />
            </a>

            <div className="yt-badges">
              <span className="yt-badge">
                {src.lookback_days > 0
                  ? `Trong ${src.lookback_days} ngày`
                  : 'Thuần theo số lượng (không giới hạn ngày)'}
              </span>
              <span className="yt-badge">
                Edit:{' '}
                {src.edit_mode === 'auto'
                  ? 'Hook + Tiếng gốc (Theo Studio)'
                  : EDIT_MODES_CATALOG.find((m) => m.id === src.edit_mode)?.shortName || src.edit_mode}
              </span>
              <span className="yt-badge yt-badge--all">
                Đã lấy: {src.completed_total || 0} bài cũ (tự bỏ qua)
              </span>
            </div>
          </div>
        </div>

        <div className="yt-source-card__actions">
          <button
            type="button"
            className="btn btn-ghost"
            disabled={ctrl.previewingId === src.id}
            onClick={() => void ctrl.handlePreview(src)}
          >
            <Search size={14} />
            {ctrl.previewingId === src.id ? 'Đang quét YT...' : `Xem trước ${sourceLimit} bài mới`}
          </button>

          {srcRunning ? (
            <>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => ctrl.openLogForSource(src.id)}
              >
                <Terminal size={14} /> Xem log luồng này
              </button>
              <button
                type="button"
                className="btn btn-danger"
                onClick={() => void ctrl.handleStop(src.id, src.name)}
              >
                <Square size={14} /> Dừng luồng này
              </button>
            </>
          ) : (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() =>
                void ctrl.handleRunOnce({
                  sourceId: src.id,
                  limit: sourceLimit,
                  limitMode: 'per_source',
                  stayOnCurrentTab: ctrl.runningCount > 0,
                })
              }
            >
              <Play size={14} /> Lấy tiếp {sourceLimit} bài mới
            </button>
          )}

          <button
            type="button"
            className="btn btn-ghost"
            aria-expanded={isEditingCh}
            onClick={() => ctrl.setEditingChannelsId(isEditingCh ? null : src.id)}
          >
            <Settings2 size={14} /> Cài đặt nâng cao
          </button>

          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => void ctrl.handleUpdateSourceField(src, { is_active: !src.is_active })}
          >
            {src.is_active ? 'Tạm dừng' : 'Bật lại'}
          </button>

          <button
            type="button"
            className="btn btn-ghost"
            style={{ color: '#dc2626' }}
            aria-label={`Xóa nguồn ${src.name}`}
            onClick={() => void ctrl.handleDeleteSource(src)}
          >
            <Trash2 size={14} />
          </button>
        </div>
      </div>

      {/* Inline batch count + target channel picker */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '10px',
          padding: '10px 12px',
          borderRadius: '10px',
          background: '#f8fafc',
          border: '1px solid #e2e8f0',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
          <span style={{ fontSize: '12px', fontWeight: 700, color: '#334155' }}>
            Số video MỚI cần lấy:
          </span>
          <input
            type="number"
            min={1}
            max={200}
            aria-label={`Số video mới mỗi lượt cho ${src.name}`}
            className="form-input"
            style={{ width: '74px', padding: '4px 8px', fontWeight: 800 }}
            value={sourceLimit}
            onChange={(e) => ctrl.setDraftLimitForSource(src.id, Number(e.target.value) || 1)}
            onBlur={() => void ctrl.handleSetSourceLimit(src, sourceLimit)}
          />
          {BATCH_PRESETS.map((n) => (
            <button
              key={n}
              type="button"
              className={`yt-choice-pill ${sourceLimit === n ? 'active' : ''}`}
              onClick={() => void ctrl.handleSetSourceLimit(src, n)}
            >
              {n} bài
            </button>
          ))}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '5px', flexWrap: 'wrap' }}>
          <span style={{ fontSize: '12px', fontWeight: 700, color: '#334155' }}>Kênh đăng:</span>
          <button
            type="button"
            className={`yt-choice-pill ${isAllChannels ? 'active' : ''}`}
            onClick={() => void ctrl.handleSetAllChannelsForSource(src)}
          >
            Trộn đều tất cả ({ctrl.allChannels.length})
          </button>
          {ctrl.allChannels.map((ch) => {
            const checked =
              !isAllChannels &&
              src.target_channels.some((c) => c.toLowerCase() === ch.toLowerCase());
            return (
              <button
                key={ch}
                type="button"
                className={`yt-ch-chip ${checked ? 'selected' : ''}`}
                onClick={() => void ctrl.handleToggleTargetChannelForSource(src, ch)}
              >
                {checked && <Check size={11} />} @{ch}
              </button>
            );
          })}
        </div>
      </div>

      {/* Balanced per-channel count strip */}
      <div className="yt-balance-strip">
        <strong>Phân bổ đã dựng theo kênh:</strong>
        {effectiveTargets.map((ch) => (
          <span key={ch} className="yt-balance-chip">
            @{ch}: {src.completed_by_channel?.[ch.toLowerCase()] || 0}
          </span>
        ))}
      </div>

      {/* Expandable advanced settings */}
      {isEditingCh && (
        <div className="yt-channel-picker" style={{ flexDirection: 'column', gap: '0.6rem' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
            <span style={{ fontSize: '0.78rem', fontWeight: 700, color: '#334155' }}>
              Chế độ lọc thời gian &amp; phân phối cho &ldquo;{src.name}&rdquo;:
            </span>
            <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
              {LOOKBACK_PRESETS.map((p) => (
                <button
                  key={p.days}
                  type="button"
                  className={`yt-choice-pill ${src.lookback_days === p.days ? 'active' : ''}`}
                  onClick={() => void ctrl.handleUpdateSourceField(src, { lookback_days: p.days })}
                >
                  {p.days === 0 ? 'Không giới hạn ngày' : p.label}
                </button>
              ))}
              <button
                type="button"
                className={`yt-choice-pill ${src.distribution_mode === 'round_robin' ? 'active' : ''}`}
                onClick={() => void ctrl.handleUpdateSourceField(src, { distribution_mode: 'round_robin' })}
              >
                Trộn đều (không trùng kênh)
              </button>
              <button
                type="button"
                className={`yt-choice-pill ${src.distribution_mode === 'auto_route' ? 'active' : ''}`}
                onClick={() => void ctrl.handleUpdateSourceField(src, { distribution_mode: 'auto_route' })}
                title="Tự động phân tích tiêu đề video để đẩy vào đúng kênh chuyên ngành"
              >
                Tự chia theo đúng chủ đề kênh
              </button>
              <button
                type="button"
                className={`yt-choice-pill ${src.distribution_mode === 'broadcast' ? 'active' : ''}`}
                onClick={() => void ctrl.handleUpdateSourceField(src, { distribution_mode: 'broadcast' })}
              >
                Up cùng video lên tất cả
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Live Shorts Preview */}
      {preview && (
        <div className="yt-preview-box">
          <div className="yt-preview-summary">
            <span>
              Kết quả quét <strong>{preview.channel_name}</strong>:{' '}
              đã bỏ qua <strong>{preview.already_done_count} bài cũ</strong> →{' '}
              <strong style={{ color: '#047857' }}>{preview.ready_count} bài MỚI tiếp theo sẵn sàng dựng</strong>{' '}
              (tổng quét {preview.scanned_total} mục)
            </span>
            <button
              type="button"
              className="btn btn-ghost"
              style={{ padding: '0.2rem 0.55rem', fontSize: '0.75rem' }}
              onClick={() => ctrl.clearPreviewForSource(src.id)}
            >
              Ẩn xem trước
            </button>
          </div>

          <div className="yt-preview-grid">
            {preview.items.map((item) => (
              <div
                key={item.video_id}
                className={`yt-preview-item ${item.status === 'already_done' ? 'yt-preview-item--done' : ''}`}
              >
                <img
                  src={item.thumbnail}
                  alt={item.title}
                  className="yt-preview-thumb"
                  loading="lazy"
                />
                <div className="yt-preview-info">
                  <a
                    href={item.url}
                    target="_blank"
                    rel="noreferrer"
                    className="yt-preview-title"
                    title={item.title}
                  >
                    {item.title}
                  </a>
                  <div className="yt-preview-meta">
                    {item.upload_date || 'Gần đây'} · {Math.round(item.duration || 0)}s
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px' }}>
                    <span
                      className={`yt-badge ${item.status === 'ready' ? 'yt-badge--all' : ''}`}
                      style={{ fontSize: '0.67rem', padding: '1px 6px' }}
                      title={item.route_reason || undefined}
                    >
                      {item.status === 'ready'
                        ? 'Sẵn sàng'
                        : item.status === 'skip_ad'
                          ? 'Bỏ qua (QC/PR)'
                          : 'Đã làm'}
                    </span>
                    {item.planned_channels.map((ch) => (
                      <span
                        key={ch}
                        className="yt-badge yt-badge--blue"
                        style={{ fontSize: '0.67rem', padding: '1px 6px' }}
                        title={item.route_reason || undefined}
                      >
                        → @{ch}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </article>
  );
}
