import { useEffect, useState } from 'react';
import { Search } from 'lucide-react';
import { learningApi } from '../../../../api/learningApi';
import {
  KNOWLEDGE_ENTRY_SOURCE_LABELS,
  KNOWLEDGE_KIND_LABELS,
  VERIFICATION_METHOD_LABELS,
  VERIFICATION_STAGE_LABELS,
  VERIFICATION_STAGE_STYLES,
  type KnowledgeEntrySource,
  type KnowledgeRagResult,
  type VerificationStage,
} from '../../types';
import { KIND_STYLES, SCOPE_LABELS, cardStyle, inputStyle } from './vaultStyles';

interface VaultRagTesterCardProps {
  channelId: string;
  channelDisplayName: string;
  busy: string;
  setBusy: (value: string) => void;
  setBanner: (banner: { type: 'ok' | 'err'; text: string } | null) => void;
}

export function VaultRagTesterCard({
  channelId,
  channelDisplayName,
  busy,
  setBusy,
  setBanner,
}: VaultRagTesterCardProps) {
  const [ragQuery, setRagQuery] = useState('');
  const [ragResult, setRagResult] = useState<KnowledgeRagResult | null>(null);

  useEffect(() => {
    setRagResult(null);
  }, [channelId]);

  const handleRagSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ragQuery.trim()) return;
    setBusy('rag');
    try {
      const res = await learningApi.searchKnowledgeRag<KnowledgeRagResult>({
        channel_id: channelId,
        query_text: ragQuery.trim(),
        top_k: 6,
      });
      setRagResult(res);
    } catch (err) {
      setBanner({ type: 'err', text: `Lỗi kiểm thử RAG: ${err}` });
    } finally {
      setBusy('');
    }
  };

  return (
    <div style={cardStyle}>
      <h3 style={{ margin: '0 0 8px', fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
        <Search size={17} color="#0284c7" />
        Kiểm Thử Truy Hồi Ngữ Cảnh (RAG Preview)
      </h3>
      <p style={{ margin: '0 0 10px', fontSize: 12, color: '#64748b' }}>
        Nhập thử 1 tiêu đề bài báo / video sắp làm cho <strong>{channelDisplayName}</strong> để xem hệ thống sẽ tự bơm đúng thẻ tri thức &amp; hook nào vào Prompt.
      </p>
      <form onSubmit={handleRagSearch} style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
        <input
          type="text"
          value={ragQuery}
          onChange={(e) => setRagQuery(e.target.value)}
          placeholder="VD: Giá vàng SJC tăng sốc vượt đỉnh, người dân đổ xô đi bán..."
          style={inputStyle}
        />
        <button
          type="submit"
          disabled={!!busy}
          style={{
            whiteSpace: 'nowrap',
            padding: '8px 14px',
            borderRadius: 8,
            border: 'none',
            background: '#0284c7',
            color: '#fff',
            fontWeight: 700,
            fontSize: 13,
            cursor: busy ? 'wait' : 'pointer',
          }}
        >
          {busy === 'rag' ? 'Đang tìm...' : 'Thử RAG'}
        </button>
      </form>

      {ragResult ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, maxHeight: 480, overflowY: 'auto' }}>
          {ragResult.cold_start_transfer && (
            <div
              style={{
                fontSize: 12,
                padding: '6px 10px',
                borderRadius: 6,
                background: '#fffbeb',
                border: '1px solid #fcd34d',
                color: '#92400e',
              }}
            >
              Kênh này hiện có &lt;3 thẻ riêng → đã tự kích hoạt <strong>Transfer Learning liên kênh</strong>.
            </div>
          )}
          {ragResult.items.length === 0 ? (
            <div style={{ fontSize: 13, color: '#64748b', padding: 12 }}>
              Không có bài học nào đủ độ liên quan cho chủ đề này (RAG trả rỗng an toàn để tránh gợi ý lạc đề).
            </div>
          ) : (
            ragResult.items.map((item) => {
              const ks = KIND_STYLES[item.kind] || KIND_STYLES.editorial_rule;
              const sc = SCOPE_LABELS[item.scope || 'channel'] || SCOPE_LABELS.channel;
              const expl = item.selection_explanation;
              const stage: VerificationStage =
                expl?.verification_status?.stage || item.verification_stage || 'observation';
              const stStyle = VERIFICATION_STAGE_STYLES[stage] || VERIFICATION_STAGE_STYLES.observation;
              const relScore = Math.round(
                (expl?.relevance_score?.context_relevance ??
                  item.context_relevance ??
                  item.relevance_score ??
                  0) * 100,
              );
              const prioScore = Math.round(
                (expl?.relevance_score?.final_priority ??
                  item.final_priority ??
                  item.final_score ??
                  0) * 100,
              );
              const matchedTopics = expl?.matched_topics || [];
              const doNotApply = expl?.do_not_apply_when || item.do_not_apply_when || [];
              const evSrc = expl?.evidence_source;
              return (
                <div
                  key={item.id}
                  style={{
                    padding: 12,
                    borderRadius: 10,
                    border: '1px solid #cbd5e1',
                    background: '#f8fafc',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 7,
                  }}
                >
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                    <span
                      style={{
                        fontSize: 11,
                        fontWeight: 700,
                        padding: '2px 7px',
                        borderRadius: 99,
                        background: ks.bg,
                        color: ks.fg,
                      }}
                    >
                      {KNOWLEDGE_KIND_LABELS[item.kind] || item.kind}
                    </span>
                    <span
                      style={{
                        fontSize: 11,
                        fontWeight: 600,
                        padding: '2px 7px',
                        borderRadius: 99,
                        background: sc.bg,
                        color: sc.fg,
                      }}
                    >
                      {sc.text}
                    </span>
                    <span
                      style={{
                        fontSize: 11,
                        fontWeight: 700,
                        padding: '2px 8px',
                        borderRadius: 99,
                        background: stStyle.bg,
                        color: stStyle.fg,
                        border: `1px solid ${stStyle.border}`,
                      }}
                    >
                      {VERIFICATION_STAGE_LABELS[stage]}
                      {item.operator_approved && !item.is_experiment_verified ? ' · Duyệt dùng thử (Chưa A/B)' : ''}
                    </span>
                    <span style={{ fontSize: 11, color: '#0369a1', fontWeight: 800, marginLeft: 'auto' }}>
                      Điểm liên quan: {relScore}% · Ưu tiên: {prioScore}%
                    </span>
                  </div>

                  <div style={{ fontSize: 13, color: '#0f172a', lineHeight: 1.45, fontWeight: 600 }}>
                    {item.content}
                  </div>

                  {/* P5 #24: Full 6-part Hermes Selection Explanation */}
                  <div
                    style={{
                      background: '#fff',
                      border: '1px solid #e2e8f0',
                      borderRadius: 8,
                      padding: '8px 10px',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 5,
                      fontSize: 11.5,
                      color: '#334155',
                    }}
                  >
                    <div>
                      <strong style={{ color: '#0f172a' }}>1. Lý do Hermes chọn: </strong>
                      {expl?.relevance_reason || 'Phù hợp ngữ cảnh bài viết đầu vào.'}
                    </div>

                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, alignItems: 'center' }}>
                      <strong style={{ color: '#0f172a' }}>2. Chủ đề khớp:</strong>
                      {matchedTopics.length > 0 ? (
                        matchedTopics.map((t) => (
                          <span
                            key={t.domain}
                            style={{
                              fontSize: 10.5,
                              fontWeight: 700,
                              padding: '1px 7px',
                              borderRadius: 99,
                              background: '#e0f2fe',
                              color: '#0369a1',
                            }}
                          >
                            {t.label}
                          </span>
                        ))
                      ) : (
                        <span style={{ color: '#64748b' }}>Kỹ thuật chung / Ngữ nghĩa tổng quát</span>
                      )}
                      {(expl?.matched_keywords || []).length > 0 && (
                        <span style={{ color: '#64748b', fontSize: 11 }}>
                          (từ khóa: {expl!.matched_keywords.slice(0, 4).join(', ')})
                        </span>
                      )}
                    </div>

                    <div>
                      <strong style={{ color: '#0f172a' }}>3. Nguồn bằng chứng: </strong>
                      <span>
                        {evSrc?.publisher_name || item.publisher_name || 'Chưa rõ nguồn'} (
                        {evSrc?.source_type_label ||
                          KNOWLEDGE_ENTRY_SOURCE_LABELS[item.source as KnowledgeEntrySource] ||
                          item.source}
                        )
                      </span>
                      {(evSrc?.source_url || item.source_url || '').startsWith('http') && (
                        <a
                          href={evSrc?.source_url || item.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          style={{ marginLeft: 8, color: '#0284c7', fontWeight: 700, textDecoration: 'none' }}
                        >
                          Mở nguồn ↗
                        </a>
                      )}
                      {(evSrc?.related_experiments?.length || 0) > 0 && (
                        <span style={{ marginLeft: 6, color: '#5b21b6', fontWeight: 600 }}>
                          · A/B: {evSrc!.related_experiments.slice(0, 2).join(', ')}
                        </span>
                      )}
                    </div>

                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
                      <span>
                        <strong style={{ color: '#0f172a' }}>4. Chi tiết điểm: </strong>
                        Liên quan {relScore}% · Vector {Math.round((expl?.relevance_score?.semantic_similarity ?? 0) * 100)}%
                        · Từ vựng {Math.round((expl?.relevance_score?.lexical_similarity ?? 0) * 100)}%
                        · Chất lượng nguồn {Math.round((item.source_quality ?? 0) * 100)}%
                        · Thực chứng A/B {Math.round((item.empirical_support ?? 0) * 100)}%
                      </span>
                    </div>

                    <div>
                      <strong style={{ color: '#0f172a' }}>5. Trạng thái kiểm chứng: </strong>
                      <span style={{ fontWeight: 700, color: stStyle.fg }}>{VERIFICATION_STAGE_LABELS[stage]}</span>
                      {' — '}
                      <span style={{ color: '#475569' }}>
                        {evSrc?.verification_method_label ||
                          VERIFICATION_METHOD_LABELS[item.verification_method || ''] ||
                          (item.is_experiment_verified
                            ? 'Đã kiểm chứng qua thử nghiệm A/B hợp lệ'
                            : 'Chưa qua kiểm chứng A/B')}
                      </span>
                    </div>

                    {doNotApply.length > 0 && (
                      <div
                        style={{
                          marginTop: 2,
                          padding: '6px 8px',
                          borderRadius: 6,
                          background: '#fffbeb',
                          border: '1px solid #fde68a',
                          color: '#92400e',
                        }}
                      >
                        <strong>6. Không nên áp dụng khi:</strong>
                        <ul style={{ margin: '3px 0 0 16px', padding: 0, lineHeight: 1.4 }}>
                          {doNotApply.map((rule, idx) => (
                            <li key={idx}>{rule}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      ) : (
        <div style={{ fontSize: 12, color: '#94a3b8', padding: '18px 8px', textAlign: 'center', border: '1px dashed #cbd5e1', borderRadius: 8 }}>
          Kết quả truy hồi RAG sẽ hiển thị lý do Hermes chọn, chủ đề khớp, nguồn bằng chứng, điểm liên quan, trạng thái kiểm chứng và trường hợp không nên áp dụng.
        </div>
      )}
    </div>
  );
}
