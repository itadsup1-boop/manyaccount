import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Lock, RotateCcw, ShieldCheck, Sparkles } from 'lucide-react';

interface OptimizerState {
  channel_id: string;
  active_version: number;
  active_directive: string;
  active_updated_at: string;
  pending_directive: string;
  pending_rationale: string;
  pending_created_at: string;
  pending_model: string;
  history: Array<{ version: number; directive: string; updated_at: string }>;
}

export function PromptOptimizerPanel({ channelId }: { channelId: string }) {
  const [state, setState] = useState<OptimizerState | null>(null);
  const [busy, setBusy] = useState<string>('');
  const [msg, setMsg] = useState<string>('');
  const [err, setErr] = useState<string>('');

  const loadState = useCallback(async () => {
    try {
      const res = await fetch(`/api/learning/prompt-optimizer/${encodeURIComponent(channelId)}`);
      if (res.ok) setState(await res.json());
    } catch {
      // ignore
    }
  }, [channelId]);

  useEffect(() => {
    setMsg('');
    setErr('');
    loadState();
  }, [loadState]);

  const callAction = async (action: 'propose' | 'approve' | 'reject' | 'rollback', successText: string) => {
    setBusy(action);
    setMsg('');
    setErr('');
    try {
      const res = await fetch(`/api/learning/prompt-optimizer/${encodeURIComponent(channelId)}/${action}`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      if (data.state) setState(data.state);
      else await loadState();
      setMsg(successText);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Thao tác thất bại');
    } finally {
      setBusy('');
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Locked JSON Schema Banner */}
      <div
        style={{
          background: '#ecfdf5',
          border: '1px solid #a7f3d0',
          borderRadius: 12,
          padding: '12px 16px',
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          color: '#065f46',
          fontSize: 13,
        }}
      >
        <Lock size={18} />
        <div>
          <strong>Cơ chế Khóa Cứng Cấu Trúc JSON (100% An Toàn):</strong> AI chỉ tối ưu phần{' '}
          <strong>văn phong Hook / nhịp kịch bản / lỗi cần tránh</strong> cho riêng kênh <code>{channelId}</code>. Toàn bộ{' '}
          <code>HỢP ĐỒNG OUTPUT JSON</code>, tên field, và dữ liệu giữa các kênh đều bị <strong>khóa cứng trong code</strong> và chặn bằng Guardrail trước khi duyệt.
        </div>
      </div>

      {/* Action Bar */}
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
            <ShieldCheck size={18} color="#7c3aed" />
            Tối Ưu Chỉ Đạo Nội Dung Kênh: {channelId}
            {state && state.active_version > 0 && (
              <span style={{ fontSize: 12, padding: '2px 8px', borderRadius: 999, background: '#eef2ff', color: '#4338ca', fontWeight: 700 }}>
                Đang chạy v{state.active_version}
              </span>
            )}
          </div>
          <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>
            Được bơm ngay trước Hợp đồng JSON trong <code>prompt_builder.py</code> để ChatGPT ghi nhớ tốt nhất mà không vỡ JSON.
          </div>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button
            type="button"
            disabled={!!busy}
            onClick={() =>
              callAction('propose', `AI đã tạo bản đề xuất tối ưu mới cho kênh ${channelId}. Hãy xem Diff bên dưới trước khi duyệt!`)
            }
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '8px 14px',
              borderRadius: 8,
              border: 'none',
              background: '#7c3aed',
              color: '#fff',
              fontSize: 13,
              fontWeight: 700,
              cursor: busy ? 'wait' : 'pointer',
            }}
          >
            <Sparkles size={15} />
            {busy === 'propose' ? 'Gemini đang phân tích...' : 'AI Đề Xuất Tối Ưu Kênh Này'}
          </button>

          {state && state.active_version > 0 && (
            <button
              type="button"
              disabled={!!busy}
              onClick={() => callAction('rollback', `Đã khôi phục Chỉ đạo Prompt kênh ${channelId} về phiên bản trước!`)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 12px',
                borderRadius: 8,
                border: '1px solid #cbd5e1',
                background: '#fff',
                color: '#334155',
                fontSize: 13,
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              <RotateCcw size={14} /> Rollback bản cũ
            </button>
          )}
        </div>
      </div>

      {msg && (
        <div style={{ background: '#ecfdf5', border: '1px solid #a7f3d0', color: '#065f46', padding: '10px 14px', borderRadius: 10, fontSize: 13 }}>
          {msg}
        </div>
      )}
      {err && (
        <div style={{ background: '#fef2f2', border: '1px solid #fecaca', color: '#b91c1c', padding: '10px 14px', borderRadius: 10, fontSize: 13, display: 'flex', alignItems: 'center', gap: 8 }}>
          <AlertTriangle size={15} /> {err}
        </div>
      )}

      {/* Side-by-side Diff View */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 14 }}>
        {/* Active */}
        <div style={{ background: '#fff', borderRadius: 12, border: '1px solid #e2e8f0', padding: 16 }}>
          <div style={{ fontWeight: 700, fontSize: 14, color: '#0f172a', marginBottom: 8 }}>
            📌 Bản Đang Áp Dụng {state?.active_version ? `(v${state.active_version})` : '(Mặc định)'}
          </div>
          <pre
            style={{
              background: '#f8fafc',
              border: '1px solid #e2e8f0',
              borderRadius: 8,
              padding: 12,
              fontSize: 12,
              whiteSpace: 'pre-wrap',
              minHeight: 150,
              margin: 0,
              color: state?.active_directive ? '#0f172a' : '#94a3b8',
            }}
          >
            {state?.active_directive || 'Chưa có Chỉ đạo tối ưu nào được kích hoạt (đang chạy bằng Prompt gốc + Playbook).'}
          </pre>
        </div>

        {/* Pending Proposal */}
        <div style={{ background: '#fff', borderRadius: 12, border: state?.pending_directive ? '2px solid #7c3aed' : '1px solid #e2e8f0', padding: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <span style={{ fontWeight: 700, fontSize: 14, color: '#6d28d9' }}>
              ✨ Đề Xuất Mới Chờ Duyệt {state?.pending_model ? `(${state.pending_model})` : ''}
            </span>
          </div>

          {state?.pending_rationale && (
            <div style={{ fontSize: 12, color: '#4c1d95', background: '#f5f3ff', padding: '8px 10px', borderRadius: 8, marginBottom: 10 }}>
              <strong>Lý do đề xuất:</strong> {state.pending_rationale}
            </div>
          )}

          <pre
            style={{
              background: state?.pending_directive ? '#faf5ff' : '#f8fafc',
              border: '1px solid #e9d5ff',
              borderRadius: 8,
              padding: 12,
              fontSize: 12,
              whiteSpace: 'pre-wrap',
              minHeight: 150,
              margin: 0,
              color: state?.pending_directive ? '#0f172a' : '#94a3b8',
            }}
          >
            {state?.pending_directive || 'Bấm "AI Đề Xuất Tối Ưu Kênh Này" để Gemini phân tích Playbook & log ChatGPT rồi tạo bản đề xuất an toàn.'}
          </pre>

          {state?.pending_directive && (
            <div style={{ display: 'flex', gap: 10, marginTop: 12 }}>
              <button
                type="button"
                disabled={!!busy}
                onClick={() =>
                  callAction('approve', `Đã duyệt & kích hoạt Chỉ đạo Prompt tối ưu mới cho kênh ${channelId}!`)
                }
                style={{
                  flex: 1,
                  padding: '9px 14px',
                  borderRadius: 8,
                  border: 'none',
                  background: '#059669',
                  color: '#fff',
                  fontWeight: 700,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                ✅ Duyệt & Áp Dụng
              </button>
              <button
                type="button"
                disabled={!!busy}
                onClick={() => callAction('reject', 'Đã từ chối bản đề xuất.')}
                style={{
                  padding: '9px 14px',
                  borderRadius: 8,
                  border: '1px solid #fecaca',
                  background: '#fef2f2',
                  color: '#b91c1c',
                  fontWeight: 700,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                Từ chối
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
