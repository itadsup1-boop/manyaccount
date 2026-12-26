import { Check, Layers, Play, RefreshCw, Square } from 'lucide-react';
import { BATCH_PRESETS, formatPerSourceShare } from '../types';
import type { YouTubeController } from '../useYouTubeController';
import YouTubeAddSourceCard from './YouTubeAddSourceCard';
import YouTubeSourceCard from './YouTubeSourceCard';

interface YouTubeSourcesTabProps {
  ctrl: YouTubeController;
}

export default function YouTubeSourcesTab({ ctrl }: YouTubeSourcesTabProps) {
  return (
    <>
      <YouTubeAddSourceCard ctrl={ctrl} />

      <section className="yt-card">
        <div className="yt-card__head">
          <div>
            <h2 className="yt-card__title">
              <Layers size={17} color="#0f172a" /> Danh sách kênh YouTube Shorts đang cấu hình ({ctrl.sources.length})
            </h2>
            <p className="yt-card__sub">
              Mỗi nguồn bạn chọn chạy bằng <strong>1 luồng độc lập riêng biệt</strong> — có thể bật/tắt từng nguồn tự do mà không làm gián đoạn các nguồn khác.
            </p>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            {ctrl.runningCount > 0 && (
              <button type="button" className="btn btn-danger" onClick={() => void ctrl.handleStop()}>
                <Square size={14} /> Dừng tất cả ({ctrl.runningCount} luồng)
              </button>
            )}
            <button type="button" className="btn btn-ghost" onClick={() => void ctrl.fetchSources({ silent: true })}>
              <RefreshCw size={15} /> Làm mới
            </button>
          </div>
        </div>

        {/* Multi-source selection & independent multi-thread run toolbar */}
        {ctrl.sources.length > 0 && (
          <div className={`yt-multi-bar ${ctrl.selectedSourceIds.length === 0 ? 'yt-multi-bar--empty' : ''}`}>
            <div className="yt-multi-bar__row">
              <div className="yt-multi-bar__group">
                <label className="yt-checkbox-label" htmlFor="yt-select-all-sources">
                  <input
                    id="yt-select-all-sources"
                    ref={ctrl.selectAllRef}
                    type="checkbox"
                    className="yt-checkbox"
                    checked={ctrl.allSourcesSelected}
                    onChange={ctrl.handleToggleSelectAllSources}
                  />
                  <span>
                    Chọn nguồn chạy đa luồng ({ctrl.selectedSourceIds.length}/{ctrl.sources.length})
                  </span>
                </label>

                {ctrl.sources.map((src) => {
                  const isSel = ctrl.selectedSourceIds.includes(src.id);
                  const srcRunning = ctrl.isSourceRunning(src);
                  return (
                    <button
                      key={src.id}
                      type="button"
                      className={`yt-src-chip ${isSel ? 'selected' : ''}`}
                      onClick={() => ctrl.toggleSelectSource(src.id)}
                    >
                      {srcRunning && <span className="yt-live-dot" title="Luồng nguồn này đang chạy" />}
                      {isSel && <Check size={12} />} {src.name}
                      {!src.is_active ? ' (tạm dừng)' : ''}
                    </button>
                  );
                })}
              </div>

              <div className="yt-multi-bar__group">
                {ctrl.sources.some((s) => !s.is_active) && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    style={{ padding: '0.28rem 0.6rem', fontSize: '0.75rem' }}
                    onClick={ctrl.handleSelectActiveSources}
                  >
                    Chỉ chọn nguồn đang bật
                  </button>
                )}
                {ctrl.selectedSourceIds.length > 0 && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    style={{ padding: '0.28rem 0.6rem', fontSize: '0.75rem' }}
                    onClick={() => ctrl.setSelectedSourceIds([])}
                  >
                    Bỏ chọn
                  </button>
                )}
              </div>
            </div>

            <div className="yt-multi-bar__row">
              <div className="yt-multi-bar__group">
                <span style={{ fontSize: '0.78rem', fontWeight: 700, color: '#334155' }}>
                  Số bài cho các luồng:
                </span>
                <button
                  type="button"
                  className={`yt-choice-pill ${ctrl.limitMode === 'total' ? 'active' : ''}`}
                  onClick={() => ctrl.setLimitMode('total')}
                >
                  Chia đều tổng
                </button>
                <button
                  type="button"
                  className={`yt-choice-pill ${ctrl.limitMode === 'per_source' ? 'active' : ''}`}
                  onClick={() => ctrl.setLimitMode('per_source')}
                >
                  Mỗi luồng riêng
                </button>
                <button
                  type="button"
                  className={`yt-choice-pill ${ctrl.limitMode === 'source_default' ? 'active' : ''}`}
                  onClick={() => ctrl.setLimitMode('source_default')}
                >
                  Theo từng thẻ
                </button>

                {ctrl.limitMode !== 'source_default' && (
                  <>
                    <input
                      type="number"
                      min={1}
                      max={200}
                      aria-label="Số video mới cho các luồng YouTube đã chọn"
                      className="form-input"
                      style={{ width: '76px', padding: '4px 8px', fontWeight: 800, background: '#ffffff' }}
                      value={ctrl.quickRunLimit}
                      onChange={(e) =>
                        ctrl.setQuickRunLimit(Math.max(1, Math.min(200, Number(e.target.value) || 1)))
                      }
                    />
                    {BATCH_PRESETS.map((n) => (
                      <button
                        key={n}
                        type="button"
                        className={`yt-choice-pill ${ctrl.quickRunLimit === n ? 'active' : ''}`}
                        onClick={() => ctrl.setQuickRunLimit(n)}
                      >
                        {n} bài
                      </button>
                    ))}
                  </>
                )}
                <span className="yt-multi-hint">
                  {formatPerSourceShare(ctrl.quickRunLimit, ctrl.selectedSourceIds.length, ctrl.limitMode)}
                </span>
              </div>

              <button
                type="button"
                className="btn btn-success"
                disabled={
                  ctrl.selectedSourceIds.length === 0 ||
                  ctrl.selectedIdleCount === 0 ||
                  (ctrl.quickRunScope === 'custom' && ctrl.quickRunChannels.length === 0)
                }
                onClick={() => void ctrl.handleRunMultiSelected()}
              >
                <Play size={15} />
                {ctrl.selectedSourceIds.length === 0
                  ? 'Tick chọn nguồn để chạy'
                  : ctrl.selectedIdleCount === 0
                    ? `Tất cả ${ctrl.selectedSourceIds.length} luồng đã chọn đang chạy`
                    : ctrl.selectedIdleCount === 1
                      ? 'Chạy 1 luồng riêng'
                      : `Chạy đa luồng ${ctrl.selectedIdleCount} nguồn riêng biệt`}
              </button>
            </div>

            <div className="yt-multi-bar__row">
              <div className="yt-multi-bar__group">
                <span style={{ fontSize: '0.76rem', fontWeight: 700, color: '#475569' }}>
                  Kênh TikTok nhận bài:
                </span>
                <button
                  type="button"
                  className={`yt-choice-pill ${ctrl.quickRunScope === 'source' ? 'active' : ''}`}
                  onClick={() => ctrl.setQuickRunScope('source')}
                >
                  Theo từng nguồn
                </button>
                <button
                  type="button"
                  className={`yt-choice-pill ${ctrl.quickRunScope === 'all' ? 'active' : ''}`}
                  onClick={() => ctrl.setQuickRunScope('all')}
                >
                  Trộn đều tất cả ({ctrl.allChannels.length} kênh)
                </button>
                <button
                  type="button"
                  className={`yt-choice-pill ${ctrl.quickRunScope === 'custom' ? 'active' : ''}`}
                  onClick={() => ctrl.setQuickRunScope('custom')}
                >
                  Chọn riêng kênh
                </button>

                {ctrl.quickRunScope === 'custom' &&
                  ctrl.allChannels.map((ch) => {
                    const sel = ctrl.quickRunChannels.includes(ch);
                    return (
                      <button
                        key={ch}
                        type="button"
                        className={`yt-ch-chip ${sel ? 'selected' : ''}`}
                        onClick={() =>
                          ctrl.setQuickRunChannels((prev) =>
                            prev.includes(ch) ? prev.filter((x) => x !== ch) : [...prev, ch],
                          )
                        }
                      >
                        {sel && <Check size={11} />} @{ch}
                      </button>
                    );
                  })}
              </div>
            </div>
          </div>
        )}

        {ctrl.loading && ctrl.sources.length === 0 ? (
          <div style={{ padding: '1.5rem', textAlign: 'center', color: '#64748b' }}>
            Đang tải danh sách nguồn YouTube...
          </div>
        ) : ctrl.sources.length === 0 ? (
          <div
            style={{
              padding: '2rem 1rem',
              textAlign: 'center',
              borderRadius: '12px',
              background: '#f8fafc',
              border: '1px dashed #cbd5e1',
              color: '#475569',
            }}
          >
            Chưa có kênh YouTube nào. Hãy dán link kênh YouTube vào ô phía trên để hệ thống vào tab{' '}
            <strong>/shorts</strong> tải video mới và chia đều cho toàn bộ kênh của bạn!
          </div>
        ) : (
          <div className="yt-source-list">
            {ctrl.sources.map((src) => (
              <YouTubeSourceCard key={src.id} src={src} ctrl={ctrl} />
            ))}
          </div>
        )}
      </section>
    </>
  );
}
