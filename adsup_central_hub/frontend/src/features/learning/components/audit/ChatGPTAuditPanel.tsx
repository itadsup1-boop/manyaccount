import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Eye, FileJson, RefreshCw, X, XCircle } from 'lucide-react';

interface AuditItem {
  filename: string;
  timestamp: string;
  channel_id: string;
  source_type: string;
  source_url: string;
  status: string;
  error_message: string;
  prompt_length: number;
  playbook_injected: boolean;
  directive_injected: boolean;
  json_valid: boolean;
  missing_keys: string[];
  hook_word_count: number;
  compliance_score: number;
  compliance_notes: string[];
  title_preview: string;
  hook_preview: string;
  script_preview: string;
}

interface AuditResponse {
  summary: {
    total_checked: number;
    json_valid_count: number;
    json_valid_rate: number;
    playbook_injected_count: number;
    playbook_injected_rate: number;
    directive_injected_count: number;
    avg_compliance_score: number;
    avg_prompt_length: number;
  };
  items: AuditItem[];
}

interface AuditDetail {
  filename: string;
  timestamp: string;
  channel_id: string;
  source_type: string;
  status: string;
  error_message: string;
  prompt: string;
  parsed_result: unknown;
  raw_response: string;
}

export function ChatGPTAuditPanel({ channelId }: { channelId: string }) {
  const [scope, setScope] = useState<'channel' | 'all'>('channel');
  const [data, setData] = useState<AuditResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState<AuditDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const loadAudit = useCallback(async () => {
    setLoading(true);
    try {
      const q = scope === 'channel' ? `channel_id=${encodeURIComponent(channelId)}&limit=30` : 'limit=30';
      const res = await fetch(`/api/learning/chatgpt-audit?${q}`);
      if (res.ok) {
        setData(await res.json());
      }
    } finally {
      setLoading(false);
    }
  }, [channelId, scope]);

  useEffect(() => {
    loadAudit();
  }, [loadAudit]);

  const openDetail = async (filename: string) => {
    setDetailLoading(true);
    try {
      const res = await fetch(`/api/learning/chatgpt-audit/detail/${encodeURIComponent(filename)}`);
      if (res.ok) {
        setDetail(await res.json());
      }
    } finally {
      setDetailLoading(false);
    }
  };

  const s = data?.summary;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Header & Filter */}
      <div
        style={{
          background: '#fff',
          borderRadius: 12,
          border: '1px solid #e2e8f0',
          padding: '14px 18px',
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
        }}
      >
        <div>
          <div style={{ fontSize: 16, fontWeight: 700, color: '#0f172a', display: 'flex', alignItems: 'center', gap: 8 }}>
            <FileJson size={18} color="#2563eb" />
            Kiểm Tra Thực Tế ChatGPT (Audit JSON & Tuân Thủ Playbook)
          </div>
          <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
            Đọc trực tiếp log thật trong <code>data/chatgpt_logs/</code> để kiểm chứng ChatGPT có nhận Playbook và trả đúng cấu trúc JSON không.
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <div style={{ display: 'inline-flex', background: '#f1f5f9', padding: 3, borderRadius: 8 }}>
            <button
              type="button"
              onClick={() => setScope('channel')}
              style={{
                padding: '5px 10px',
                borderRadius: 6,
                border: 'none',
                fontSize: 12,
                fontWeight: 700,
                cursor: 'pointer',
                background: scope === 'channel' ? '#fff' : 'transparent',
                color: scope === 'channel' ? '#0f172a' : '#64748b',
              }}
            >
              Riêng kênh {channelId}
            </button>
            <button
              type="button"
              onClick={() => setScope('all')}
              style={{
                padding: '5px 10px',
                borderRadius: 6,
                border: 'none',
                fontSize: 12,
                fontWeight: 700,
                cursor: 'pointer',
                background: scope === 'all' ? '#fff' : 'transparent',
                color: scope === 'all' ? '#0f172a' : '#64748b',
              }}
            >
              Toàn bộ 6 kênh
            </button>
          </div>
          <button
            type="button"
            onClick={loadAudit}
            disabled={loading}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '7px 12px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: '#fff',
              color: '#0f172a',
              fontSize: 12,
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            <RefreshCw size={14} /> {loading ? 'Đang quét...' : 'Làm mới'}
          </button>
        </div>
      </div>

      {/* Summary Cards */}
      {s && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 12 }}>
          <SummaryBox
            label="Tỷ lệ JSON hợp lệ"
            value={`${s.json_valid_rate}%`}
            sub={`${s.json_valid_count}/${s.total_checked} lượt đúng schema`}
            color={s.json_valid_rate >= 95 ? '#059669' : '#d97706'}
          />
          <SummaryBox
            label="Đã bơm Playbook"
            value={`${s.playbook_injected_rate}%`}
            sub={`${s.playbook_injected_count}/${s.total_checked} lượt có bài học`}
            color={s.playbook_injected_rate > 0 ? '#7c3aed' : '#64748b'}
          />
          <SummaryBox
            label="Điểm tuân thủ TB"
            value={`${s.avg_compliance_score}/100`}
            sub="JSON + Playbook + Độ gọn Hook"
            color="#2563eb"
          />
          <SummaryBox
            label="Độ dài Prompt TB"
            value={`${s.avg_prompt_length.toLocaleString('vi-VN')} ký tự`}
            sub={s.avg_prompt_length > 15000 ? 'Khá dài — nên giữ chỉ đạo gọn' : 'Gọn, dễ tuân thủ'}
            color={s.avg_prompt_length > 15000 ? '#d97706' : '#059669'}
          />
        </div>
      )}

      {/* Table */}
      <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', overflow: 'hidden' }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ background: '#f8fafc', borderBottom: '1px solid #e2e8f0', color: '#475569', textAlign: 'left' }}>
                <th style={{ padding: '11px 14px' }}>Thời gian & Kênh</th>
                <th style={{ padding: '11px 12px' }}>JSON Schema</th>
                <th style={{ padding: '11px 12px' }}>Playbook / Tối ưu</th>
                <th style={{ padding: '11px 12px' }}>Hook thực tế ChatGPT viết</th>
                <th style={{ padding: '11px 12px', textAlign: 'right' }}>Điểm</th>
                <th style={{ padding: '11px 14px', textAlign: 'right' }}>Chi tiết</th>
              </tr>
            </thead>
            <tbody>
              {(data?.items || []).length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ padding: 28, textAlign: 'center', color: '#64748b' }}>
                    Chưa có log ChatGPT gần đây cho bộ lọc này.
                  </td>
                </tr>
              ) : (
                (data?.items || []).map((item) => (
                  <tr key={item.filename} style={{ borderBottom: '1px solid #f1f5f9' }}>
                    <td style={{ padding: '11px 14px', whiteSpace: 'nowrap' }}>
                      <div style={{ fontWeight: 700, color: '#0f172a' }}>{item.channel_id}</div>
                      <div style={{ fontSize: 11, color: '#64748b' }}>
                        {item.timestamp.replace('T', ' ').slice(0, 19)} · {item.source_type}
                      </div>
                    </td>
                    <td style={{ padding: '11px 12px' }}>
                      {item.json_valid ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: '#059669', fontWeight: 700, fontSize: 12 }}>
                          <CheckCircle2 size={14} /> Đúng JSON
                        </span>
                      ) : (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: '#dc2626', fontWeight: 700, fontSize: 12 }}>
                          <XCircle size={14} /> Lỗi JSON
                        </span>
                      )}
                    </td>
                    <td style={{ padding: '11px 12px' }}>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                        <span
                          style={{
                            fontSize: 11,
                            fontWeight: 700,
                            color: item.playbook_injected ? '#7c3aed' : '#94a3b8',
                          }}
                        >
                          {item.playbook_injected ? '✅ Đã bơm Playbook' : '⏳ Chưa có Playbook'}
                        </span>
                        {item.directive_injected && (
                          <span style={{ fontSize: 11, fontWeight: 700, color: '#0891b2' }}>
                            ✨ Đã bơm Prompt tối ưu
                          </span>
                        )}
                      </div>
                    </td>
                    <td style={{ padding: '11px 12px', maxWidth: 380 }}>
                      <div style={{ color: '#0f172a', fontWeight: 600, fontSize: 12 }}>
                        {item.hook_preview || item.title_preview || '(Trống)'}
                      </div>
                      <div style={{ fontSize: 11, color: '#64748b', marginTop: 2 }}>
                        {item.hook_word_count > 0 ? `${item.hook_word_count} từ` : ''} · {item.compliance_notes.slice(0, 2).join(' · ')}
                      </div>
                    </td>
                    <td style={{ padding: '11px 12px', textAlign: 'right', fontWeight: 800, color: item.compliance_score >= 80 ? '#059669' : '#d97706' }}>
                      {item.compliance_score}/100
                    </td>
                    <td style={{ padding: '11px 14px', textAlign: 'right' }}>
                      <button
                        type="button"
                        onClick={() => openDetail(item.filename)}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 4,
                          padding: '5px 10px',
                          borderRadius: 6,
                          border: '1px solid #cbd5e1',
                          background: '#fff',
                          color: '#334155',
                          fontSize: 12,
                          fontWeight: 600,
                          cursor: 'pointer',
                        }}
                      >
                        <Eye size={13} /> Soi log
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Modal Detail */}
      {(detail || detailLoading) && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(15, 23, 42, 0.55)',
            zIndex: 1000,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 20,
          }}
          onClick={() => setDetail(null)}
        >
          <div
            style={{
              background: '#fff',
              borderRadius: 14,
              width: '100%',
              maxWidth: 960,
              maxHeight: '86vh',
              overflow: 'hidden',
              display: 'flex',
              flexDirection: 'column',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ padding: '14px 18px', borderBottom: '1px solid #e2e8f0', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div style={{ fontWeight: 800, fontSize: 15, color: '#0f172a' }}>
                Chi Tiết Log ChatGPT: {detail?.filename || 'Đang tải...'}
              </div>
              <button
                type="button"
                onClick={() => setDetail(null)}
                style={{ border: 'none', background: 'transparent', cursor: 'pointer', color: '#64748b' }}
              >
                <X size={20} />
              </button>
            </div>
            <div style={{ padding: 18, overflowY: 'auto', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 6, color: '#334155' }}>
                  Prompt đã gửi cho ChatGPT ({detail?.prompt.length.toLocaleString('vi-VN')} ký tự)
                </div>
                <pre
                  style={{
                    background: '#f8fafc',
                    border: '1px solid #e2e8f0',
                    borderRadius: 8,
                    padding: 12,
                    fontSize: 11,
                    whiteSpace: 'pre-wrap',
                    maxHeight: '60vh',
                    overflowY: 'auto',
                    margin: 0,
                  }}
                >
                  {detail?.prompt || ''}
                </pre>
              </div>
              <div>
                <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 6, color: '#059669' }}>
                  JSON ChatGPT trả về (parsed_result)
                </div>
                <pre
                  style={{
                    background: '#f0fdf4',
                    border: '1px solid #bbf7d0',
                    borderRadius: 8,
                    padding: 12,
                    fontSize: 11,
                    whiteSpace: 'pre-wrap',
                    maxHeight: '60vh',
                    overflowY: 'auto',
                    margin: 0,
                  }}
                >
                  {detail?.parsed_result ? JSON.stringify(detail.parsed_result, null, 2) : detail?.raw_response || '(Trống)'}
                </pre>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function SummaryBox({ label, value, sub, color }: { label: string; value: string; sub: string; color: string }) {
  return (
    <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: '14px 16px' }}>
      <div style={{ fontSize: 12, fontWeight: 700, color: '#64748b' }}>{label}</div>
      <div style={{ fontSize: 24, fontWeight: 900, color, marginTop: 4 }}>{value}</div>
      <div style={{ fontSize: 11, color: '#64748b', marginTop: 2 }}>{sub}</div>
    </div>
  );
}
