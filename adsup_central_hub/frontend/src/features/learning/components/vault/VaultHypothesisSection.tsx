import { useState } from 'react';
import { AlertTriangle, CheckCircle2, FlaskConical, Link2, Plus, XCircle } from 'lucide-react';
import { learningApi } from '../../../../api/learningApi';
import {
  EXPERIMENT_VARIABLE_LABELS,
  EXPERIMENT_VARIABLE_PRESETS,
  PRIMARY_METRIC_LABELS,
  type ExperimentValidationResult,
  type ExperimentVariableKey,
  type KnowledgeEntry,
  type LearningHypothesis,
  type PrimaryMetricKey,
} from '../../types';
import { cardStyle, inputStyle } from './vaultStyles';

interface VaultHypothesisSectionProps {
  channelId: string;
  channelDisplayName: string;
  entries: KnowledgeEntry[];
  hypotheses: LearningHypothesis[];
  busy: string;
  setBusy: (value: string) => void;
  setBanner: (banner: { type: 'ok' | 'err'; text: string } | null) => void;
  onReload: () => Promise<void>;
}

export function VaultHypothesisSection({
  channelId,
  channelDisplayName,
  entries,
  hypotheses,
  busy,
  setBusy,
  setBanner,
  onReload,
}: VaultHypothesisSectionProps) {
  const [hypText, setHypText] = useState('');
  const [hypMetric, setHypMetric] = useState<PrimaryMetricKey>('median_watch_percentage');
  const [hypKnowledgeId, setHypKnowledgeId] = useState<string>('');
  const [hypTestedVar, setHypTestedVar] = useState<ExperimentVariableKey>('hook_type');
  const [hypExtraVars, setHypExtraVars] = useState<ExperimentVariableKey[]>([]);
  const [hypControlVal, setHypControlVal] = useState<string>('result');
  const [hypTreatmentVal, setHypTreatmentVal] = useState<string>('conflict');
  const [hypStoryType, setHypStoryType] = useState<string>('');
  const [hypAutoCreateExp, setHypAutoCreateExp] = useState<boolean>(true);
  const [hypDesignCheck, setHypDesignCheck] = useState<ExperimentValidationResult | null>(null);

  const handleSelectTestedVar = (nextVar: ExperimentVariableKey) => {
    setHypTestedVar(nextVar);
    const preset = EXPERIMENT_VARIABLE_PRESETS[nextVar];
    setHypControlVal(preset.control);
    setHypTreatmentVal(preset.treatment);
    setHypExtraVars((prev) => prev.filter((v) => v !== nextVar));
    setHypDesignCheck(null);
  };

  const handleToggleExtraVar = async (extraVar: ExperimentVariableKey) => {
    const nextExtras = hypExtraVars.includes(extraVar)
      ? hypExtraVars.filter((v) => v !== extraVar)
      : [...hypExtraVars, extraVar];
    setHypExtraVars(nextExtras);
    if (nextExtras.length === 0) {
      setHypDesignCheck(null);
      return;
    }
    try {
      const check = await learningApi.validateExperiment<ExperimentValidationResult>({
        tested_variable: hypTestedVar,
        changed_variables: [hypTestedVar, ...nextExtras],
        primary_metric: hypMetric,
      });
      setHypDesignCheck(check);
    } catch {
      setHypDesignCheck({
        valid: false,
        tested_variable: hypTestedVar,
        changed_variables: [hypTestedVar, ...nextExtras],
        held_constant: [],
        warnings: [
          `Cảnh báo P2 #11: Không được thay đổi đồng thời ${1 + nextExtras.length} biến (${[hypTestedVar, ...nextExtras].join(', ')}). Mỗi thử nghiệm chỉ được thay đổi đúng 1 biến.`,
        ],
        errors: ['MULTI_VARIABLE_EXPERIMENT_NOT_ALLOWED'],
      });
    }
  };

  const handleCreateHypothesis = async (e: React.FormEvent) => {
    e.preventDefault();
    if (hypText.trim().length < 8) {
      setBanner({ type: 'err', text: 'Nội dung giả thuyết tối thiểu 8 ký tự.' });
      return;
    }
    if (hypExtraVars.length > 0) {
      setBanner({
        type: 'err',
        text: `Cảnh báo P2 #11: Đang chọn nhiều hơn 1 biến thay đổi (${[hypTestedVar, ...hypExtraVars].join(', ')}). Hãy bỏ chọn các biến phụ và chỉ giữ 1 biến tested_variable.`,
      });
      return;
    }
    setBusy('hyp');
    setBanner(null);
    try {
      const created = await learningApi.createHypothesis<{ hypothesis: LearningHypothesis }>({
        channel_id: channelId,
        hypothesis: hypText.trim(),
        primary_metric: hypMetric,
        linked_entry_id: hypKnowledgeId ? Number(hypKnowledgeId) : undefined,
        tested_variable: hypTestedVar,
        story_type: hypStoryType.trim() || undefined,
        control_value: hypAutoCreateExp ? hypControlVal.trim() : undefined,
        treatment_value: hypAutoCreateExp ? hypTreatmentVal.trim() : undefined,
        changed_variables: [hypTestedVar, ...hypExtraVars],
        auto_create_experiment: hypAutoCreateExp,
        min_sample_per_arm: 30,
      });
      setHypText('');
      setHypStoryType('');
      setHypExtraVars([]);
      setHypDesignCheck(null);
      const expNote = created.hypothesis?.experiment_id
        ? ` · Đã liên kết Experiment ${created.hypothesis.experiment_id} (biến: ${hypTestedVar}, ngưỡng ≥30 video/nhánh)`
        : '';
      setBanner({
        type: 'ok',
        text: `Đã tạo giả thuyết #${created.hypothesis?.id ?? ''} ở trạng thái collecting_data cho kênh ${channelDisplayName}${expNote}.`,
      });
      await onReload();
    } catch (err) {
      setBanner({ type: 'err', text: String(err) });
    } finally {
      setBusy('');
    }
  };

  return (
    <div style={cardStyle}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: 15, display: 'flex', alignItems: 'center', gap: 6, color: '#0f172a' }}>
            <FlaskConical size={17} color="#059669" />
            Kiểm Chứng Giả Thuyết &amp; Experiment Manager ({channelDisplayName})
          </h3>
          <p style={{ margin: '3px 0 0', fontSize: 12, color: '#64748b' }}>
            Chuỗi truy vết: <strong>knowledge_id → hypothesis_id → experiment_id → control/treatment (≥30 video/nhánh cùng kênh &amp; story_type)</strong>.
            Chỉ thay đổi 1 biến duy nhất; ưu tiên retention/completion/share/save/follow; không tự điền 0 khi thiếu chỉ số và không xác nhận cưỡng bức khi thiếu mẫu.
          </p>
        </div>
      </div>

      <form
        onSubmit={handleCreateHypothesis}
        style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 14, padding: 12, background: '#f8fafc', borderRadius: 10, border: '1px solid #e2e8f0' }}
      >
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <input
            type="text"
            value={hypText}
            onChange={(e) => setHypText(e.target.value)}
            placeholder="Đặt giả thuyết kiểm chứng (VD: Dùng hook kiểu conflict thay result giúp tăng Retention 6s & tỷ lệ xem hết video)..."
            style={{ ...inputStyle, flex: 2, minWidth: 260 }}
          />
          <select
            value={hypMetric}
            onChange={(e) => setHypMetric(e.target.value as PrimaryMetricKey)}
            style={{ ...inputStyle, flex: 1, minWidth: 230 }}
            title="Chỉ số chính ưu tiên retention, completion, share, save, follow (lượt xem chỉ là chỉ số phụ)"
          >
            {(Object.entries(PRIMARY_METRIC_LABELS) as [PrimaryMetricKey, string][]).map(([key, label]) => (
              <option key={key} value={key}>
                Chỉ số chính: {label}
              </option>
            ))}
          </select>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 8 }}>
          <div>
            <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 3 }}>
              Bài học liên kết (knowledge_id)
            </label>
            <select value={hypKnowledgeId} onChange={(e) => setHypKnowledgeId(e.target.value)} style={inputStyle}>
              <option value="">-- Không gắn thẻ cụ thể --</option>
              {entries.slice(0, 60).map((ent) => (
                <option key={ent.id} value={String(ent.id)}>
                  #{ent.id} · {ent.title.slice(0, 48)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 3 }}>
              Biến thử duy nhất (tested_variable)
            </label>
            <select
              value={hypTestedVar}
              onChange={(e) => handleSelectTestedVar(e.target.value as ExperimentVariableKey)}
              style={inputStyle}
            >
              {(Object.entries(EXPERIMENT_VARIABLE_LABELS) as [ExperimentVariableKey, string][]).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 3 }}>
              Nhánh Control ({EXPERIMENT_VARIABLE_PRESETS[hypTestedVar].hint})
            </label>
            <input type="text" value={hypControlVal} onChange={(e) => setHypControlVal(e.target.value)} disabled={!hypAutoCreateExp} style={inputStyle} />
          </div>

          <div>
            <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 3 }}>
              Nhánh Treatment (khác Control)
            </label>
            <input type="text" value={hypTreatmentVal} onChange={(e) => setHypTreatmentVal(e.target.value)} disabled={!hypAutoCreateExp} style={inputStyle} />
          </div>

          <div>
            <label style={{ display: 'block', fontSize: 11, fontWeight: 700, color: '#475569', marginBottom: 3 }}>
              Khóa story_type (tùy chọn)
            </label>
            <input type="text" value={hypStoryType} onChange={(e) => setHypStoryType(e.target.value)} placeholder="VD: explainer, news..." style={inputStyle} />
          </div>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8, fontSize: 11, color: '#475569' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 5 }}>
            <span style={{ fontWeight: 700, color: '#334155' }}>Các biến giữ cố định:</span>
            {(Object.keys(EXPERIMENT_VARIABLE_LABELS) as ExperimentVariableKey[])
              .filter((k) => k !== hypTestedVar)
              .map((k) => {
                const isConflict = hypExtraVars.includes(k);
                return (
                  <button
                    key={k}
                    type="button"
                    onClick={() => handleToggleExtraVar(k)}
                    title="Giữ nguyên biến này (nhấn thử nếu muốn kiểm tra cảnh báo thay đổi nhiều biến)"
                    style={{
                      padding: '2px 7px',
                      borderRadius: 999,
                      border: `1px solid ${isConflict ? '#fca5a5' : '#cbd5e1'}`,
                      background: isConflict ? '#fee2e2' : '#fff',
                      color: isConflict ? '#991b1b' : '#475569',
                      fontSize: 11,
                      cursor: 'pointer',
                    }}
                  >
                    {isConflict ? `⚠ Đang đổi thêm: ${k}` : `🔒 ${k}`}
                  </button>
                );
              })}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 12, color: '#334155', cursor: 'pointer' }}>
              <input type="checkbox" checked={hypAutoCreateExp} onChange={(e) => setHypAutoCreateExp(e.target.checked)} />
              Tạo &amp; liên kết Experiment (≥30 video/nhánh)
            </label>

            <button
              type="submit"
              disabled={!!busy || hypExtraVars.length > 0}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '8px 14px',
                borderRadius: 8,
                border: 'none',
                background: hypExtraVars.length > 0 ? '#94a3b8' : '#059669',
                color: '#fff',
                fontWeight: 700,
                fontSize: 13,
                cursor: busy || hypExtraVars.length > 0 ? 'not-allowed' : 'pointer',
              }}
            >
              <Plus size={15} />
              Tạo Giả Thuyết &amp; Experiment
            </button>
          </div>
        </div>

        {hypDesignCheck && !hypDesignCheck.valid && (
          <div
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              gap: 8,
              padding: '8px 10px',
              borderRadius: 8,
              background: '#fef2f2',
              border: '1px solid #fecaca',
              color: '#991b1b',
              fontSize: 12,
              fontWeight: 600,
            }}
          >
            <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 1 }} />
            <div>{hypDesignCheck.warnings[0] || hypDesignCheck.errors[0]}</div>
          </div>
        )}
      </form>

      {hypotheses.length === 0 ? (
        <div style={{ fontSize: 13, color: '#64748b', padding: 14, textAlign: 'center', background: '#f8fafc', borderRadius: 8 }}>
          Chưa có giả thuyết nào cho kênh này. Hãy tạo giả thuyết gắn 1 biến thử (tested_variable) &amp; Experiment đơn biến để kiểm chứng bằng dữ liệu video thật.
        </div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
            <thead>
              <tr style={{ background: '#f8fafc', color: '#475569', textAlign: 'left' }}>
                <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Giả thuyết &amp; Chuỗi liên kết</th>
                <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Chỉ số chính &amp; Phụ</th>
                <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Tiến độ mẫu (≥30/nhánh)</th>
                <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Control → Treatment</th>
                <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Trạng thái</th>
                <th style={{ padding: '8px 10px', borderBottom: '1px solid #e2e8f0' }}>Kết luận / Báo cáo tạm thời</th>
              </tr>
            </thead>
            <tbody>
              {hypotheses.map((h) => {
                const minArm = h.min_sample_per_arm ?? 30;
                const ctrlCnt = h.control_count ?? 0;
                const trtCnt = h.treatment_count ?? 0;
                const missCtrl = h.missing_control ?? Math.max(0, minArm - ctrlCnt);
                const missTrt = h.missing_treatment ?? Math.max(0, minArm - trtCnt);
                const ctrlPct = Math.min(100, Math.round((ctrlCnt / minArm) * 100));
                const trtPct = Math.min(100, Math.round((trtCnt / minArm) * 100));
                const metricKey = (h.primary_metric || h.target_metric) as PrimaryMetricKey;
                const metricLabel = PRIMARY_METRIC_LABELS[metricKey] || h.target_metric;
                const prov = h.provisional_report;
                const isFinal = h.status === 'validated' || h.status === 'rejected';
                const displayCtrl = isFinal ? h.baseline_value : (prov?.control_value ?? h.baseline_value);
                const displayTrt = isFinal ? h.observed_value : (prov?.treatment_value ?? h.observed_value);
                const displayDelta = isFinal ? h.delta_pct : (prov?.provisional_delta_pct ?? h.delta_pct);
                const secTrt =
                  h.secondary_metrics &&
                  (h.secondary_metrics.treatment || h.secondary_metrics.variant || Object.values(h.secondary_metrics)[1]);

                return (
                  <tr key={h.id} style={{ borderBottom: '1px solid #f1f5f9', verticalAlign: 'top' }}>
                    <td style={{ padding: '9px 10px', color: '#0f172a', maxWidth: 320 }}>
                      <div style={{ fontWeight: 600 }}>{h.hypothesis}</div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 4, fontSize: 11 }}>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 3, background: '#f1f5f9', color: '#334155', padding: '1px 6px', borderRadius: 4 }}>
                          <Link2 size={11} />
                          {h.linked_entry_id ? `Knowledge #${h.linked_entry_id}` : 'Chưa gắn thẻ'} → Hyp #{h.id} → {h.experiment_id || 'Chưa gắn Exp'}
                        </span>
                        {h.tested_variable && (
                          <span style={{ background: '#ede9fe', color: '#5b21b6', padding: '1px 6px', borderRadius: 4, fontWeight: 600 }}>
                            Biến: {h.tested_variable}
                          </span>
                        )}
                        {h.story_type && (
                          <span style={{ background: '#e0f2fe', color: '#075985', padding: '1px 6px', borderRadius: 4 }}>
                            story_type: {h.story_type}
                          </span>
                        )}
                      </div>
                    </td>

                    <td style={{ padding: '9px 10px', color: '#334155', minWidth: 160 }}>
                      <div style={{ fontWeight: 600 }}>{metricLabel}</div>
                      <div style={{ fontSize: 11, color: '#64748b', marginTop: 3 }}>
                        Views phụ (chuẩn hóa):{' '}
                        {secTrt?.normalized_views_ratio != null ? `${secTrt.normalized_views_ratio.toFixed(2)}x` : '—'}
                      </div>
                    </td>

                    <td style={{ padding: '9px 10px', minWidth: 185 }}>
                      <div style={{ fontSize: 11, color: '#334155', marginBottom: 4 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                          <span>Control: <strong>{ctrlCnt}/{minArm}</strong></span>
                          <span style={{ color: missCtrl > 0 ? '#b45309' : '#059669', fontWeight: 600 }}>
                            {missCtrl > 0 ? `thiếu ${missCtrl}` : 'đủ mẫu'}
                          </span>
                        </div>
                        <div style={{ height: 5, borderRadius: 99, background: '#e2e8f0', overflow: 'hidden', marginTop: 2 }}>
                          <div style={{ width: `${ctrlPct}%`, height: '100%', background: missCtrl > 0 ? '#f59e0b' : '#10b981' }} />
                        </div>
                      </div>
                      <div style={{ fontSize: 11, color: '#334155' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                          <span>Treatment: <strong>{trtCnt}/{minArm}</strong></span>
                          <span style={{ color: missTrt > 0 ? '#b45309' : '#059669', fontWeight: 600 }}>
                            {missTrt > 0 ? `thiếu ${missTrt}` : 'đủ mẫu'}
                          </span>
                        </div>
                        <div style={{ height: 5, borderRadius: 99, background: '#e2e8f0', overflow: 'hidden', marginTop: 2 }}>
                          <div style={{ width: `${trtPct}%`, height: '100%', background: missTrt > 0 ? '#f59e0b' : '#10b981' }} />
                        </div>
                      </div>
                    </td>

                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                      <div>
                        {displayCtrl !== null && displayCtrl !== undefined ? displayCtrl.toLocaleString() : '—'}
                        {' → '}
                        {displayTrt !== null && displayTrt !== undefined ? displayTrt.toLocaleString() : '—'}
                        {displayDelta !== null && displayDelta !== undefined && (
                          <span style={{ marginLeft: 6, fontWeight: 700, color: displayDelta >= 0 ? '#059669' : '#dc2626' }}>
                            ({displayDelta >= 0 ? '+' : ''}
                            {displayDelta}%)
                          </span>
                        )}
                      </div>
                      {!isFinal && prov?.provisional_only && (
                        <div style={{ fontSize: 10, color: '#b45309', fontWeight: 600, marginTop: 2 }}>
                          Báo cáo tạm thời (chưa đủ mẫu)
                        </div>
                      )}
                    </td>

                    <td style={{ padding: '9px 10px', whiteSpace: 'nowrap' }}>
                      {h.status === 'validated' ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: '#059669', fontWeight: 700 }}>
                          <CheckCircle2 size={14} /> Đã xác nhận
                        </span>
                      ) : h.status === 'rejected' ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: '#dc2626', fontWeight: 700 }}>
                          <XCircle size={14} /> Bị bác bỏ
                        </span>
                      ) : (
                        <span
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 4,
                            padding: '2px 7px',
                            borderRadius: 6,
                            background: '#fef3c7',
                            color: '#92400e',
                            fontWeight: 700,
                            fontSize: 11,
                          }}
                        >
                          collecting_data
                        </span>
                      )}
                    </td>

                    <td style={{ padding: '9px 10px', color: '#475569', fontSize: 12, maxWidth: 280 }}>
                      {h.evidence_note || `Chờ đủ ≥${minArm} video/nhánh (còn thiếu ${missCtrl} control, ${missTrt} treatment)`}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
