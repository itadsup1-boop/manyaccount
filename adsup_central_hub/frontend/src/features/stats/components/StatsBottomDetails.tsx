import { Clock, ExternalLink, Users } from 'lucide-react';
import { fmtNum, fmtTimeShort, type ProductionStatsResponse } from '../types';

interface StatsBottomDetailsProps {
  data: ProductionStatsResponse;
  onNavigate: (path: string) => void;
}

export function StatsBottomDetails({ data, onNavigate }: StatsBottomDetailsProps) {
  return (
    <div
      style={{
        background: '#ffffff',
        borderRadius: '11px',
        border: '1px solid #e2e8f0',
        padding: '10px 13px',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        gap: '10px',
      }}
    >
      {/* Compact Last Activity */}
      <div>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            marginBottom: '6px',
          }}
        >
          <span
            style={{
              fontSize: '12px',
              fontWeight: 800,
              color: '#0f172a',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '5px',
            }}
          >
            <Clock size={13} color="#0891b2" />
            Hoạt động gần nhất
          </span>
          <button
            type="button"
            onClick={() => onNavigate('/facebook?tab=sources')}
            style={{
              border: 'none',
              background: 'transparent',
              color: '#2563eb',
              fontSize: '11px',
              fontWeight: 700,
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '3px',
            }}
          >
            <Users size={11} />
            {data.facebook_pages.length} Page FB <ExternalLink size={10} />
          </button>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
          {[
            { label: 'TikTok', ts: data.last_activity.tiktok, color: '#059669', path: '/tiktok' },
            { label: 'Facebook', ts: data.last_activity.facebook, color: '#2563eb', path: '/facebook' },
            { label: 'Bài Báo', ts: data.last_activity.article, color: '#4f46e5', path: '/article' },
          ].map((item) => (
            <div
              key={item.label}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '5px 8px',
                borderRadius: '7px',
                background: '#f8fafc',
                fontSize: '11.5px',
              }}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontWeight: 700, color: '#334155' }}>
                <span style={{ width: 6, height: 6, borderRadius: '50%', background: item.color }} />
                {item.label}
              </span>
              <button
                type="button"
                onClick={() => onNavigate(item.path)}
                style={{
                  border: 'none',
                  background: 'transparent',
                  fontSize: '11px',
                  fontWeight: 600,
                  color: '#64748b',
                  cursor: 'pointer',
                }}
              >
                {fmtTimeShort(item.ts)}
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Compact FB Group Queue + Top FB Pages */}
      {data.facebook_pages.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '5px' }}>
          {data.facebook_pages.slice(0, 4).map((p) => (
            <span
              key={p.source_name}
              style={{
                fontSize: '11px',
                fontWeight: 600,
                padding: '2px 7px',
                borderRadius: '999px',
                background: '#f1f5f9',
                color: '#334155',
              }}
            >
              {p.source_name}: <strong>{fmtNum(p.all_time)}</strong>
            </span>
          ))}
        </div>
      )}

      <div
        style={{
          padding: '7px 10px',
          borderRadius: '8px',
          background: '#eff6ff',
          border: '1px solid #bfdbfe',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '8px',
          fontSize: '11.5px',
          color: '#1e3a8a',
        }}
      >
        <span>
          <strong>Group:</strong> {data.facebook_group_queue.pending} chờ duyệt ·{' '}
          {data.facebook_group_queue.approved} chờ render
        </span>
        <button
          type="button"
          onClick={() => onNavigate('/facebook?tab=group-review')}
          style={{
            padding: '4px 8px',
            borderRadius: '6px',
            border: 'none',
            background: '#2563eb',
            color: '#ffffff',
            fontSize: '11px',
            fontWeight: 700,
            cursor: 'pointer',
            whiteSpace: 'nowrap',
          }}
        >
          Duyệt
        </button>
      </div>
    </div>
  );
}
