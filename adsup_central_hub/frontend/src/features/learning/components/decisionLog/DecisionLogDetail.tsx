import {
  BookOpen,
  CheckCircle2,
  Clock,
  Cpu,
  ExternalLink,
  FileText,
  FlaskConical,
  Image as ImageIcon,
  TrendingUp,
} from 'lucide-react';
import {
  KNOWLEDGE_KIND_LABELS,
  VERIFICATION_STAGE_LABELS,
  VERIFICATION_STAGE_STYLES,
  type KnowledgeKind,
  type VerificationStage,
  type VideoDecisionLogItem,
} from '../../types';
import { OUTCOME_META, cardStyle, sectionBoxStyle } from './styles';

export function DecisionLogDetail({ detail }: { detail: VideoDecisionLogItem | null }) {
  return (
    <div style={{ ...cardStyle, display: 'flex', flexDirection: 'column', gap: 12 }}>
      {!detail ? (
        <div style={{ padding: 36, textAlign: 'center', color: '#64748b', fontSize: 13 }}>
          Chọn một video bên trái để xem toàn bộ lịch sử sản xuất (7 tầng quyết định).
        </div>
      ) : (
        <>
          {/* Top Summary Bar */}
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8, alignItems: 'flex-start', borderBottom: '1px solid #e2e8f0', paddingBottom: 10 }}>
            <div>
              <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>
                ID: <code>{detail.decision_id}</code> · Kênh: <strong>{detail.channel_id}</strong>
                {detail.production_job_id && (
                  <>
                    {' · Job: '}
                    <code>{detail.production_job_id}</code>
                  </>
                )}
              </div>
              <h3 style={{ margin: '4px 0 0', fontSize: 16, color: '#0f172a', lineHeight: 1.35 }}>
                {detail.selected_hook_and_script?.title_tiktok || detail.article_title || detail.decision_id}
              </h3>
            </div>
            {(() => {
              const om = OUTCOME_META[detail.outcome_status] || OUTCOME_META.pending_publish;
              return (
                <span
                  style={{
                    fontSize: 12,
                    fontWeight: 800,
                    padding: '4px 10px',
                    borderRadius: 99,
                    background: om.bg,
                    color: om.fg,
                    border: `1px solid ${om.border}`,
                  }}
                >
                  {om.label}
                </span>
              );
            })()}
          </div>

          {/* 1. Bài báo đầu vào */}
          <div style={sectionBoxStyle}>
            <div style={{ fontSize: 12.5, fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 6 }}>
              <FileText size={15} color="#0284c7" /> 1. Bài Báo Đầu Vào
            </div>
            <div style={{ fontSize: 12.5, color: '#334155' }}>
              <strong>{detail.input_article?.title || detail.article_title || '(Chưa ghi tiêu đề)'}</strong>
              {detail.input_article?.source_name && (
                <span style={{ color: '#64748b' }}> · Nguồn: {detail.input_article.source_name}</span>
              )}
            </div>
            {(detail.input_article?.url || detail.article_url) && (
              <a
                href={detail.input_article?.url || detail.article_url}
                target="_blank"
                rel="noopener noreferrer"
                style={{ fontSize: 12, color: '#0284c7', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 4, textDecoration: 'none' }}
              >
                {detail.input_article?.url || detail.article_url}
                <ExternalLink size={12} />
              </a>
            )}
            {detail.input_article?.excerpt && (
              <div style={{ fontSize: 11.5, color: '#64748b', lineHeight: 1.45 }}>
                “{detail.input_article.excerpt}”
              </div>
            )}
          </div>

          {/* 2. Phiên bản Prompt & Model */}
          <div style={sectionBoxStyle}>
            <div style={{ fontSize: 12.5, fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 6 }}>
              <Cpu size={15} color="#7c3aed" /> 2. Phiên Bản Prompt &amp; Model
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, fontSize: 12, color: '#334155' }}>
              <span>Provider: <strong>{detail.prompt_model?.provider || '—'}</strong></span>
              <span>Model: <strong>{detail.prompt_model?.model_used || '—'}</strong></span>
              <span>Prompt Version: <strong>{detail.prompt_model?.prompt_version || '—'}</strong></span>
              <span>Playbook: <strong>v{detail.prompt_model?.playbook_version ?? 0}</strong></span>
              <span>BTV Bước 2: <strong>{detail.prompt_model?.editorial_writer_applied ? detail.prompt_model.editorial_model || 'Có' : 'Không'}</strong></span>
            </div>
          </div>

          {/* 3. Kiến thức RAG đã dùng + Lý do Hermes chọn */}
          <div style={sectionBoxStyle}>
            <div style={{ fontSize: 12.5, fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 6 }}>
              <BookOpen size={15} color="#0369a1" /> 3. Kiến Thức RAG Đã Dùng ({detail.rag_knowledge_used?.length ?? 0} bài học)
            </div>
            {(detail.rag_knowledge_used || []).length === 0 ? (
              <div style={{ fontSize: 12, color: '#64748b' }}>
                Không có bài học RAG nào được bơm vào video này (hoặc RAG trả rỗng do chưa đủ độ liên quan).
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
                {detail.rag_knowledge_used.map((rk, i) => {
                  const stage: VerificationStage = rk.verification_stage || 'observation';
                  const stStyle = VERIFICATION_STAGE_STYLES[stage] || VERIFICATION_STAGE_STYLES.observation;
                  return (
                    <div
                      key={`${rk.id ?? i}`}
                      style={{ background: '#fff', border: '1px solid #e2e8f0', borderRadius: 8, padding: 9, fontSize: 12 }}
                    >
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', marginBottom: 4 }}>
                        <strong style={{ color: '#0f172a' }}>#{rk.id ?? i + 1}</strong>
                        <span style={{ fontSize: 10.5, padding: '1px 6px', borderRadius: 99, background: '#f1f5f9', color: '#334155', fontWeight: 700 }}>
                          {KNOWLEDGE_KIND_LABELS[rk.kind as KnowledgeKind] || rk.kind || 'Tri thức'}
                        </span>
                        <span
                          style={{
                            fontSize: 10.5,
                            padding: '1px 7px',
                            borderRadius: 99,
                            background: stStyle.bg,
                            color: stStyle.fg,
                            border: `1px solid ${stStyle.border}`,
                            fontWeight: 700,
                          }}
                        >
                          {VERIFICATION_STAGE_LABELS[stage]}
                        </span>
                        <span style={{ marginLeft: 'auto', fontSize: 11, fontWeight: 700, color: '#0369a1' }}>
                          Liên quan: {Math.round((rk.relevance_score ?? 0) * 100)}%
                        </span>
                      </div>
                      <div style={{ color: '#0f172a', lineHeight: 1.4 }}>{rk.content}</div>
                      {rk.selection_explanation && (
                        <div style={{ marginTop: 4, fontSize: 11, color: '#475569' }}>
                          <strong>Lý do Hermes chọn:</strong> {rk.selection_explanation.relevance_reason}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* 4. Hook & Kịch bản được chọn */}
          <div style={sectionBoxStyle}>
            <div style={{ fontSize: 12.5, fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 6 }}>
              <CheckCircle2 size={15} color="#059669" /> 4. Hook &amp; Kịch Bản Được Chọn
            </div>
            <div style={{ fontSize: 12.5, color: '#0f172a', background: '#fff', padding: '7px 10px', borderRadius: 7, borderLeft: '3px solid #7c3aed' }}>
              <strong>Hook:</strong> {detail.selected_hook_and_script?.selected_hook || '—'}
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, fontSize: 11.5, color: '#475569' }}>
              <span>Kiểu hook: <strong>{detail.selected_hook_and_script?.hook_type || '—'}</strong></span>
              <span>Loại tin: <strong>{detail.selected_hook_and_script?.story_type || '—'}</strong></span>
              <span>Tone: <strong>{detail.selected_hook_and_script?.tone || '—'}</strong></span>
              <span>Beats: <strong>{detail.selected_hook_and_script?.beats_count ?? 0}</strong></span>
              {detail.selected_hook_and_script?.editorial_score != null && (
                <span>Điểm biên tập: <strong>{detail.selected_hook_and_script.editorial_score}/100</strong></span>
              )}
            </div>
            {detail.selected_hook_and_script?.script_voice && (
              <details style={{ fontSize: 12, color: '#334155' }}>
                <summary style={{ cursor: 'pointer', fontWeight: 700, color: '#0369a1' }}>
                  Xem toàn bộ kịch bản đọc (script_voice)
                </summary>
                <p style={{ margin: '6px 0 0', whiteSpace: 'pre-wrap', lineHeight: 1.5, background: '#fff', padding: 10, borderRadius: 8, border: '1px solid #e2e8f0' }}>
                  {detail.selected_hook_and_script.script_voice}
                </p>
              </details>
            )}
          </div>

          {/* 5. Asset hình ảnh đã sử dụng */}
          <div style={sectionBoxStyle}>
            <div style={{ fontSize: 12.5, fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 6 }}>
              <ImageIcon size={15} color="#d97706" /> 5. Asset Hình Ảnh Đã Sử Dụng ({detail.visual_assets_used?.assets?.length ?? 0} beat)
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, fontSize: 11.5, color: '#475569' }}>
              {detail.visual_assets_used?.media_plan_status && (
                <span>Trạng thái Media Plan: <strong>{detail.visual_assets_used.media_plan_status}</strong></span>
              )}
              {detail.visual_assets_used?.duration_sec ? (
                <span>Thời lượng: <strong>{detail.visual_assets_used.duration_sec}s</strong></span>
              ) : null}
              {detail.visual_assets_used?.sheet_row != null && (
                <span>Google Sheet: <strong>Dòng #{detail.visual_assets_used.sheet_row}</strong></span>
              )}
              {detail.visual_assets_used?.drive_link && (
                <a
                  href={detail.visual_assets_used.drive_link}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ color: '#0284c7', fontWeight: 700, textDecoration: 'none' }}
                >
                  Mở video trên Drive ↗
                </a>
              )}
            </div>
            {(detail.visual_assets_used?.assets || []).length > 0 && (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11.5, background: '#fff' }}>
                  <thead>
                    <tr style={{ background: '#f1f5f9', color: '#475569' }}>
                      <th style={{ padding: '5px 7px', textAlign: 'left' }}>Beat</th>
                      <th style={{ padding: '5px 7px', textAlign: 'left' }}>Vai trò</th>
                      <th style={{ padding: '5px 7px', textAlign: 'left' }}>Trạng thái</th>
                      <th style={{ padding: '5px 7px', textAlign: 'left' }}>Nguồn / Quyền</th>
                      <th style={{ padding: '5px 7px', textAlign: 'left' }}>Crop / Motion</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.visual_assets_used.assets!.map((a) => (
                      <tr key={a.beat_number} style={{ borderTop: '1px solid #e2e8f0' }}>
                        <td style={{ padding: '5px 7px', fontWeight: 700 }}>#{a.beat_number}</td>
                        <td style={{ padding: '5px 7px' }}>{a.visual_role || a.kind || '—'}</td>
                        <td style={{ padding: '5px 7px' }}>{a.asset_status || '—'}</td>
                        <td style={{ padding: '5px 7px' }}>
                          {a.provider || '—'} · <em>{a.rights_status || '—'}</em>
                        </td>
                        <td style={{ padding: '5px 7px' }}>
                          {a.crop_mode || '—'} / {a.camera_motion || '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* 6. Experiment đang áp dụng */}
          <div style={sectionBoxStyle}>
            <div style={{ fontSize: 12.5, fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 6 }}>
              <FlaskConical size={15} color="#7c3aed" /> 6. Experiment Đang Áp Dụng
            </div>
            {detail.experiment_applied?.experiment_id ? (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, fontSize: 12, color: '#334155' }}>
                <span>Experiment: <strong><code>{detail.experiment_applied.experiment_id}</code></strong></span>
                <span>Nhánh: <strong>{detail.experiment_applied.experiment_variant || '—'}</strong></span>
                {detail.experiment_applied.tested_variable && (
                  <span>Biến thử: <strong>{detail.experiment_applied.tested_variable}={String(detail.experiment_applied.experiment_value ?? '')}</strong></span>
                )}
                {detail.experiment_applied.hypothesis_id && (
                  <span>Giả thuyết: <strong>#{detail.experiment_applied.hypothesis_id}</strong></span>
                )}
              </div>
            ) : (
              <div style={{ fontSize: 12, color: '#64748b' }}>
                Video này chạy ở luồng chuẩn (không nằm trong nhánh A/B experiment).
              </div>
            )}
          </div>

          {/* 7. Kết quả sau khi đăng */}
          <div style={sectionBoxStyle}>
            <div style={{ fontSize: 12.5, fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 6 }}>
              <TrendingUp size={15} color="#059669" /> 7. Kết Quả Sau Khi Đăng
            </div>
            {detail.post_publish_results?.video_id || (detail.post_publish_results?.views ?? 0) > 0 ? (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 8 }}>
                <div style={{ background: '#fff', padding: 8, borderRadius: 8, border: '1px solid #e2e8f0' }}>
                  <div style={{ fontSize: 10.5, color: '#64748b' }}>LƯỢT XEM</div>
                  <div style={{ fontSize: 16, fontWeight: 800, color: '#0f172a' }}>
                    {(detail.post_publish_results.views ?? 0).toLocaleString('vi-VN')}
                  </div>
                </div>
                <div style={{ background: '#fff', padding: 8, borderRadius: 8, border: '1px solid #e2e8f0' }}>
                  <div style={{ fontSize: 10.5, color: '#64748b' }}>WATCH % / FULL</div>
                  <div style={{ fontSize: 15, fontWeight: 800, color: '#0369a1' }}>
                    {detail.post_publish_results.watch_percentage != null ? `${detail.post_publish_results.watch_percentage}%` : '—'}
                    {' / '}
                    {detail.post_publish_results.watched_full_rate != null ? `${detail.post_publish_results.watched_full_rate}%` : '—'}
                  </div>
                </div>
                <div style={{ background: '#fff', padding: 8, borderRadius: 8, border: '1px solid #e2e8f0' }}>
                  <div style={{ fontSize: 10.5, color: '#64748b' }}>SHARE / SAVE</div>
                  <div style={{ fontSize: 15, fontWeight: 800, color: '#7c3aed' }}>
                    {detail.post_publish_results.shares ?? 0} / {detail.post_publish_results.saves ?? '—'}
                  </div>
                </div>
                <div style={{ background: '#fff', padding: 8, borderRadius: 8, border: '1px solid #e2e8f0' }}>
                  <div style={{ fontSize: 10.5, color: '#64748b' }}>ĐIỂM HIỆU SUẤT</div>
                  <div style={{ fontSize: 16, fontWeight: 800, color: '#059669' }}>
                    {detail.post_publish_results.performance_score != null ? `${detail.post_publish_results.performance_score}/100` : '—'}
                  </div>
                </div>
              </div>
            ) : (
              <div style={{ fontSize: 12, color: '#64748b' }}>
                Chưa có số liệu sau đăng. Sau khi đăng TikTok, bấm <strong>Đồng bộ số liệu (:4000)</strong> hoặc <strong>Đồng bộ từ Ledger &amp; Analytics</strong>.
              </div>
            )}
          </div>

          {/* Timeline */}
          {(detail.timeline || []).length > 0 && (
            <details style={{ fontSize: 11.5, color: '#475569' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <Clock size={13} /> Dòng thời gian sản xuất ({detail.timeline.length} sự kiện)
              </summary>
              <ul style={{ margin: '6px 0 0 18px', padding: 0, lineHeight: 1.55 }}>
                {detail.timeline.map((ev, idx) => (
                  <li key={idx}>
                    <code>{ev.timestamp?.slice(0, 19).replace('T', ' ')}</code> · <strong>{ev.stage}</strong> ({ev.status}): {ev.summary}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}
