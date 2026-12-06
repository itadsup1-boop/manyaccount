import { CheckCircle2, Clapperboard, Film, Play, Search, XCircle } from 'lucide-react';
import {
  KIND_STYLE,
  PLAN_STATUS_LABEL,
  REASON_LABEL,
  type ImportResult,
  type MediaPlan,
  type RenderFinalMeta,
  type RenderPreviewMeta,
} from './types';

interface ImportResultCardProps {
  result: ImportResult;
  resultRef: React.RefObject<HTMLDivElement | null>;
  planBusy: string;
  planError: string;
  mediaPlan: MediaPlan | null;
  renderBusy: string;
  renderError: string;
  renderMeta: RenderPreviewMeta | null;
  finalBusy: string;
  finalError: string;
  finalMeta: RenderFinalMeta | null;
  onRunMediaPlan: (jobId: string) => void;
  onRunRenderPreview: (jobId: string) => void;
  onRunRenderFinal: (jobId: string) => void;
}

export function ImportResultCard({
  result,
  resultRef,
  planBusy,
  planError,
  mediaPlan,
  renderBusy,
  renderError,
  renderMeta,
  finalBusy,
  finalError,
  finalMeta,
  onRunMediaPlan,
  onRunRenderPreview,
  onRunRenderFinal,
}: ImportResultCardProps) {
  const validation = result.validation;
  const evidenceGate = result.evidence_gate;
  const storyboard = result.storyboard;
  const allIssues = [...(validation?.errors || []), ...(validation?.warnings || [])];
  const planHasNoRealMedia = mediaPlan?.status === 'graphics_only';

  return (
    <div className="card" ref={resultRef}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
        <h3 style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', margin: 0 }}>
          {result.ok ? <CheckCircle2 size={22} color="var(--success)" /> : <XCircle size={22} color="var(--danger)" />}
          {result.ok ? 'JSON hợp lệ' : 'JSON bị chặn'}
        </h3>
        {result.job_id && (
          <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
            Job: <strong>{result.job_id}</strong>
            {result.created ? ' (mới)' : ' (đã tồn tại)'}
          </span>
        )}
      </div>

      {validation && (
        <p style={{ color: 'var(--text-secondary)', fontSize: '0.85rem', marginTop: '0.5rem' }}>
          {validation.beat_count} beats · tổng duration_hint <strong>{validation.total_hint_seconds}s</strong> · mục tiêu{' '}
          <strong>{validation.target_duration_seconds}s</strong>
          {validation.duration_deviation !== null && ` · lệch ${(validation.duration_deviation * 100).toFixed(0)}%`}
          {validation.channel_id && ` · kênh ${validation.channel_id}`}
        </p>
      )}

      {allIssues.length > 0 && (
        <div style={{ marginTop: '1rem', overflowX: 'auto' }}>
          <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                <th style={{ padding: '0.5rem' }}>Mức</th>
                <th style={{ padding: '0.5rem' }}>Mã</th>
                <th style={{ padding: '0.5rem' }}>Trường</th>
                <th style={{ padding: '0.5rem' }}>Mô tả</th>
              </tr>
            </thead>
            <tbody>
              {allIssues.map((issue, idx) => (
                <tr key={`${issue.code}-${idx}`} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                  <td style={{ padding: '0.5rem', color: issue.severity === 'error' ? 'var(--danger)' : '#eab308', fontWeight: 700 }}>
                    {issue.severity === 'error' ? 'Lỗi' : 'Cảnh báo'}
                  </td>
                  <td style={{ padding: '0.5rem', fontFamily: 'monospace' }}>{issue.code}</td>
                  <td style={{ padding: '0.5rem', fontFamily: 'monospace', wordBreak: 'break-all' }}>{issue.field}</td>
                  <td style={{ padding: '0.5rem' }}>{issue.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {evidenceGate && !evidenceGate.passed && (
        <div style={{ marginTop: '0.85rem', border: '1px solid #eab308', borderRadius: 8, padding: '0.75rem 1rem', fontSize: '0.82rem' }}>
          <strong style={{ color: '#eab308' }}>
            ⚠️ Evidence gate: {evidenceGate.reason === 'EVIDENCE_MISSING' ? 'thiếu source_text' : 'số liệu không khớp source_text'}
            {evidenceGate.high_risk ? ' · kênh rủi ro cao' : ''}
          </strong>
          <p style={{ margin: '0.35rem 0 0.35rem', color: 'var(--text-secondary)' }}>
            Job vào hàng chờ duyệt — tự kiểm tra nguồn rồi bấm &quot;Duyệt&quot; ở bảng job bên dưới.
          </p>
          {evidenceGate.unsupported?.length > 0 && (
            <ul style={{ margin: 0, paddingLeft: '1.2rem', color: 'var(--text-secondary)' }}>
              {evidenceGate.unsupported.slice(0, 4).map((claim, i) => (
                <li key={i}>{claim}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {evidenceGate && evidenceGate.passed && evidenceGate.required && (
        <p style={{ marginTop: '0.85rem', color: 'var(--success)', fontSize: '0.82rem' }}>
          ✅ Evidence gate: số liệu trong kịch bản khớp source_text.
        </p>
      )}

      {storyboard && storyboard.beats && storyboard.beats.length > 0 && (
        <div style={{ marginTop: '1.25rem' }}>
          <h4 style={{ marginBottom: '0.5rem' }}>🎬 Storyboard preview (timeline từ duration_hint, chưa tính TTS thật)</h4>
          {storyboard.hook && (
            <p style={{ fontSize: '0.85rem', marginBottom: '0.75rem' }}>
              <strong>Hook:</strong> {storyboard.hook}
            </p>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
            {storyboard.beats.map((beat) => (
              <div
                key={beat.beat_number}
                style={{ border: '1px solid var(--border)', borderRadius: 8, padding: '0.6rem 0.85rem', display: 'flex', gap: '0.85rem', alignItems: 'flex-start' }}
              >
                <div style={{ minWidth: 92, color: 'var(--text-secondary)', fontSize: '0.78rem', fontFamily: 'monospace', paddingTop: 2 }}>
                  #{beat.beat_number}
                  <br />
                  {beat.start_sec}s → {beat.end_sec}s
                </div>
                <div style={{ flex: 1, fontSize: '0.85rem' }}>
                  <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
                    {beat.role && (
                      <span style={{ fontSize: '0.7rem', border: '1px solid var(--border)', borderRadius: 6, padding: '1px 6px', color: 'var(--text-secondary)' }}>
                        {beat.role}
                      </span>
                    )}
                    {beat.on_screen_text && <strong>{beat.on_screen_text}</strong>}
                  </div>
                  {beat.voice_over && <div style={{ color: 'var(--text-secondary)', marginTop: '0.2rem' }}>🎙️ {beat.voice_over}</div>}
                  {beat.visual_query && <div style={{ color: 'var(--text-secondary)', marginTop: '0.2rem', fontStyle: 'italic' }}>🖼️ {beat.visual_query}</div>}
                  {beat.asset_search_queries && beat.asset_search_queries.length > 0 && (
                    <div style={{ color: 'var(--text-secondary)', marginTop: '0.2rem', fontSize: '0.78rem' }}>
                      🔎 {beat.asset_search_queries.join(' · ')}
                    </div>
                  )}
                  {beat.visual_brief && <div style={{ color: 'var(--text-secondary)', marginTop: '0.2rem', fontSize: '0.8rem' }}>📐 {beat.visual_brief}</div>}
                  {beat.required_country && (
                    <div style={{ color: beat.country_strict ? '#eab308' : 'var(--text-secondary)', marginTop: '0.2rem', fontSize: '0.78rem' }}>
                      🌏 {beat.country_strict ? 'Chỉ nhận asset đã xác minh tại' : 'Ưu tiên'}: {beat.required_country}
                    </div>
                  )}
                  {beat.must_show?.length > 0 && (
                    <div style={{ marginTop: '0.25rem', display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                      {beat.must_show.map((item, i) => (
                        <span key={i} style={{ fontSize: '0.72rem', border: '1px solid var(--border)', borderRadius: 6, padding: '1px 6px' }}>
                          {item}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {planError && <div style={{ marginTop: '1rem', color: 'var(--danger)', fontSize: '0.85rem' }}>⚠️ {planError}</div>}

      {mediaPlan && (
        <div style={{ marginTop: '1.25rem', border: '1px solid var(--border)', borderRadius: 8, padding: '0.85rem 1rem' }}>
          <h4 style={{ margin: 0, marginBottom: '0.25rem' }}>🎞️ Kết quả tìm tư liệu</h4>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', margin: '0 0 0.75rem' }}>
            {PLAN_STATUS_LABEL[mediaPlan.status] || mediaPlan.status} · {mediaPlan.summary.assets_downloaded} asset đã tải về (
            {mediaPlan.summary.broll} B-roll · {mediaPlan.summary.data_graphic} data · {mediaPlan.summary.map_graphic} map ·{' '}
            {mediaPlan.summary.no_asset_found} thiếu)
          </p>
          {planHasNoRealMedia && (
            <div style={{ marginBottom: '0.75rem', border: '1px solid #eab308', borderRadius: 6, padding: '0.6rem 0.75rem', fontSize: '0.8rem', color: '#eab308' }}>
              ⚠️ Chưa dựng được: JSON đang chỉ định toàn DATA/FACT graphic. Hãy sửa ít nhất 3 `visual_query` thành B-roll tiếng Anh, kiểm tra Pexels, rồi bấm “Tìm tư liệu” lại.
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
            {mediaPlan.beats.map((beat) => {
              const kindStyle = KIND_STYLE[beat.kind] || { label: beat.kind, color: 'var(--text-secondary)' };
              const reason =
                beat.reason && beat.reason !== 'graphic_fallback_per_brief'
                  ? beat.reason.startsWith('search_error:')
                    ? `Lỗi tìm kiếm: ${beat.reason.slice('search_error:'.length).trim()}`
                    : REASON_LABEL[beat.reason] || beat.reason
                  : '';
              return (
                <div key={beat.beat_number} style={{ display: 'flex', gap: '0.75rem', alignItems: 'flex-start', fontSize: '0.82rem' }}>
                  <span style={{ fontFamily: 'monospace', color: 'var(--text-secondary)', minWidth: 28, paddingTop: 2 }}>
                    #{beat.beat_number}
                  </span>
                  <span
                    style={{
                      color: kindStyle.color,
                      fontWeight: 700,
                      fontSize: '0.72rem',
                      border: `1px solid ${kindStyle.color}`,
                      borderRadius: 6,
                      padding: '1px 6px',
                      minWidth: 96,
                      textAlign: 'center',
                      alignSelf: 'center',
                    }}
                  >
                    {kindStyle.label}
                  </span>
                  <div style={{ flex: 1 }}>
                    {beat.selected ? (
                      <>
                        <div>
                          <strong>{beat.selected.provider_asset_id}</strong> · liên quan {(beat.selected.relevance_score * 100).toFixed(0)}% ·{' '}
                          {beat.selected.country && beat.selected.country_verification === 'provider_metadata'
                            ? `địa điểm xác minh: ${beat.selected.city ? `${beat.selected.city}, ` : ''}${beat.selected.country}`
                            : 'quốc gia chưa xác minh'}
                          {beat.asset_id && <span style={{ color: 'var(--text-secondary)' }}> · đã tải về: assets/</span>}
                        </div>
                        <a href={beat.selected.page_url} target="_blank" rel="noreferrer" style={{ color: 'var(--text-secondary)', fontSize: '0.75rem', wordBreak: 'break-all' }}>
                          {beat.selected.page_url}
                        </a>
                      </>
                    ) : (
                      <div style={{ color: 'var(--text-secondary)' }}>
                        {beat.kind === 'data_graphic' || beat.kind === 'map_graphic' ? (
                          <>Dựng đồ hoạ từ: <em>{beat.search_query}</em></>
                        ) : (
                          reason || 'Không chọn được asset — renderer sẽ dựng graphic fallback'
                        )}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {renderError && <div style={{ marginTop: '0.75rem', color: 'var(--danger)', fontSize: '0.85rem' }}>⚠️ {renderError}</div>}

      {renderMeta && (
        <div style={{ marginTop: '1rem', border: '1px solid var(--border)', borderRadius: 8, padding: '0.85rem 1rem' }}>
          <h4 style={{ margin: 0, marginBottom: '0.35rem' }}>🎥 Preview đã render (chưa có voice)</h4>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', margin: '0 0 0.6rem' }}>
            {renderMeta.segment_count} cảnh · kế hoạch {renderMeta.total_planned_seconds}s · thật {renderMeta.probe.duration}s ·{' '}
            {renderMeta.probe.width}×{renderMeta.probe.height} · {renderMeta.probe.codec} {renderMeta.probe.fps}fps ·{' '}
            {(renderMeta.probe.size_bytes / 1024 / 1024).toFixed(1)} MB
          </p>
          {renderMeta.warnings?.length > 0 && (
            <ul style={{ color: '#eab308', fontSize: '0.78rem', margin: '0 0 0.6rem', paddingLeft: '1.2rem' }}>
              {renderMeta.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          )}
          <a href={renderMeta.preview_url} target="_blank" rel="noreferrer" className="btn btn-ghost" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem', textDecoration: 'none' }}>
            <Play size={18} /> ▶ Xem / tải preview.mp4
          </a>
        </div>
      )}

      {finalError && <div style={{ marginTop: '0.75rem', color: 'var(--danger)', fontSize: '0.85rem' }}>⚠️ {finalError}</div>}

      {finalMeta && (
        <div style={{ marginTop: '1rem', border: '1px solid var(--border)', borderRadius: 8, padding: '0.85rem 1rem' }}>
          <h4 style={{ margin: 0, marginBottom: '0.35rem' }}>🎬 Video hoàn chỉnh (voice + phụ đề + BGM)</h4>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', margin: '0 0 0.6rem' }}>
            Voice: hook {finalMeta.voice.hook_duration}s + script {finalMeta.voice.script_duration}s = {finalMeta.voice.total_duration}s · phụ đề{' '}
            {finalMeta.subtitle.engine} · BGM{' '}
            {finalMeta.bgm ? `${finalMeta.bgm.track_id} (${finalMeta.bgm.mood}, ${finalMeta.bgm.license_status})` : 'không dùng'} ·{' '}
            {finalMeta.sfx_count} SFX · {finalMeta.segment_count} cảnh · {finalMeta.probe.width}×{finalMeta.probe.height} ·{' '}
            {finalMeta.probe.codec} {finalMeta.probe.fps}fps · {(finalMeta.probe.size_bytes / 1024 / 1024).toFixed(1)} MB
          </p>
          {finalMeta.video_qa && (
            <p style={{ fontSize: '0.8rem', margin: '0 0 0.6rem', fontWeight: 700, color: finalMeta.video_qa.passed ? 'var(--success, #22c55e)' : 'var(--danger)' }}>
              {finalMeta.video_qa.passed ? '✅ VideoQA: ĐẠT' : `❌ VideoQA: KHÔNG ĐẠT — ${finalMeta.video_qa.blocking_errors.join(', ')}`}
              {finalMeta.video_qa.integrated_lufs != null && ` · ${Math.round(finalMeta.video_qa.integrated_lufs)} LUFS`}
              {finalMeta.video_qa.warnings.length > 0 && ` · cảnh báo: ${finalMeta.video_qa.warnings.join(', ')}`}
            </p>
          )}
          {finalMeta.warnings?.length > 0 && (
            <ul style={{ color: '#eab308', fontSize: '0.78rem', margin: '0 0 0.6rem', paddingLeft: '1.2rem' }}>
              {finalMeta.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          )}
          <a href={finalMeta.final_url} target="_blank" rel="noreferrer" className="btn btn-ghost" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem', textDecoration: 'none' }}>
            <Play size={18} /> ▶ Xem / tải final.mp4
          </a>
        </div>
      )}

      {result.job_id && (
        <div style={{ marginTop: '1.25rem', display: 'flex', alignItems: 'center', gap: '0.75rem', flexWrap: 'wrap' }}>
          <button
            className="btn btn-ghost"
            onClick={() => result.job_id && onRunMediaPlan(result.job_id)}
            disabled={planBusy !== '' || result.ok === false}
            title={result.ok ? undefined : 'Job bị chặn bởi validation — sửa JSON rồi import lại'}
          >
            <Search size={18} /> {planBusy ? 'Đang tìm tư liệu...' : 'Tìm tư liệu (Pexels)'}
          </button>
          <button
            className="btn btn-ghost"
            onClick={() => result.job_id && onRunRenderPreview(result.job_id)}
            disabled={renderBusy !== '' || finalBusy !== '' || result.ok === false || planHasNoRealMedia}
            title={planHasNoRealMedia ? 'Cần B-roll thật trước khi render' : result.ok ? 'Render preview không voice để xem trước bố cục' : 'Job bị chặn bởi validation — sửa JSON rồi import lại'}
          >
            <Film size={18} /> {renderBusy ? 'Đang render (1-3 phút)...' : 'Render thử (không voice)'}
          </button>
          <button
            className="btn btn-primary"
            onClick={() => result.job_id && onRunRenderFinal(result.job_id)}
            disabled={finalBusy !== '' || renderBusy !== '' || result.ok === false || planHasNoRealMedia}
            title={planHasNoRealMedia ? 'Cần B-roll thật trước khi dựng video' : 'Sinh voice TTS + phụ đề + BGM rồi dựng final.mp4 (vài phút)'}
          >
            <Clapperboard size={18} /> {finalBusy ? 'Đang dựng video (2-4 phút)...' : 'Dựng video'}
          </button>
          <span style={{ color: 'var(--text-secondary)', fontSize: '0.8rem' }}>
            &quot;Dựng video&quot; gọi TTS voice.adsup.vn thật (không rút gọn câu), &quot;Render thử&quot; chỉ xem nhanh bố cục không voice.
          </span>
        </div>
      )}
    </div>
  );
}
