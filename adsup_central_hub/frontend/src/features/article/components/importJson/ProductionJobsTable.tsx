import { Clapperboard, FileJson, Film, RefreshCw, Search, ShieldCheck } from 'lucide-react';
import type { JobMeta } from './types';

interface ProductionJobsTableProps {
  jobs: JobMeta[];
  jobsLoading: boolean;
  detailLoading: string;
  planBusy: string;
  renderBusy: string;
  finalBusy: string;
  onRefresh: () => void;
  onOpenJob: (jobId: string) => void;
  onApproveJob: (jobId: string) => void;
  onRunMediaPlan: (jobId: string) => void;
  onRunRenderPreview: (jobId: string) => void;
  onRunRenderFinal: (jobId: string) => void;
}

function statusColor(status: string) {
  if (status === 'blocked' || status === 'qa_failed') return 'var(--danger)';
  if (status === 'needs_review' || status === 'assets_partial') return '#eab308';
  if (status === 'imported') return 'var(--text-secondary)';
  return 'var(--success)';
}

function jobLocked(job: JobMeta) {
  return !job.passed || (job.status === 'needs_review' && !job.operator_approved);
}

export function ProductionJobsTable({
  jobs,
  jobsLoading,
  detailLoading,
  planBusy,
  renderBusy,
  finalBusy,
  onRefresh,
  onOpenJob,
  onApproveJob,
  onRunMediaPlan,
  onRunRenderPreview,
  onRunRenderFinal,
}: ProductionJobsTableProps) {
  return (
    <div className="card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h3>🗂️ Production jobs</h3>
        <button className="btn btn-ghost" onClick={onRefresh}>
          <RefreshCw size={16} /> Làm mới
        </button>
      </div>
      <p style={{ color: 'var(--text-secondary)', fontSize: '0.8rem', marginTop: '0.35rem' }}>
        Job do pipeline tự lưu sau khi ChatGPT trả JSON, hoặc do bạn nhập tay ở trên. Cùng một JSON + cùng kênh luôn là một job (không trùng).
      </p>
      <div style={{ marginTop: '1rem', overflowX: 'auto' }}>
        <table style={{ width: '100%', textAlign: 'left', borderCollapse: 'collapse', fontSize: '0.85rem' }}>
          <thead>
            <tr style={{ borderBottom: '1px solid var(--border)' }}>
              <th style={{ padding: '0.65rem' }}>Job</th>
              <th style={{ padding: '0.65rem' }}>Kênh</th>
              <th style={{ padding: '0.65rem' }}>Trạng thái</th>
              <th style={{ padding: '0.65rem', width: 70 }}>Beats</th>
              <th style={{ padding: '0.65rem' }}>Nguồn</th>
              <th style={{ padding: '0.65rem', width: 150 }}>Tạo lúc</th>
              <th style={{ padding: '0.65rem', width: 140 }}>Hành động</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => (
              <tr key={job.job_id} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)' }}>
                <td style={{ padding: '0.65rem', fontFamily: 'monospace', fontSize: '0.78rem' }}>{job.job_id}</td>
                <td style={{ padding: '0.65rem' }}>{job.channel_id || '-'}</td>
                <td style={{ padding: '0.65rem', color: statusColor(job.status), fontWeight: 600 }}>{job.status}</td>
                <td style={{ padding: '0.65rem' }}>{job.beat_count}</td>
                <td style={{ padding: '0.65rem', wordBreak: 'break-all', color: 'var(--text-secondary)', fontSize: '0.78rem' }}>
                  {job.source_url || '-'}
                </td>
                <td style={{ padding: '0.65rem', color: 'var(--text-secondary)' }}>
                  {job.created_at ? new Date(job.created_at).toLocaleString('vi-VN') : '-'}
                </td>
                <td style={{ padding: '0.65rem' }}>
                  <div style={{ display: 'flex', gap: '0.25rem' }}>
                    <button
                      className="btn btn-ghost"
                      style={{ padding: '0.35rem 0.55rem' }}
                      onClick={() => onOpenJob(job.job_id)}
                      disabled={detailLoading === job.job_id}
                      title="Xem storyboard"
                    >
                      <FileJson size={16} />
                    </button>
                    {job.status === 'needs_review' && !job.operator_approved && (
                      <button
                        className="btn btn-ghost"
                        style={{ padding: '0.35rem 0.55rem', color: '#eab308' }}
                        onClick={() => onApproveJob(job.job_id)}
                        disabled={detailLoading === job.job_id}
                        title="Duyệt job (tự kiểm tra evidence bằng tay xong mới bấm)"
                      >
                        <ShieldCheck size={16} />
                      </button>
                    )}
                    <button
                      className="btn btn-ghost"
                      style={{ padding: '0.35rem 0.55rem' }}
                      onClick={() => onRunMediaPlan(job.job_id)}
                      disabled={planBusy === job.job_id || jobLocked(job)}
                      title={job.passed ? 'Tìm tư liệu Pexels cho từng beat' : 'Job bị chặn bởi validation'}
                    >
                      <Search size={16} />
                    </button>
                    <button
                      className="btn btn-ghost"
                      style={{ padding: '0.35rem 0.55rem' }}
                      onClick={() => onRunRenderPreview(job.job_id)}
                      disabled={renderBusy === job.job_id || finalBusy !== '' || jobLocked(job) || job.status === 'graphics_only'}
                      title={job.status === 'graphics_only' ? 'Cần tìm được B-roll thật trước khi render' : job.passed ? 'Render preview không voice' : 'Job bị chặn bởi validation'}
                    >
                      <Film size={16} />
                    </button>
                    <button
                      className="btn btn-ghost"
                      style={{ padding: '0.35rem 0.55rem' }}
                      onClick={() => onRunRenderFinal(job.job_id)}
                      disabled={finalBusy === job.job_id || renderBusy !== '' || jobLocked(job) || job.status === 'graphics_only'}
                      title={job.status === 'graphics_only' ? 'Cần tìm được B-roll thật trước khi dựng video' : job.passed ? 'Dựng video hoàn chỉnh (TTS + phụ đề + BGM)' : 'Job bị chặn bởi validation'}
                    >
                      <Clapperboard size={16} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
            {!jobsLoading && jobs.length === 0 && (
              <tr>
                <td colSpan={7} style={{ padding: '1rem', textAlign: 'center', color: 'var(--text-secondary)' }}>
                  Chưa có job nào.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
