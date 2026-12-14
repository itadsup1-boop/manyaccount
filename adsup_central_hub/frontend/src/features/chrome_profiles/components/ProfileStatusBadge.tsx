import { CheckCircle2, Clock3, LogIn } from 'lucide-react';
import type { ProfileStatus } from '../types';

const STATUS = {
  ready: { label: 'Sẵn sàng', Icon: CheckCircle2 },
  needs_login: { label: 'Cần đăng nhập', Icon: LogIn },
  in_use: { label: 'Đang sử dụng', Icon: Clock3 },
} satisfies Record<ProfileStatus, { label: string; Icon: typeof CheckCircle2 }>;

export default function ProfileStatusBadge({ status }: { status: ProfileStatus }) {
  const { label, Icon } = STATUS[status];
  return <span className={`cpm-status cpm-status--${status}`}><Icon size={13} />{label}</span>;
}

