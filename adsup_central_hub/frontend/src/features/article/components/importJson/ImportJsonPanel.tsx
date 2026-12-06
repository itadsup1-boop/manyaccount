import { useEffect, useRef, useState } from 'react';
import { Search, Upload } from 'lucide-react';
import { ImportResultCard } from './ImportResultCard';
import { ProductionJobsTable } from './ProductionJobsTable';
import {
  SAMPLE_HINT,
  type ImportResult,
  type JobMeta,
  type MediaPlan,
  type RenderFinalMeta,
  type RenderPreviewMeta,
} from './types';

export default function ImportJsonPanel({ channels }: { channels: string[] }) {
  const [jsonText, setJsonText] = useState('');
  const [channel, setChannel] = useState('');
  const [busy, setBusy] = useState<'' | 'validate' | 'import'>('');
  const [result, setResult] = useState<ImportResult | null>(null);
  const [parseError, setParseError] = useState('');
  const [jobs, setJobs] = useState<JobMeta[]>([]);
  const [jobsLoading, setJobsLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState('');
  const [planBusy, setPlanBusy] = useState('');
  const [planError, setPlanError] = useState('');
  const [mediaPlan, setMediaPlan] = useState<MediaPlan | null>(null);
  const [renderBusy, setRenderBusy] = useState('');
  const [renderError, setRenderError] = useState('');
  const [renderMeta, setRenderMeta] = useState<RenderPreviewMeta | null>(null);
  const [finalBusy, setFinalBusy] = useState('');
  const [finalError, setFinalError] = useState('');
  const [finalMeta, setFinalMeta] = useState<RenderFinalMeta | null>(null);
  const resultRef = useRef<HTMLDivElement>(null);

  const loadJobs = () => {
    setJobsLoading(true);
    fetch('/api/article/production-jobs?limit=50')
      .then((res) => res.json())
      .then((data) => setJobs(data.items || []))
      .catch(console.error)
      .finally(() => setJobsLoading(false));
  };

  useEffect(() => {
    loadJobs();
  }, []);

  const clearDownstreamState = () => {
    setPlanError('');
    setMediaPlan(null);
    setRenderError('');
    setRenderMeta(null);
    setFinalError('');
    setFinalMeta(null);
  };

  const parseDoc = (): any | null => {
    setParseError('');
    if (!jsonText.trim()) {
      setParseError('Chưa dán JSON nào.');
      return null;
    }
    try {
      const doc = JSON.parse(jsonText);
      if (!doc || typeof doc !== 'object' || Array.isArray(doc)) {
        setParseError('JSON gốc phải là một object (bắt đầu bằng { ).');
        return null;
      }
      return doc;
    } catch (err: any) {
      setParseError(`JSON không đọc được: ${err.message}`);
      return null;
    }
  };

  const send = (dryRun: boolean) => {
    const doc = parseDoc();
    if (!doc) return;
    setBusy(dryRun ? 'validate' : 'import');
    clearDownstreamState();
    const params = new URLSearchParams({ dry_run: String(dryRun) });
    if (channel) params.set('channel_id', channel);
    fetch(`/api/article/import-production-json?${params.toString()}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(doc),
    })
      .then(async (res) => {
        const data = await res.json();
        setResult(data);
        if (!dryRun && res.ok && data.job_id) loadJobs();
        setTimeout(() => resultRef.current?.scrollIntoView({ behavior: 'smooth' }), 50);
      })
      .catch((err) => setParseError(`Lỗi kết nối API: ${err.message}`))
      .finally(() => setBusy(''));
  };

  const openJob = (jobId: string) => {
    setDetailLoading(jobId);
    clearDownstreamState();
    fetch(`/api/article/production-jobs/${jobId}`)
      .then((res) => res.json())
      .then((data) => {
        if (data.job) {
          setResult({
            ok: data.validation?.passed ?? false,
            validation: data.validation || {},
            storyboard: data.storyboard || {},
            job_id: jobId,
            created: false,
          });
          setTimeout(() => resultRef.current?.scrollIntoView({ behavior: 'smooth' }), 50);
        }
      })
      .catch(console.error)
      .finally(() => setDetailLoading(''));
  };

  const runMediaPlan = (jobId: string) => {
    setPlanBusy(jobId);
    setPlanError('');
    setRenderError('');
    setRenderMeta(null);
    setFinalError('');
    setFinalMeta(null);
    fetch(`/api/article/production-jobs/${jobId}/media-plan`, { method: 'POST' })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          setPlanError(typeof data?.detail === 'string' ? data.detail : `Lỗi API ${res.status}`);
          return;
        }
        setMediaPlan(data.plan || null);
        loadJobs();
        setTimeout(() => resultRef.current?.scrollIntoView({ behavior: 'smooth' }), 50);
      })
      .catch((err) => setPlanError(`Lỗi kết nối API: ${err.message}`))
      .finally(() => setPlanBusy(''));
  };

  const runRenderPreview = (jobId: string) => {
    setRenderBusy(jobId);
    setRenderError('');
    setRenderMeta(null);
    setFinalError('');
    setFinalMeta(null);
    fetch(`/api/article/production-jobs/${jobId}/render-preview`, { method: 'POST' })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          setRenderError(typeof data?.detail === 'string' ? data.detail : `Lỗi API ${res.status}`);
          return;
        }
        setRenderMeta(data);
        loadJobs();
        setTimeout(() => resultRef.current?.scrollIntoView({ behavior: 'smooth' }), 50);
      })
      .catch((err) => setRenderError(`Lỗi kết nối API: ${err.message}`))
      .finally(() => setRenderBusy(''));
  };

  const runRenderFinal = (jobId: string) => {
    setFinalBusy(jobId);
    setFinalError('');
    setFinalMeta(null);
    fetch(`/api/article/production-jobs/${jobId}/render-final`, { method: 'POST' })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          setFinalError(typeof data?.detail === 'string' ? data.detail : `Lỗi API ${res.status}`);
          return;
        }
        setFinalMeta(data);
        loadJobs();
        setTimeout(() => resultRef.current?.scrollIntoView({ behavior: 'smooth' }), 50);
      })
      .catch((err) => setFinalError(`Lỗi kết nối API: ${err.message}`))
      .finally(() => setFinalBusy(''));
  };

  const approveJob = (jobId: string) => {
    setDetailLoading(jobId);
    fetch(`/api/article/production-jobs/${jobId}/approve`, { method: 'POST' })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          setFinalError(typeof data?.detail === 'string' ? data.detail : `Lỗi API ${res.status}`);
          return;
        }
        loadJobs();
      })
      .catch((err) => setFinalError(`Lỗi kết nối API: ${err.message}`))
      .finally(() => setDetailLoading(''));
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      <div className="card">
        <h3>📥 Import JSON kịch bản khoá</h3>
        <p style={{ color: 'var(--text-secondary)', marginTop: '0.5rem', fontSize: '0.85rem' }}>
          Dán JSON v1 do ChatGPT/Gemini trả về (schema_version: 1, 7-9 beats). JSON sai schema sẽ bị chặn trước khi dựng — không có bước gọi lại AI; hãy sửa JSON rồi import lại.
        </p>

        <div className="form-row" style={{ marginTop: '1rem' }}>
          <div className="form-group">
            <label className="form-label">Kênh (để đối chiếu hồ sơ độ dài):</label>
            <select className="form-select" value={channel} onChange={(e) => setChannel(e.target.value)}>
              <option value="">-- Lấy từ JSON / không chọn --</option>
              {channels.map((ch) => (
                <option key={ch} value={ch}>
                  {ch}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="form-group">
          <label className="form-label">Nội dung JSON:</label>
          <textarea
            className="form-input"
            style={{ minHeight: '320px', fontFamily: 'monospace', fontSize: '0.82rem', lineHeight: '1.5', resize: 'vertical' }}
            value={jsonText}
            onChange={(e) => setJsonText(e.target.value)}
            placeholder={`Dán JSON vào đây...\nVí dụ cấu trúc:\n${SAMPLE_HINT}`}
          />
        </div>

        {parseError && (
          <div style={{ color: 'var(--danger)', marginBottom: '0.75rem', fontSize: '0.85rem' }}>{parseError}</div>
        )}

        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <button className="btn btn-ghost" onClick={() => send(true)} disabled={busy !== ''}>
            <Search size={18} /> {busy === 'validate' ? 'Đang kiểm tra...' : 'Chỉ kiểm tra'}
          </button>
          <button className="btn btn-primary" onClick={() => send(false)} disabled={busy !== ''}>
            <Upload size={18} /> {busy === 'import' ? 'Đang nhập...' : 'Nhập & tạo job'}
          </button>
        </div>
      </div>

      {result && (
        <ImportResultCard
          result={result}
          resultRef={resultRef}
          planBusy={planBusy}
          planError={planError}
          mediaPlan={mediaPlan}
          renderBusy={renderBusy}
          renderError={renderError}
          renderMeta={renderMeta}
          finalBusy={finalBusy}
          finalError={finalError}
          finalMeta={finalMeta}
          onRunMediaPlan={runMediaPlan}
          onRunRenderPreview={runRenderPreview}
          onRunRenderFinal={runRenderFinal}
        />
      )}

      <ProductionJobsTable
        jobs={jobs}
        jobsLoading={jobsLoading}
        detailLoading={detailLoading}
        planBusy={planBusy}
        renderBusy={renderBusy}
        finalBusy={finalBusy}
        onRefresh={loadJobs}
        onOpenJob={openJob}
        onApproveJob={approveJob}
        onRunMediaPlan={runMediaPlan}
        onRunRenderPreview={runRenderPreview}
        onRunRenderFinal={runRenderFinal}
      />
    </div>
  );
}
