export type ProfileStatus = 'ready' | 'needs_login' | 'in_use';

export interface ChromeProfile {
  key: string;
  source_id: string;
  source_label: string;
  auth_family?: string;
  used_by_tools?: string[];
  role_description?: string;
  name: string;
  channel: string;
  path: string;
  size_bytes: number;
  last_used_at: string | null;
  has_session: boolean;
  is_running: boolean;
  is_shared: boolean;
  can_clone: boolean;
  status: ProfileStatus;
}

export interface ChromeProfileSource {
  id: string;
  label: string;
  auth_family?: string;
  tools?: string[];
  description?: string;
  count: number;
}

export interface ChromeProfilesResponse {
  profiles: ChromeProfile[];
  sources: ChromeProfileSource[];
  known_channels?: string[];
}
