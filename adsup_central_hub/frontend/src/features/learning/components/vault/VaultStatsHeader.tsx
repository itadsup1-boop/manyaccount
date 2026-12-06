import { Cpu, FlaskConical, History } from 'lucide-react';
import {
  VERIFICATION_STAGE_LABELS,
  VERIFICATION_STAGE_STYLES,
  type KnowledgeStats,
  type VerificationStage,
} from '../../types';
import { cardStyle } from './vaultStyles';

interface VaultStatsHeaderProps {
  channelDisplayName: string;
  stats: KnowledgeStats | null;
  busy: string;
  onSelectStatusFilter: (status: string) => void;
  onBackfillPlaybooks: () => void;
  onBackfillEmbeddings: () => void;
  onEvaluateHypotheses: () => void;
}

export function VaultStatsHeader({
  channelDisplayName,
  stats,
  busy,
  onSelectStatusFilter,
  onBackfillPlaybooks,
  onBackfillEmbeddings,
  onEvaluateHypotheses,
}: VaultStatsHeaderProps) {
  return (
    <div
      style={{
        ...cardStyle,
        display: 'flex',
        flexWrap: 'wrap',
        justifyContent: 'space-between',
        alignItems: 'center',
        gap: 14,
      }}
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 18 }}>
        <div>
          <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>TỔNG TRI THỨC (ACTIVE)</div>
          <div style={{ fontSize: 22, fontWeight: 800, color: '#0f172a' }}>{stats?.total_active ?? 0}</div>
        </div>
        <div>
          <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>
            RIÊNG {channelDisplayName.toUpperCase()}
          </div>
          <div style={{ fontSize: 22, fontWeight: 800, color: '#7c3aed' }}>{stats?.channel_active ?? 0}</div>
        </div>
        <div>
          <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>TOÀN HỆ THỐNG</div>
          <div style={{ fontSize: 22, fontWeight: 800, color: '#0284c7' }}>{stats?.global_active ?? 0}</div>
        </div>
        <div
          role="button"
          tabIndex={0}
          onClick={() => onSelectStatusFilter('pending')}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') onSelectStatusFilter('pending');
          }}
          title="Nhấn để xem & duyệt các bài học đề xuất / quan sát đang chờ kiểm chứng"
          style={{ cursor: 'pointer' }}
        >
          <div style={{ fontSize: 11, color: '#b45309', fontWeight: 700 }}>CHỜ DUYỆT / QUAN SÁT</div>
          <div style={{ fontSize: 22, fontWeight: 800, color: '#d97706' }}>
            {stats?.total_pending ?? stats?.total_testing ?? 0}
          </div>
        </div>
        <div
          role="button"
          tabIndex={0}
          onClick={() => onSelectStatusFilter('validated')}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') onSelectStatusFilter('validated');
          }}
          title="Chỉ đếm bài học đã vượt qua thử nghiệm A/B hợp lệ (≥30 video/nhánh)"
          style={{ cursor: 'pointer' }}
        >
          <div style={{ fontSize: 11, color: '#166534', fontWeight: 700 }}>ĐÃ KIỂM CHỨNG A/B</div>
          <div style={{ fontSize: 22, fontWeight: 800, color: '#059669' }}>
            {stats?.total_verified ?? stats?.by_verification_stage?.verified ?? 0}
          </div>
        </div>
        {stats?.by_verification_stage && (
          <div style={{ display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 3 }}>
            <div style={{ fontSize: 10.5, color: '#64748b', fontWeight: 600 }}>PHÂN TẦNG KIỂM CHỨNG (5 TRẠNG THÁI)</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, fontSize: 11 }}>
              {(['observation', 'proposed', 'testing', 'verified', 'rejected'] as VerificationStage[]).map((stKey) => {
                const stStyle = VERIFICATION_STAGE_STYLES[stKey];
                return (
                  <span
                    key={stKey}
                    style={{
                      padding: '2px 7px',
                      borderRadius: 99,
                      background: stStyle.bg,
                      color: stStyle.fg,
                      border: `1px solid ${stStyle.border}`,
                      fontWeight: 700,
                    }}
                  >
                    {VERIFICATION_STAGE_LABELS[stKey]}: {stats.by_verification_stage?.[stKey] ?? 0}
                  </span>
                );
              })}
            </div>
          </div>
        )}
        <div>
          <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>EMBEDDING ACTIVE</div>
          <div
            style={{
              fontSize: 22,
              fontWeight: 800,
              color: (stats?.embedding_coverage?.active_embedding_pct ?? 0) >= 100 ? '#059669' : '#d97706',
            }}
            title={`${stats?.embedding_coverage?.active_with_embedding ?? 0}/${stats?.embedding_coverage?.active_total ?? 0} thẻ active có vector`}
          >
            {Math.round(stats?.embedding_coverage?.active_embedding_pct ?? 0)}%
          </div>
        </div>
        <div>
          <div style={{ fontSize: 11, color: '#64748b', fontWeight: 600 }}>GIẢ THUYẾT (CHẠY / ĐẠT / LOẠI)</div>
          <div style={{ fontSize: 18, fontWeight: 700, color: '#0f172a', marginTop: 2 }}>
            <span style={{ color: '#2563eb' }}>{stats?.hypotheses.active ?? 0}</span>
            {' / '}
            <span style={{ color: '#059669' }}>{stats?.hypotheses.validated ?? 0}</span>
            {' / '}
            <span style={{ color: '#dc2626' }}>{stats?.hypotheses.rejected ?? 0}</span>
          </div>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button
          type="button"
          disabled={!!busy}
          onClick={onBackfillPlaybooks}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            padding: '8px 13px',
            borderRadius: 8,
            border: '1px solid #c4b5fd',
            background: '#f5f3ff',
            color: '#5b21b6',
            fontWeight: 700,
            fontSize: 13,
            cursor: busy ? 'wait' : 'pointer',
          }}
        >
          <History size={15} />
          {busy === 'backfill' ? 'Đang khôi phục...' : 'Nạp tinh hoa từ lịch sử Playbook'}
        </button>

        <button
          type="button"
          disabled={!!busy}
          onClick={onBackfillEmbeddings}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            padding: '8px 13px',
            borderRadius: 8,
            border: '1px solid #93c5fd',
            background: '#eff6ff',
            color: '#1d4ed8',
            fontWeight: 700,
            fontSize: 13,
            cursor: busy ? 'wait' : 'pointer',
          }}
        >
          <Cpu size={15} />
          {busy === 'embeddings' ? 'Đang tạo embedding...' : 'Backfill / Retry Embedding'}
        </button>

        <button
          type="button"
          disabled={!!busy}
          onClick={onEvaluateHypotheses}
          title="Cập nhật báo cáo tạm thời từ video thực nghiệm. TUYỆT ĐỐI không xác nhận/bác bỏ nếu chưa đủ ≥30 video mỗi nhánh!"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 6,
            padding: '8px 13px',
            borderRadius: 8,
            border: '1px solid #86efac',
            background: '#f0fdf4',
            color: '#166534',
            fontWeight: 700,
            fontSize: 13,
            cursor: busy ? 'wait' : 'pointer',
          }}
        >
          <FlaskConical size={15} />
          {busy === 'evaluate' ? 'Đang cập nhật báo cáo...' : 'Cập nhật báo cáo tạm thời / Kiểm chứng'}
        </button>
      </div>
    </div>
  );
}
