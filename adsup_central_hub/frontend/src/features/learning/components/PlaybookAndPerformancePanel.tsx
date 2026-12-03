import {
  CheckCircle2,
  Clock,
  Layers,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  TrendingDown,
  TrendingUp,
  XCircle,
  Zap,
} from 'lucide-react';
import { SOURCE_LABELS, type ChannelLearningItem } from '../types';

interface PlaybookAndPerformancePanelProps {
  current: ChannelLearningItem;
  busyAction: string;
  editedLessonsText: string;
  onChangeEditedLessons: (text: string) => void;
  onToggleMode: () => void;
  onToggleEnabled: () => void;
  onRunCritic: () => void;
  onRollback: () => void;
  onApprove: () => void;
  onReject: () => void;
}

export function PlaybookAndPerformancePanel({
  current,
  busyAction,
  editedLessonsText,
  onChangeEditedLessons,
  onToggleMode,
  onToggleEnabled,
  onRunCritic,
  onRollback,
  onApprove,
  onReject,
}: PlaybookAndPerformancePanelProps) {
  return (
    <>
      {/* Control Strip */}
      <div
        style={{
          background: '#fff',
          padding: '14px 18px',
          borderRadius: 12,
          border: '1px solid #e2e8f0',
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 12,
        }}
      >
        <div>
          <div style={{ fontSize: 17, fontWeight: 700, color: '#0f172a' }}>
            {current.display_name}{' '}
            <span style={{ fontWeight: 400, color: '#64748b', fontSize: 14 }}>({current.channel_id})</span>
          </div>
          <div style={{ fontSize: 13, color: '#475569', marginTop: 2 }}>
            {current.total_videos} video tháng này · Khớp kịch bản gốc: {current.matched_videos} · Trung vị:{' '}
            <strong>{Math.round(current.median_views).toLocaleString()} views</strong> · Điểm:{' '}
            <strong>{current.median_score}/100</strong>
          </div>
          {current.active_playbook && (
            <div
              style={{
                fontSize: 12,
                marginTop: 4,
                color: current.active_playbook.learning_status === 'observe_only' ? '#b45309' : '#047857',
                fontWeight: 500,
              }}
            >
              {current.active_playbook.learning_status === 'observe_only'
                ? `👀 Đang quan sát (${current.active_playbook.valid_sample_size ?? 0}/30 mẫu đúng chủ đề) — ở chế độ Tự động sẽ tự bật bơm Prompt ngay khi đạt đủ 30 video.`
                : `✅ Đủ mẫu thật (${current.active_playbook.valid_sample_size ?? current.total_videos} video đúng chủ đề · tối đa 3 quy tắc · hạn dùng ${(current.active_playbook.expires_at || '').slice(0, 10) || '14 ngày'}).`}
            </div>
          )}
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <button
            type="button"
            disabled={!!busyAction}
            onClick={onToggleMode}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 5,
              padding: '7px 12px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: current.mode === 'full_auto' ? '#ecfdf5' : '#eef2ff',
              color: current.mode === 'full_auto' ? '#065f46' : '#3730a3',
              fontWeight: 600,
              fontSize: 13,
              cursor: 'pointer',
            }}
          >
            {current.mode === 'full_auto' ? <Zap size={14} /> : <ShieldCheck size={14} />}
            {current.mode === 'full_auto' ? 'Chế độ: Tự động hoàn toàn' : 'Chế độ: Bán tự động'}
          </button>

          <button
            type="button"
            disabled={!!busyAction}
            onClick={onToggleEnabled}
            style={{
              padding: '7px 12px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: current.enabled ? '#f0fdf4' : '#f8fafc',
              color: current.enabled ? '#166534' : '#64748b',
              fontWeight: 600,
              fontSize: 13,
              cursor: 'pointer',
            }}
          >
            {current.enabled ? '🟢 Đang bơm Prompt' : '⚪ Đang tắt Prompt'}
          </button>

          <button
            type="button"
            disabled={!!busyAction}
            onClick={onRunCritic}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 14px',
              borderRadius: 8,
              border: 'none',
              background: '#4f46e5',
              color: '#fff',
              fontWeight: 600,
              fontSize: 13,
              cursor: 'pointer',
            }}
          >
            <Sparkles size={14} />
            {busyAction === 'critic' ? 'Đang phân tích...' : 'Chạy AI Tự Học kênh này'}
          </button>

          {current.versions.length >= 2 && (
            <button
              type="button"
              disabled={!!busyAction}
              onClick={onRollback}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                padding: '7px 12px',
                borderRadius: 8,
                border: '1px solid #fca5a5',
                background: '#fff',
                color: '#b91c1c',
                fontWeight: 600,
                fontSize: 13,
                cursor: 'pointer',
              }}
            >
              <RotateCcw size={14} />
              Rollback
            </button>
          )}
        </div>
      </div>

      {/* Pending Playbook Approval Card (Semi-Auto) */}
      {current.pending_playbook && (
        <div
          style={{
            background: '#fffbeb',
            border: '2px solid #f59e0b',
            borderRadius: 12,
            padding: 18,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
            <div>
              <h2 style={{ margin: 0, fontSize: 16, color: '#92400e' }}>
                📝 Đề xuất Playbook mới (v{current.pending_playbook.proposed_version}) — Chờ bạn duyệt
              </h2>
              <div style={{ fontSize: 12, color: '#b45309', marginTop: 2 }}>
                Model: {current.pending_playbook.model_used} · Phân tích từ {current.pending_playbook.sample_size} video ·{' '}
                {current.pending_playbook.created_at}
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                disabled={!!busyAction}
                onClick={onApprove}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '8px 16px',
                  borderRadius: 8,
                  border: 'none',
                  background: '#16a34a',
                  color: '#fff',
                  fontWeight: 700,
                  cursor: 'pointer',
                }}
              >
                <CheckCircle2 size={16} />
                Duyệt & Áp Dụng Ngay
              </button>
              <button
                type="button"
                disabled={!!busyAction}
                onClick={onReject}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '8px 14px',
                  borderRadius: 8,
                  border: '1px solid #cbd5e1',
                  background: '#fff',
                  color: '#475569',
                  fontWeight: 600,
                  cursor: 'pointer',
                }}
              >
                <XCircle size={16} />
                Bỏ qua
              </button>
            </div>
          </div>

          {current.pending_playbook.summary && (
            <p style={{ margin: '12px 0 10px', fontSize: 14, color: '#1e293b' }}>
              <strong>Tóm tắt AI:</strong> {current.pending_playbook.summary}
            </p>
          )}

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12, marginBottom: 12 }}>
            <div style={{ background: '#fff', padding: 12, borderRadius: 8, border: '1px solid #fde68a' }}>
              <strong style={{ color: '#15803d', fontSize: 13 }}>✅ NÊN LÀM</strong>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 13, color: '#334155' }}>
                {(current.pending_playbook.do_rules || []).map((r, i) => (
                  <li key={i} style={{ marginBottom: 4 }}>{r}</li>
                ))}
              </ul>
            </div>
            <div style={{ background: '#fff', padding: 12, borderRadius: 8, border: '1px solid #fde68a' }}>
              <strong style={{ color: '#b91c1c', fontSize: 13 }}>⛔ CẦN TRÁNH</strong>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 13, color: '#334155' }}>
                {(current.pending_playbook.avoid_rules || []).map((r, i) => (
                  <li key={i} style={{ marginBottom: 4 }}>{r}</li>
                ))}
              </ul>
            </div>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: 13, fontWeight: 600, color: '#78350f', marginBottom: 6 }}>
              Các dòng bài học sẽ bơm vào Prompt cho ChatGPT / Gemini (bạn có thể sửa trực tiếp trước khi bấm Duyệt):
            </label>
            <textarea
              value={editedLessonsText}
              onChange={(e) => onChangeEditedLessons(e.target.value)}
              rows={5}
              style={{
                width: '100%',
                padding: 10,
                borderRadius: 8,
                border: '1px solid #fcd34d',
                fontSize: 13,
                fontFamily: 'inherit',
                boxSizing: 'border-box',
              }}
            />
          </div>
        </div>
      )}

      {/* Active Playbook */}
      <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 18 }}>
        <h2 style={{ margin: '0 0 10px', fontSize: 16, color: '#0f172a' }}>
          📚 Playbook đang áp dụng cho toàn bộ nguồn{' '}
          {current.active_version > 0 ? `(v${current.active_version})` : '(Chưa kích hoạt)'}
        </h2>
        {current.active_playbook ? (
          <div>
            {current.active_playbook.summary && (
              <p style={{ margin: '0 0 10px', fontSize: 14, color: '#334155' }}>{current.active_playbook.summary}</p>
            )}
            <ul style={{ margin: 0, paddingLeft: 20, fontSize: 13, color: '#1e293b' }}>
              {(current.active_playbook.prompt_lessons || []).map((lesson, idx) => (
                <li key={idx} style={{ marginBottom: 5 }}>{lesson}</li>
              ))}
            </ul>
            {current.active_playbook.source_advice && (
              <div style={{ marginTop: 10, padding: '8px 12px', borderRadius: 8, background: '#f8fafc', fontSize: 13, color: '#334155' }}>
                <strong>Nhận xét nguồn nội dung:</strong> {current.active_playbook.source_advice}
              </div>
            )}
          </div>
        ) : (
          <p style={{ margin: 0, fontSize: 13, color: '#64748b' }}>
            Chưa có Playbook nào được duyệt cho kênh này. Hãy bấm <strong>Đồng bộ số liệu (:4000)</strong> rồi bấm{' '}
            <strong>Chạy AI Tự Học kênh này</strong>.
          </p>
        )}
      </div>

      {/* Source Breakdown & Best Posting Hours */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 16 }}>
        <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
          <h3 style={{ margin: '0 0 10px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6 }}>
            <Layers size={16} color="#2563eb" /> Hiệu suất theo loại nguồn
          </h3>
          {current.source_breakdown.length === 0 ? (
            <div style={{ fontSize: 13, color: '#64748b' }}>Chưa có dữ liệu đồng bộ.</div>
          ) : (
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #e2e8f0', color: '#64748b', textAlign: 'left' }}>
                  <th style={{ padding: '6px 4px' }}>Nguồn</th>
                  <th style={{ padding: '6px 4px' }}>Số bài</th>
                  <th style={{ padding: '6px 4px' }}>Median Views</th>
                  <th style={{ padding: '6px 4px' }}>Điểm</th>
                </tr>
              </thead>
              <tbody>
                {current.source_breakdown.map((s) => (
                  <tr key={s.source_type} style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '7px 4px', fontWeight: 600 }}>{SOURCE_LABELS[s.source_type] || s.source_type}</td>
                    <td style={{ padding: '7px 4px' }}>{s.count}</td>
                    <td style={{ padding: '7px 4px' }}>{Math.round(s.median_views).toLocaleString()}</td>
                    <td style={{ padding: '7px 4px', fontWeight: 600, color: '#4f46e5' }}>{s.median_score}/100</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
          <h3 style={{ margin: '0 0 10px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6 }}>
            <Clock size={16} color="#d97706" /> Khung giờ vàng đăng bài (30 ngày)
          </h3>
          {current.best_posting_hours.length === 0 ? (
            <div style={{ fontSize: 13, color: '#64748b' }}>Chưa có dữ liệu khung giờ.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {current.best_posting_hours.map((h) => (
                <div
                  key={h.hour}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    padding: '8px 10px',
                    borderRadius: 8,
                    background: '#f8fafc',
                    fontSize: 13,
                  }}
                >
                  <strong>{String(h.hour).padStart(2, '0')}:00</strong>
                  <span>{h.count} video</span>
                  <span style={{ color: '#059669', fontWeight: 600 }}>TB {Math.round(h.avg_views).toLocaleString()} views</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Top 5 Win vs Bottom 5 Flop */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: 16 }}>
        <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
          <h3 style={{ margin: '0 0 10px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#15803d' }}>
            <TrendingUp size={16} /> Top 5 Video Thắng Đậm
          </h3>
          {current.top_videos.length === 0 ? (
            <div style={{ fontSize: 13, color: '#64748b' }}>Chưa có dữ liệu video.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {current.top_videos.map((v) => (
                <div key={v.video_id} style={{ padding: 10, borderRadius: 8, background: '#f0fdf4', border: '1px solid #bbf7d0', fontSize: 13 }}>
                  <div style={{ fontWeight: 600, color: '#0f172a' }}>{v.title || v.hook || '(Không tiêu đề)'}</div>
                  <div style={{ fontSize: 12, color: '#475569', marginTop: 4 }}>
                    {SOURCE_LABELS[v.source_type] || v.source_type} · <strong>{v.views.toLocaleString()}</strong> views ·{' '}
                    {v.likes} likes · {v.shares} shares · Điểm <strong>{v.performance_score}</strong>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
          <h3 style={{ margin: '0 0 10px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#b91c1c' }}>
            <TrendingDown size={16} /> Bottom 5 Video Hiệu Suất Thấp
          </h3>
          {current.bottom_videos.length === 0 ? (
            <div style={{ fontSize: 13, color: '#64748b' }}>Chưa có dữ liệu video.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {current.bottom_videos.map((v) => (
                <div key={v.video_id} style={{ padding: 10, borderRadius: 8, background: '#fef2f2', border: '1px solid #fecaca', fontSize: 13 }}>
                  <div style={{ fontWeight: 600, color: '#0f172a' }}>{v.title || v.hook || '(Không tiêu đề)'}</div>
                  <div style={{ fontSize: 12, color: '#475569', marginTop: 4 }}>
                    {SOURCE_LABELS[v.source_type] || v.source_type} · <strong>{v.views.toLocaleString()}</strong> views ·{' '}
                    {v.likes} likes · {v.shares} shares · Điểm <strong>{v.performance_score}</strong>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
