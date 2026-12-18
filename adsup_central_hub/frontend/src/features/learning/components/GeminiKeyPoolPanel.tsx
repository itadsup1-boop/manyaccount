import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, ChevronDown, ChevronUp, KeyRound, Plus, RotateCcw } from 'lucide-react';
import { learningApi } from '../../../api/learningApi';

interface GeminiKeyItem {
  index: number;
  env_name: string;
  fingerprint: string;
  masked: string;
  status: 'active' | 'cooldown' | 'invalid';
  cooldown_remaining_sec: number;
  last_error: string;
  last_reason: string;
  fail_count: number;
  success_count: number;
}

interface PoolStatus {
  keys: GeminiKeyItem[];
  total: number;
  active_count: number;
  cooldown_count: number;
  hermes_key_count: number;
  hermes_in_sync: boolean;
}

export function GeminiKeyPoolPanel() {
  const [pool, setPool] = useState<PoolStatus | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [rawInput, setRawInput] = useState('');
  const [mode, setMode] = useState<'append' | 'replace'>('append');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const fetchPool = useCallback(async () => {
    try {
      const data = await learningApi.getGeminiKeys<PoolStatus>();
      setPool(data);
    } catch {
      // silent
    }
  }, []);

  useEffect(() => {
    void fetchPool();
  }, [fetchPool]);

  const handleSave = async () => {
    if (!rawInput.trim()) return;
    setBusy(true);
    setMsg(null);
    try {
      const res = await learningApi.updateGeminiKeys<{ total: number }>({
        raw_text: rawInput,
        mode,
      });
      setRawInput('');
      setMsg({
        ok: true,
        text: `Đã lưu & đồng bộ sang Hermes Agent (${res.total} API Key trong danh sách xoay vòng).`,
      });
      await fetchPool();
    } catch (err: any) {
      setMsg({ ok: false, text: err?.message || 'Không thể lưu danh sách API Key.' });
    } finally {
      setBusy(false);
    }
  };

  const handleReset = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await learningApi.resetGeminiKeys();
      setMsg({ ok: true, text: 'Đã mở khóa cooldown cho toàn bộ Gemini API Key (Hub + Hermes).' });
      await fetchPool();
    } catch (err: any) {
      setMsg({ ok: false, text: err?.message || 'Lỗi khi reset cooldown.' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      style={{
        marginBottom: 16,
        background: '#fff',
        border: '1px solid #e2e8f0',
        borderRadius: 10,
        padding: '10px 16px',
      }}
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 10,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <span
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 13,
              fontWeight: 700,
              color: '#0f172a',
            }}
          >
            <KeyRound size={15} />
            Xoay vòng Gemini API Key:
          </span>

          <span
            style={{
              fontSize: 12,
              fontWeight: 600,
              padding: '3px 8px',
              borderRadius: 6,
              background: '#f1f5f9',
              color: '#0f172a',
            }}
          >
            {pool ? `${pool.active_count}/${pool.total} key sẵn sàng` : 'Đang kiểm tra...'}
          </span>

          {pool && pool.cooldown_count > 0 && (
            <span
              style={{
                fontSize: 12,
                fontWeight: 600,
                padding: '3px 8px',
                borderRadius: 6,
                background: '#fef3c7',
                color: '#92400e',
              }}
            >
              {pool.cooldown_count} đang tạm nghỉ quota
            </span>
          )}

          {pool?.hermes_in_sync && (
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                fontSize: 12,
                color: '#047857',
                fontWeight: 600,
              }}
            >
              <CheckCircle2 size={13} /> Đồng bộ Hermes ({pool.hermes_key_count} key)
            </span>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {pool && pool.cooldown_count > 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={handleReset}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                fontSize: 12,
                fontWeight: 600,
                padding: '5px 10px',
                borderRadius: 6,
                border: '1px solid #cbd5e1',
                background: '#fff',
                color: '#0f172a',
                cursor: 'pointer',
              }}
            >
              <RotateCcw size={13} /> Reset Cooldown
            </button>
          )}
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              fontSize: 12,
              fontWeight: 600,
              padding: '5px 10px',
              borderRadius: 6,
              border: '1px solid #cbd5e1',
              background: '#fff',
              color: '#0f172a',
              cursor: 'pointer',
            }}
          >
            {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
            {expanded ? 'Thu gọn' : 'Xem & Thêm Key'}
          </button>
        </div>
      </div>

      {expanded && (
        <div style={{ marginTop: 12, paddingTop: 12, borderTop: '1px solid #e2e8f0' }}>
          {pool && pool.keys.length > 0 && (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))',
                gap: 8,
                marginBottom: 12,
              }}
            >
              {pool.keys.map((item) => (
                <div
                  key={item.fingerprint}
                  style={{
                    padding: '8px 10px',
                    borderRadius: 8,
                    border: '1px solid #e2e8f0',
                    background: item.status === 'active' ? '#f8fafc' : '#fffbeb',
                    fontSize: 12,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontWeight: 700 }}>
                    <span>
                      #{item.index} {item.env_name}
                    </span>
                    <span
                      style={{
                        color:
                          item.status === 'active'
                            ? '#059669'
                            : item.status === 'invalid'
                              ? '#dc2626'
                              : '#d97706',
                      }}
                    >
                      {item.status === 'active'
                        ? 'Sẵn sàng'
                        : item.status === 'invalid'
                          ? 'Key lỗi'
                          : `Nghỉ ${Math.ceil(item.cooldown_remaining_sec / 60)}p`}
                    </span>
                  </div>
                  <div style={{ fontFamily: 'monospace', color: '#475569', marginTop: 3 }}>
                    {item.masked}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <textarea
              rows={3}
              value={rawInput}
              onChange={(e) => setRawInput(e.target.value)}
              placeholder="Dán thêm 1 hoặc nhiều Gemini API Key (mỗi dòng 1 key). Khi key đầu hết quota (429/402), cả Hub & Hermes sẽ tự động nhảy sang key tiếp theo..."
              style={{
                width: '100%',
                padding: '8px 10px',
                borderRadius: 8,
                border: '1px solid #cbd5e1',
                fontSize: 12,
                fontFamily: 'monospace',
                boxSizing: 'border-box',
              }}
            />
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, fontSize: 12, color: '#475569' }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, cursor: 'pointer' }}>
                  <input
                    type="radio"
                    checked={mode === 'append'}
                    onChange={() => setMode('append')}
                  />
                  Thêm nối tiếp vào danh sách hiện có
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, cursor: 'pointer' }}>
                  <input
                    type="radio"
                    checked={mode === 'replace'}
                    onChange={() => setMode('replace')}
                  />
                  Thay thế toàn bộ danh sách
                </label>
              </div>
              <button
                type="button"
                disabled={busy || !rawInput.trim()}
                onClick={handleSave}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '7px 14px',
                  borderRadius: 8,
                  border: 'none',
                  background: '#0f172a',
                  color: '#fff',
                  fontSize: 12,
                  fontWeight: 600,
                  cursor: busy ? 'wait' : 'pointer',
                }}
              >
                <Plus size={14} />
                {busy ? 'Đang lưu...' : 'Lưu & Đồng bộ Hermes'}
              </button>
            </div>
            {msg && (
              <div
                style={{
                  fontSize: 12,
                  color: msg.ok ? '#047857' : '#dc2626',
                  fontWeight: 600,
                }}
              >
                {msg.text}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
