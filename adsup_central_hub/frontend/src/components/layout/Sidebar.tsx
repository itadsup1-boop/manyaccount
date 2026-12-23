import { useState } from 'react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import {
  Newspaper,
  Users,
  Video,
  ShoppingBag,
  ChevronDown,
  ChevronRight,
  Workflow,
  FileText,
  Target,
  Type,
  BrainCircuit,
  Mic,
  UsersRound,
  ClipboardCheck,
  LayoutDashboard,
  Rss,
  Settings,
  FolderOpen,
  Shirt,
  PlayCircle,
  PlaySquare,
  Zap,
  BarChart3,
  UserPlus,
  ListChecks,
  UserCog,
  ShieldCheck,
  Sliders,
  Monitor,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

interface MenuSubItem {
  tabId: string;
  label: string;
  icon: React.ElementType;
  adminOnly?: boolean;
}

interface ToolGroup {
  id: string;
  basePath: string;
  title: string;
  icon: React.ElementType;
  color: string;
  adminOnly?: boolean;
  subItems: MenuSubItem[];
}

const TOOL_GROUPS: ToolGroup[] = [
  {
    id: 'stats',
    basePath: '/stats',
    title: 'Thống Kê Sản Lượng',
    icon: BarChart3,
    color: '#0f766e',
    subItems: [
      { tabId: 'live', label: 'Realtime Hôm Nay & Tổng', icon: BarChart3 },
    ],
  },
  {
    id: 'channels',
    basePath: '/channels',
    title: 'Đăng Ký Kênh Mới',
    icon: UserPlus,
    color: '#0284c7',
    subItems: [
      { tabId: 'register', label: 'Khởi Tạo Đa Nguồn', icon: UserPlus },
      { tabId: 'list', label: 'Danh Sách Kênh', icon: ListChecks },
    ],
  },
  {
    id: 'edit-studio',
    basePath: '/edit-studio',
    title: 'Studio Dạng Edit',
    icon: Sliders,
    color: '#6366f1',
    subItems: [
      { tabId: 'studio', label: 'Xem & Căn Từng Dạng Edit', icon: Sliders },
    ],
  },
  {
    id: 'article',
    basePath: '/article',
    title: 'Tool Bài Báo',
    icon: Newspaper,
    color: '#4f46e5',
    subItems: [
      { tabId: 'pipeline', label: 'Pipeline & Dựng Video', icon: Workflow },
      { tabId: 'sources', label: 'Nguồn Bài Báo', icon: FileText },
      { tabId: 'content', label: 'Chỉ Đạo Nội Dung', icon: Target },
      { tabId: 'display', label: 'Chữ Trên Video', icon: Type },
      { tabId: 'prompt', label: 'Cấu Hình Prompt', icon: BrainCircuit, adminOnly: true },
      { tabId: 'voice', label: 'Cấu Hình Voice', icon: Mic },
    ],
  },
  {
    id: 'facebook',
    basePath: '/facebook',
    title: 'Tool Facebook',
    icon: Users,
    color: '#2563eb',
    subItems: [
      { tabId: 'pipeline', label: 'Pipeline Remix', icon: Workflow },
      { tabId: 'sources', label: 'Nguồn Page', icon: FileText },
      { tabId: 'groups', label: 'Nguồn Group', icon: UsersRound },
      { tabId: 'group-review', label: 'Chờ Duyệt Group', icon: ClipboardCheck },
      { tabId: 'content', label: 'Chỉ Đạo Nội Dung', icon: Target },
      { tabId: 'display', label: 'Chữ Trên Video', icon: Type },
      { tabId: 'voice', label: 'Cấu Hình Voice', icon: Mic, adminOnly: true },
    ],
  },
  {
    id: 'news-videos',
    basePath: '/news-videos',
    title: 'Video Của Nhà Báo',
    icon: PlayCircle,
    color: '#dc2626',
    adminOnly: true,
    subItems: [
      { tabId: 'pipeline', label: 'Pipeline & Quét Thử', icon: Workflow },
      { tabId: 'config', label: 'Nguồn Báo & Phân Kênh', icon: Settings },
      { tabId: 'history', label: 'Lịch Sử Đã Làm', icon: ClipboardCheck },
    ],
  },
  {
    id: 'tiktok',
    basePath: '/tiktok',
    title: 'Tool TikTok',
    icon: Video,
    color: '#059669',
    subItems: [
      { tabId: 'dashboard', label: 'Dashboard Analytics', icon: LayoutDashboard },
      { tabId: 'accounts', label: 'Quản Lý Tài Khoản', icon: UsersRound },
      { tabId: 'channels', label: 'Danh Sách Kênh', icon: Rss },
      { tabId: 'content', label: 'Chỉ Đạo Nội Dung', icon: Target },
      { tabId: 'api', label: 'Cấu Hình API & Bot', icon: Settings, adminOnly: true },
    ],
  },
  {
    id: 'youtube',
    basePath: '/youtube',
    title: 'Tool YouTube Shorts',
    icon: PlaySquare,
    color: '#dc2626',
    subItems: [
      { tabId: 'sources', label: 'Nguồn Kênh & Phân Kênh', icon: Rss },
      { tabId: 'pipeline', label: 'Chạy Pipeline & Log', icon: Workflow },
      { tabId: 'history', label: 'Lịch Sử Đã Dựng', icon: ClipboardCheck },
    ],
  },
  {
    id: 'affiliate',
    basePath: '/affiliate',
    title: 'Tool Video Affiliate',
    icon: ShoppingBag,
    color: '#d97706',
    adminOnly: true,
    subItems: [
      { tabId: 'create', label: 'Cấu Hình & Tạo Video', icon: Shirt },
      { tabId: 'batch', label: 'Tạo Hàng Loạt (Sheet)', icon: ListChecks },
      { tabId: 'queue', label: 'Hàng Chờ & Log Realtime', icon: PlayCircle },
      { tabId: 'outputs', label: 'Thành Phẩm Ảnh & Video', icon: FolderOpen },
      { tabId: 'chrome', label: 'Quản Lý Trình Duyệt', icon: Monitor },
    ],
  },
  {
    id: 'learning',
    basePath: '/learning',
    title: 'AI Tự Học',
    icon: BrainCircuit,
    color: '#7c3aed',
    subItems: [
      { tabId: 'overview', label: 'Playbook & Hiệu Suất', icon: BrainCircuit },
    ],
  },
  {
    id: 'flow',
    basePath: '/flow',
    title: 'Sơ Đồ Luồng (n8n)',
    icon: Workflow,
    color: '#0891b2',
    adminOnly: true,
    subItems: [
      { tabId: 'map', label: 'Toàn Cảnh Quy Trình', icon: Workflow },
    ],
  },
  {
    id: 'account',
    basePath: '/account',
    title: 'Tài Khoản & Cấu Hình',
    icon: UserCog,
    color: '#475569',
    subItems: [
      { tabId: 'profile', label: 'Hồ Sơ, Drive & Mật Khẩu', icon: UserCog },
    ],
  },
  {
    id: 'admin-profiles',
    basePath: '/admin/chrome-profiles',
    title: 'Quản Trị Hệ Thống',
    icon: ShieldCheck,
    color: '#6d28d9',
    adminOnly: true,
    subItems: [
      { tabId: 'profiles', label: 'Profile Chrome', icon: Monitor },
    ],
  },
  {
    id: 'admin-users',
    basePath: '/admin/users',
    title: 'Quản Lý Tài Khoản',
    icon: ShieldCheck,
    color: '#1d4ed8',
    adminOnly: true,
    subItems: [
      { tabId: 'users', label: 'User & Phân Quyền Kênh', icon: ShieldCheck },
    ],
  },
];

export default function Sidebar() {
  const { isAdmin } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const currentPath = location.pathname;
  const searchParams = new URLSearchParams(location.search);
  const currentTab = searchParams.get('tab');

  const visibleGroups = TOOL_GROUPS.filter((g) => !g.adminOnly || isAdmin).map((g) => ({
    ...g,
    subItems: g.subItems.filter((sub) => !sub.adminOnly || isAdmin),
  }));

  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({
    stats: currentPath.includes('/stats'),
    channels: currentPath.includes('/channels'),
    'edit-studio': currentPath.includes('/edit-studio'),
    article: currentPath.includes('/article') || currentPath === '/',
    facebook: currentPath.includes('/facebook'),
    'news-videos': currentPath.includes('/news-videos') || currentPath.includes('/vnego'),
    tiktok: currentPath.includes('/tiktok'),
    youtube: currentPath.includes('/youtube'),
    affiliate: currentPath.includes('/affiliate'),
    learning: currentPath.includes('/learning'),
    flow: currentPath.includes('/flow'),
    account: currentPath.includes('/account'),
    'admin-users': currentPath.includes('/admin/users'),
    'admin-profiles': currentPath.includes('/admin/chrome-profiles'),
  });

  const toggleGroup = (groupId: string, basePath: string) => {
    setOpenGroups((prev) => ({
      ...prev,
      [groupId]: !prev[groupId],
    }));
    if (!currentPath.includes(basePath)) {
      navigate(basePath);
    }
  };

  return (
    <aside className="sidebar-white">
      <div className="sidebar-white__brand">
        <Zap size={22} className="brand-icon" />
        <span className="brand-title">Adsup Central Hub</span>
      </div>

      <nav className="sidebar-white__nav">
        {visibleGroups.map((group) => {
          const GroupIcon = group.icon;
          const isGroupActive = currentPath.includes(group.basePath);
          const isOpen = !!openGroups[group.id];

          return (
            <div
              key={group.id}
              className={`tool-dropdown-group ${isOpen ? 'is-open' : ''} ${isGroupActive ? 'is-active' : ''}`}
            >
              <div
                className={`tool-dropdown-header ${isGroupActive ? 'active-header' : ''}`}
                onClick={() => toggleGroup(group.id, group.basePath)}
              >
                <div className="tool-dropdown-title">
                  <div
                    className="tool-icon-badge"
                    style={{
                      backgroundColor: isGroupActive ? group.color : `${group.color}15`,
                      color: isGroupActive ? '#ffffff' : group.color,
                    }}
                  >
                    <GroupIcon size={18} />
                  </div>
                  <span className="tool-title-text">{group.title}</span>
                </div>
                <button
                  type="button"
                  className="arrow-btn"
                  onClick={(e) => {
                    e.stopPropagation();
                    setOpenGroups((prev) => ({ ...prev, [group.id]: !prev[group.id] }));
                  }}
                >
                  {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                </button>
              </div>

              {isOpen && (
                <div className="tool-dropdown-subitems">
                  {group.subItems.map((sub) => {
                    const SubIcon = sub.icon;
                    const subUrl =
                      group.id === 'account' || group.id === 'admin-users' || group.id === 'admin-profiles' || group.id === 'edit-studio'
                        ? group.basePath
                        : `${group.basePath}?tab=${sub.tabId}`;
                    const isSubActive =
                      isGroupActive &&
                      (currentTab === sub.tabId || (!currentTab && sub.tabId === group.subItems[0].tabId));

                    return (
                      <NavLink
                        key={sub.tabId}
                        to={subUrl}
                        className={`subitem-link ${isSubActive ? 'subitem-active' : ''}`}
                      >
                        <SubIcon size={14} />
                        <span>{sub.label}</span>
                      </NavLink>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </nav>

      <div className="sidebar-white__footer">
        <p>Adsup Hub v3.5 • {isAdmin ? 'Admin Mode' : 'Customer Workspace'}</p>
      </div>
    </aside>
  );
}
