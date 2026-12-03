import type { RefObject } from 'react';
import { Play, Square } from 'lucide-react';
import {
  FACEBOOK_DEFAULT_CHANNEL_ID,
  getFacebookChannelId,
  type PipelineStatus,
} from '../types';

interface FacebookPipelineCardProps {
  scope: 'page' | 'group';
  title: string;
  subtitle: string;
  legendLabel: string;
  onlyActiveLabel: string;
  status: PipelineStatus;
  uniqueChannels: string[];
  selectedChannels: string[];
  sources: any[];
  logRef: RefObject<HTMLDivElement | null>;
  onToggleChannel: (channelId: string) => void;
  onSetChannels: (channels: string[]) => void;
  onStart: () => void;
  onStartOnce: () => void;
  onStop: () => void;
}

function FacebookPipelineCard({
  scope,
  title,
  subtitle,
  legendLabel,
  onlyActiveLabel,
  status,
  uniqueChannels,
  selectedChannels,
  sources,
  logRef,
  onToggleChannel,
  onSetChannels,
  onStart,
  onStartOnce,
  onStop,
}: FacebookPipelineCardProps) {
  const scopeLabel = scope === 'page' ? 'Page' : 'Group';
  return (
    <article className="tiktok-card">
      <div className="tiktok-card__header" style={{ justifyContent: 'space-between' }}>
        <div>
          <h3>{title}</h3>
          <p style={{ color: 'var(--tiktok-subtle)', fontSize: '0.82rem', margin: '0.2rem 0 0' }}>
            {subtitle}
          </p>
        </div>
        <span className={`article-status ${status.is_running ? 'is-running' : ''}`}>
          <span aria-hidden="true" />
          {status.is_running ? 'Đang chạy' : 'Đang dừng'}
        </span>
      </div>

      <fieldset
        style={{
          border: '1px solid var(--border)',
          borderRadius: '10px',
          padding: '0.75rem',
          marginTop: '0.85rem',
          background: 'rgba(255,255,255,0.02)',
        }}
      >
        <legend style={{ padding: '0 0.45rem', fontSize: '0.82rem', fontWeight: 600, color: '#93c5fd' }}>
          {legendLabel} ({selectedChannels.length}/{uniqueChannels.length} kênh)
        </legend>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem', marginBottom: '0.55rem' }}>
          {uniqueChannels.map((ch) => {
            const checked = selectedChannels.includes(ch);
            const count = sources.filter((s) => getFacebookChannelId(s) === ch).length;
            return (
              <label
                key={ch}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '0.35rem',
                  padding: '0.3rem 0.6rem',
                  borderRadius: '7px',
                  cursor: 'pointer',
                  fontSize: '0.8rem',
                  fontWeight: checked ? 600 : 400,
                  background: checked ? 'rgba(99, 102, 241, 0.22)' : 'rgba(255,255,255,0.05)',
                  border: checked ? '1px solid #6366f1' : '1px solid rgba(255,255,255,0.1)',
                }}
              >
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => onToggleChannel(ch)}
                />
                <span>{ch}</span>
                <span style={{ fontSize: '0.72rem', opacity: 0.7 }}>({count})</span>
              </label>
            );
          })}
        </div>
        <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="tiktok-btn tiktok-btn--outline"
            style={{ padding: '2px 8px', fontSize: '0.75rem' }}
            onClick={() => onSetChannels(uniqueChannels)}
          >
            Chọn tất cả
          </button>
          <button
            type="button"
            className="tiktok-btn tiktok-btn--outline"
            style={{ padding: '2px 8px', fontSize: '0.75rem' }}
            onClick={() => {
              const activeChs = uniqueChannels.filter(
                (ch) => sources.filter((s) => getFacebookChannelId(s) === ch).length > 0,
              );
              onSetChannels(activeChs.length > 0 ? activeChs : [FACEBOOK_DEFAULT_CHANNEL_ID]);
            }}
          >
            {onlyActiveLabel}
          </button>
          <button
            type="button"
            className="tiktok-btn tiktok-btn--outline"
            style={{ padding: '2px 8px', fontSize: '0.75rem' }}
            onClick={() => onSetChannels([])}
          >
            Bỏ chọn hết
          </button>
        </div>
      </fieldset>

      <div style={{ display: 'flex', gap: '0.5rem', margin: '1rem 0' }}>
        {status.is_running ? (
          <button type="button" className="tiktok-btn tiktok-btn--danger" onClick={onStop}>
            <Square size={16} /> Dừng Pipeline {scopeLabel}
          </button>
        ) : (
          <>
            <button type="button" className="tiktok-btn tiktok-btn--primary" onClick={onStart}>
              <Play size={16} /> Chạy liên tục {scopeLabel} ({selectedChannels.length} kênh)
            </button>
            <button type="button" className="tiktok-btn tiktok-btn--outline" onClick={onStartOnce}>
              <Play size={16} /> {scopeLabel} 1 lần ({selectedChannels.length} kênh)
            </button>
          </>
        )}
      </div>

      <div ref={logRef} className="tiktok-log" style={{ height: '320px', overflowY: 'auto' }}>
        {status.logs.map((log, idx) => (
          <p key={idx}>{log}</p>
        ))}
        {status.is_running && <p className="animate-pulse">_</p>}
      </div>
    </article>
  );
}

interface FacebookPipelineTabProps {
  uniqueChannels: string[];
  sources: any[];
  groupSources: any[];
  pageStatus: PipelineStatus;
  groupStatus: PipelineStatus;
  runPageChannels: string[];
  runGroupChannels: string[];
  pageLogRef: RefObject<HTMLDivElement | null>;
  groupLogRef: RefObject<HTMLDivElement | null>;
  onToggleRunChannel: (scope: 'page' | 'group', channelId: string) => void;
  onSetRunPageChannels: (channels: string[]) => void;
  onSetRunGroupChannels: (channels: string[]) => void;
  onStart: (scope: 'page' | 'group') => void;
  onStartOnce: (scope: 'page' | 'group') => void;
  onStop: (scope: 'page' | 'group') => void;
}

export function FacebookPipelineTab({
  uniqueChannels,
  sources,
  groupSources,
  pageStatus,
  groupStatus,
  runPageChannels,
  runGroupChannels,
  pageLogRef,
  groupLogRef,
  onToggleRunChannel,
  onSetRunPageChannels,
  onSetRunGroupChannels,
  onStart,
  onStartOnce,
  onStop,
}: FacebookPipelineTabProps) {
  return (
    <div className="tiktok-grid" style={{ gridTemplateColumns: '1fr 1fr', gap: '1.25rem' }}>
      <FacebookPipelineCard
        scope="page"
        title="📄 Pipeline Facebook Page"
        subtitle="Cào và xử lý các trang Facebook Fanpage"
        legendLabel="🎯 Chọn kênh cào Page"
        onlyActiveLabel="Chỉ kênh có nguồn Page"
        status={pageStatus}
        uniqueChannels={uniqueChannels}
        selectedChannels={runPageChannels}
        sources={sources}
        logRef={pageLogRef}
        onToggleChannel={(ch) => onToggleRunChannel('page', ch)}
        onSetChannels={onSetRunPageChannels}
        onStart={() => onStart('page')}
        onStartOnce={() => onStartOnce('page')}
        onStop={() => onStop('page')}
      />
      <FacebookPipelineCard
        scope="group"
        title="👥 Pipeline Facebook Group"
        subtitle="Cào và xử lý bài viết trong Facebook Group"
        legendLabel="🎯 Chọn kênh cào Group"
        onlyActiveLabel="Chỉ kênh có nguồn Group"
        status={groupStatus}
        uniqueChannels={uniqueChannels}
        selectedChannels={runGroupChannels}
        sources={groupSources}
        logRef={groupLogRef}
        onToggleChannel={(ch) => onToggleRunChannel('group', ch)}
        onSetChannels={onSetRunGroupChannels}
        onStart={() => onStart('group')}
        onStartOnce={() => onStartOnce('group')}
        onStop={() => onStop('group')}
      />
    </div>
  );
}
