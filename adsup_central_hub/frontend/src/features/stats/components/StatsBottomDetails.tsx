import { Clock, ExternalLink, Users } from 'lucide-react';
import { fmtNum, fmtTimeShort, type ProductionStatsResponse } from '../types';

interface StatsBottomDetailsProps {
  data: ProductionStatsResponse;
  onNavigate: (path: string) => void;
}

export function StatsBottomDetails({ data, onNavigate }: StatsBottomDetailsProps) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '16px' }}>
      <div style={{ background: '#ffffff', borderRadius: '14px', border: '1px solid #e2e8f0', padding: '18px 20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
          <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: '8px' }}>
            <Users size={16} color="#2563eb" />
            Chi Tiết Nguồn Facebook Page
          </h3>
          <button
            type="button"
            onClick={() => onNavigate('/facebook?tab=sources')}
            style={{
              border: 'none',
              background: 'transparent',
              color: '#2563eb',
              fontSize: '12px',
              fontWeight: 600,
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '4px',
            }}
          >
            Quản lý Page <ExternalLink size={12} />
          </button>
        </div>
        {data.facebook_pages.length === 0 ? (
          <p style={{ margin: 0, fontSize: '13px', color: '#64748b' }}>Chưa có dữ liệu Facebook Page.</p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            {data.facebook_pages.map((p) => (
              <div
                key={p.source_name}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '10px 12px',
                  borderRadius: '10px',
                  background: '#f8fafc',
                  border: '1px solid #f1f5f9',
                }}
              >
                <span style={{ fontWeight: 700, fontSize: '13px', color: '#0f172a' }}>{p.source_name}</span>
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <span
                    style={{
                      fontSize: '12px',
                      fontWeight: 700,
                      padding: '2px 8px',
                      borderRadius: '999px',
                      background: p.today > 0 ? '#ecfdf5' : '#f1f5f9',
                      color: p.today > 0 ? '#059669' : '#64748b',
                    }}
                  >
                    +{fmtNum(p.today)} hôm nay
                  </span>
                  <span style={{ fontWeight: 800, fontSize: '14px', color: '#1e293b', minWidth: '48px', textAlign: 'right' }}>
                    {fmtNum(p.all_time)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div style={{ background: '#ffffff', borderRadius: '14px', border: '1px solid #e2e8f0', padding: '18px 20px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
        <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 800, color: '#0f172a', display: 'flex', alignItems: 'center', gap: '8px' }}>
          <Clock size={16} color="#0891b2" />
          Hoạt Động Gần Nhất & Hàng Chờ Duyệt
        </h3>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
          {[
            { label: 'Luồng TikTok Matrix', ts: data.last_activity.tiktok, color: '#059669', path: '/tiktok' },
            { label: 'Luồng Facebook Page & Group', ts: data.last_activity.facebook, color: '#2563eb', path: '/facebook' },
            { label: 'Luồng Bài Báo', ts: data.last_activity.article, color: '#4f46e5', path: '/article' },
          ].map((item) => (
            <div
              key={item.label}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '10px 12px',
                borderRadius: '10px',
                background: '#f8fafc',
                border: '1px solid #f1f5f9',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <span style={{ width: 8, height: 8, borderRadius: '50%', background: item.color }} />
                <span style={{ fontSize: '13px', fontWeight: 600, color: '#0f172a' }}>{item.label}</span>
              </div>
              <button
                type="button"
                onClick={() => onNavigate(item.path)}
                style={{
                  border: 'none',
                  background: 'transparent',
                  fontSize: '12px',
                  fontWeight: 600,
                  color: '#475569',
                  cursor: 'pointer',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '4px',
                }}
              >
                {fmtTimeShort(item.ts)} <ExternalLink size={11} />
              </button>
            </div>
          ))}
        </div>

        <div
          style={{
            padding: '12px 14px',
            borderRadius: '10px',
            background: '#eff6ff',
            border: '1px solid #bfdbfe',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '10px',
          }}
        >
          <div style={{ fontSize: '13px', color: '#1e3a8a' }}>
            <strong>Hàng chờ Facebook Group:</strong>{' '}
            <span>{data.facebook_group_queue.pending} chờ duyệt</span> •{' '}
            <span>{data.facebook_group_queue.approved} đã duyệt chờ render</span>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('/facebook?tab=group-review')}
            style={{
              padding: '6px 12px',
              borderRadius: '8px',
              border: 'none',
              background: '#2563eb',
              color: '#ffffff',
              fontSize: '12px',
              fontWeight: 700,
              cursor: 'pointer',
              whiteSpace: 'nowrap',
            }}
          >
            Mở duyệt Group
          </button>
        </div>
      </div>
    </div>
  );
}
