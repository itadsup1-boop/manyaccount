import { Check, CheckCircle2, Play, RefreshCw, Square, Terminal } from 'lucide-react';
import { BATCH_PRESETS, formatPerSourceShare } from '../types';
import type { YouTubeController } from '../useYouTubeController';

interface YouTubePipelineTabProps {
  ctrl: YouTubeController;
}

export default function YouTubePipelineTab({ ctrl }: YouTubePipelineTabProps) {
  const displayedLogs =
    ctrl.activeLogSourceId === 'ALL'
      ? ctrl.logs
      : ctrl.workerBySourceId.get(ctrl.activeLogSourceId)?.logs || [];

  return (
    <section className="yt-card">
      <div className="yt-card__head">
        <div>
          <h2 className="yt-card__title">
            <Terminal size={17} color="#dc2626" /> Điều khiển Đa Luồng YouTube Shorts
          </h2>
          <p className="yt-card__sub">
            Mỗi kênh YouTube chạy bằng 1 tiến trình độc lập song song — bật thêm hoặc dừng riêng từng nguồn bất kỳ lúc nào.
          </p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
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
            {ctrl.selectedIdleCount === 0
              ? 'Các nguồn đã chọn đang chạy'
              : ctrl.selectedIdleCount > 1
                ? `Chạy đa luồng ${ctrl.selectedIdleCount} nguồn riêng biệt`
                : 'Chạy 1 luồng riêng'}
          </button>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.8rem', fontWeight: 700, color: '#334155' }}>
            Lặp mỗi
            <input
              type="number"
              min={15}
              max={720}
              value={ctrl.intervalMin}
              onChange={(e) => ctrl.setIntervalMin(Math.max(15, Number(e.target.value) || 60))}
              className="form-input"
              style={{ width: '74px', padding: '0.3rem 0.5rem' }}
            />
            phút
          </label>

          <button
            type="button"
            className="btn btn-primary"
            disabled={
              ctrl.selectedSourceIds.length === 0 ||
              ctrl.selectedIdleCount === 0 ||
              (ctrl.quickRunScope === 'custom' && ctrl.quickRunChannels.length === 0)
            }
            onClick={() => void ctrl.handleRunLoop()}
          >
            <RefreshCw size={15} /> Chạy lặp đa luồng
          </button>

          {ctrl.isRunning && (
            <button type="button" className="btn btn-danger" onClick={() => void ctrl.handleStop()}>
              <Square size={14} /> Dừng tất cả ({ctrl.runningCount || 1} luồng)
            </button>
          )}
        </div>
      </div>

      {/* Quick source selector, count & channel selector */}
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: '8px',
          padding: '10px 14px',
          borderRadius: '10px',
          background: '#f8fafc',
          border: '1px solid #e2e8f0',
          marginBottom: '12px',
        }}
      >
        {ctrl.sources.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px' }}>
            <span style={{ fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
              Nguồn YouTube chạy đa luồng ({ctrl.selectedSourceIds.length}/{ctrl.sources.length}):
            </span>
            <button
              type="button"
              className={`yt-choice-pill ${ctrl.allSourcesSelected ? 'active' : ''}`}
              onClick={ctrl.handleToggleSelectAllSources}
            >
              {ctrl.allSourcesSelected ? 'Bỏ chọn hết' : `Chọn tất cả (${ctrl.sources.length})`}
            </button>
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
                  {srcRunning && <span className="yt-live-dot" title="Đang chạy" />}
                  {isSel && <Check size={11} />} {src.name}
                </button>
              );
            })}
          </div>
        )}

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '8px' }}>
          <span style={{ fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
            Cách chia số bài:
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
                value={ctrl.quickRunLimit}
                onChange={(e) =>
                  ctrl.setQuickRunLimit(Math.max(1, Math.min(200, Number(e.target.value) || 10)))
                }
                className="form-input"
                style={{ width: '80px', padding: '4px 8px', fontWeight: 800 }}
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

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px' }}>
          <span style={{ fontSize: '12.5px', fontWeight: 700, color: '#334155' }}>
            Phân phối kênh lượt này:
          </span>
          <button
            type="button"
            className={`yt-choice-pill ${ctrl.quickRunScope === 'source' ? 'active' : ''}`}
            onClick={() => ctrl.setQuickRunScope('source')}
          >
            Theo cấu hình từng nguồn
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

      {/* Per-stream live monitor tabs */}
      {ctrl.workers.length > 0 && (
        <div className="yt-stream-bar" role="tablist" aria-label="Chọn luồng xem log">
          <button
            type="button"
            role="tab"
            aria-selected={ctrl.activeLogSourceId === 'ALL'}
            className={`yt-stream-pill ${ctrl.activeLogSourceId === 'ALL' ? 'active' : ''}`}
            onClick={() => ctrl.setActiveLogSourceId('ALL')}
          >
            Tất cả luồng gộp ({ctrl.workers.length})
          </button>

          {ctrl.workers.map((w) => {
            const isActiveTab = ctrl.activeLogSourceId === w.source_id;
            return (
              <div
                key={w.source_id}
                className={`yt-stream-pill ${w.is_running ? 'yt-stream-pill--running' : ''} ${isActiveTab ? 'active' : ''}`}
                role="tab"
                tabIndex={0}
                aria-selected={isActiveTab}
                onClick={() => ctrl.setActiveLogSourceId(w.source_id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    ctrl.setActiveLogSourceId(w.source_id);
                  }
                }}
              >
                {w.is_running ? <span className="yt-live-dot" /> : <CheckCircle2 size={12} />}
                <span>
                  {w.source_name}
                  {w.limit ? ` (${w.limit} bài)` : ''}
                </span>
                {w.is_running && (
                  <button
                    type="button"
                    className="yt-stream-stop-btn"
                    aria-label={`Dừng luồng ${w.source_name}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      void ctrl.handleStop(w.source_id, w.source_name);
                    }}
                  >
                    <Square size={9} /> Dừng
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}

      <div className="yt-log-box" role="log" aria-live="polite">
        {displayedLogs.length > 0
          ? displayedLogs.join('\n')
          : '[Hệ thống] Chưa có log cho luồng YouTube Shorts này.'}
      </div>
    </section>
  );
}
