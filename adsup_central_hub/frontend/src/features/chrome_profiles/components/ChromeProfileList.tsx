import { Monitor, Database } from 'lucide-react';
import type { ChromeProfile } from '../types';
import ProfileStatusBadge from './ProfileStatusBadge';

const size = (bytes: number) =>
  bytes < 1024 ** 2
    ? `${Math.round(bytes / 1024)} KB`
    : `${(bytes / 1024 ** 2).toFixed(1)} MB`;

interface Props {
  profiles: ChromeProfile[];
  selectedKey: string;
  onSelect: (key: string) => void;
  loading: boolean;
}

export default function ChromeProfileList({
  profiles,
  selectedKey,
  onSelect,
  loading,
}: Props) {
  if (loading) return <div className="cpm-empty">Đang quét các profile Chrome...</div>;
  if (!profiles.length) return <div className="cpm-empty">Không có profile phù hợp bộ lọc.</div>;
  return (
    <div className="cpm-list" role="listbox" aria-label="Danh sách profile Chrome">
      {profiles.map((profile) => {
        const title = profile.is_shared
          ? `${profile.name} (Gốc dùng chung)`
          : `@${profile.channel || profile.name}`;
        return (
          <button
            type="button"
            key={profile.key}
            className={`cpm-list-item ${profile.key === selectedKey ? 'is-selected' : ''}`}
            onClick={() => onSelect(profile.key)}
            role="option"
            aria-selected={profile.key === selectedKey}
          >
            <span className="cpm-list-item__icon">
              <Monitor size={20} />
            </span>
            <span className="cpm-list-item__body">
              <strong>{title}</strong>
              <span className="cpm-list-item__source">{profile.source_label}</span>
              {profile.used_by_tools && profile.used_by_tools.length > 0 && (
                <span className="cpm-tool-tags">
                  {profile.used_by_tools.slice(0, 3).map((tool) => (
                    <span key={tool} className="cpm-tool-tag">
                      {tool}
                    </span>
                  ))}
                  {profile.used_by_tools.length > 3 && (
                    <span className="cpm-tool-tag">+{profile.used_by_tools.length - 3}</span>
                  )}
                </span>
              )}
              <span className="cpm-list-item__meta">
                <ProfileStatusBadge status={profile.status} />
                <span>
                  <Database size={12} />
                  {size(profile.size_bytes)}
                </span>
              </span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
