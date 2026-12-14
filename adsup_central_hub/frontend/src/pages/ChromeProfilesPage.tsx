import { useState } from 'react';
import { RefreshCw, ShieldCheck } from 'lucide-react';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import ChromeProfileDetails from '../features/chrome_profiles/components/ChromeProfileDetails';
import ChromeProfileFilters from '../features/chrome_profiles/components/ChromeProfileFilters';
import ChromeProfileList from '../features/chrome_profiles/components/ChromeProfileList';
import ProfileActionDialog from '../features/chrome_profiles/components/ProfileActionDialog';
import { useChromeProfilesController } from '../features/chrome_profiles/useChromeProfilesController';
import '../features/chrome_profiles/chrome-profiles.css';

export default function ChromeProfilesPage() {
  const controller = useChromeProfilesController();
  const [dialog, setDialog] = useState<'clone' | 'delete' | null>(null);
  const selected = controller.selectedProfile;
  return (
    <div className="cpm-page">
      <ToolPageHeader
        title="Quản lý Profile Chrome"
        description="Quản lý tập trung phiên trình duyệt của từng nguồn và từng kênh. Chỉ tài khoản Admin có quyền truy cập."
        status={<span className="cpm-admin-pill"><ShieldCheck size={15} />Admin only</span>}
      />
      <div className="cpm-toolbar">
        <ChromeProfileFilters
          query={controller.query} onQuery={controller.setQuery}
          source={controller.sourceFilter} onSource={controller.setSourceFilter}
          status={controller.statusFilter} onStatus={controller.setStatusFilter}
          sources={controller.data.sources}
        />
        <button type="button" className="cpm-btn" onClick={() => void controller.load()} disabled={controller.loading}><RefreshCw size={16} className={controller.loading ? 'is-spinning' : ''} />Quét lại</button>
      </div>
      {controller.error && <div className="cpm-alert cpm-alert--error">{controller.error}</div>}
      {controller.notice && <div className="cpm-alert cpm-alert--success">{controller.notice}</div>}
      <div className="cpm-summary">
        <span><strong>{controller.data.profiles.length}</strong> profile</span>
        <span><strong>{controller.data.sources.filter((source) => source.count > 0).length}</strong> nguồn đang có dữ liệu</span>
        <span><strong>{controller.data.profiles.filter((profile) => profile.is_running).length}</strong> đang sử dụng</span>
      </div>
      <div className="cpm-workspace">
        <aside className="cpm-panel cpm-panel--list">
          <div className="cpm-panel__title"><h3>Danh sách profile</h3><span>{controller.filteredProfiles.length} kết quả</span></div>
          <ChromeProfileList profiles={controller.filteredProfiles} selectedKey={controller.selectedKey} onSelect={controller.setSelectedKey} loading={controller.loading} />
        </aside>
        <ChromeProfileDetails
          profile={selected}
          busy={Boolean(controller.busyAction)}
          onOpen={() => selected && void controller.openProfile(selected)}
          onClone={() => setDialog('clone')}
          onDelete={() => setDialog('delete')}
        />
      </div>
      <ProfileActionDialog
        mode={dialog} profile={selected} busy={Boolean(controller.busyAction)}
        onClose={() => setDialog(null)}
        onSubmit={(value) => !selected ? Promise.resolve(false) : dialog === 'clone' ? controller.cloneProfile(selected, value) : controller.deleteProfile(selected, value)}
      />
    </div>
  );
}

