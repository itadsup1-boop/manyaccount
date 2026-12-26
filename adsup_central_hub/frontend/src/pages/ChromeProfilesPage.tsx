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
        description="Xem rõ từng Profile Chrome đang phục vụ Tool/Nguồn nào và tích chọn nhân bản phiên đăng nhập sang bất kỳ Profile khác chỉ bằng 1 cú nhấp."
        status={
          <span className="cpm-admin-pill">
            <ShieldCheck size={15} />
            Admin only
          </span>
        }
      />
      <div className="cpm-toolbar">
        <ChromeProfileFilters
          query={controller.query}
          onQuery={controller.setQuery}
          source={controller.sourceFilter}
          onSource={controller.setSourceFilter}
          status={controller.statusFilter}
          onStatus={controller.setStatusFilter}
          sources={controller.data.sources}
        />
        <button
          type="button"
          className="cpm-btn"
          onClick={() => void controller.load()}
          disabled={controller.loading}
        >
          <RefreshCw size={16} className={controller.loading ? 'is-spinning' : ''} />
          Quét lại
        </button>
      </div>

      {controller.error && <div className="cpm-alert cpm-alert--error">{controller.error}</div>}
      {controller.notice && <div className="cpm-alert cpm-alert--success">{controller.notice}</div>}

      <div className="cpm-summary">
        <span>
          <strong>{controller.data.profiles.length}</strong> profile
        </span>
        <span>
          <strong>{controller.data.sources.filter((source) => source.count > 0).length}</strong>{' '}
          nhóm nguồn đang có dữ liệu
        </span>
        <span>
          <strong>{controller.data.profiles.filter((profile) => profile.is_running).length}</strong>{' '}
          đang mở trình duyệt
        </span>
      </div>

      <div className="cpm-workspace">
        <aside className="cpm-panel cpm-panel--list">
          <div className="cpm-panel__title">
            <h3>Danh sách profile</h3>
            <span>{controller.filteredProfiles.length} kết quả</span>
          </div>
          <ChromeProfileList
            profiles={controller.filteredProfiles}
            selectedKey={controller.selectedKey}
            onSelect={controller.setSelectedKey}
            loading={controller.loading}
          />
        </aside>

        <ChromeProfileDetails
          profile={selected}
          busy={Boolean(controller.busyAction)}
          onOpen={() => selected && void controller.openProfile(selected)}
          onClone={() => setDialog('clone')}
          onQuickCloneNonArticle={() => {
            if (!selected) return;
            const nonArticleTargets = controller.data.profiles
              .filter(
                (p) =>
                  p.source_id === 'chatgpt_general' &&
                  p.key !== selected.key &&
                  !p.is_running,
              )
              .map((p) => p.key);
            if (nonArticleTargets.length > 0) {
              void controller.syncProfileToTargets(selected, nonArticleTargets);
            }
          }}
          onImportCookies={(rawCookies, syncNonArticle) => {
            if (!selected) return Promise.resolve(false);
            const nonArticleTargets = syncNonArticle
              ? controller.data.profiles
                  .filter(
                    (p) =>
                      p.source_id === 'chatgpt_general' &&
                      p.key !== selected.key &&
                      !p.is_running,
                  )
                  .map((p) => p.key)
              : [];
            return controller.importCookiesToProfile(selected, rawCookies, nonArticleTargets);
          }}
          onDelete={() => setDialog('delete')}
        />
      </div>

      <ProfileActionDialog
        mode={dialog}
        profile={selected}
        allProfiles={controller.data.profiles}
        knownChannels={controller.data.known_channels || []}
        busy={Boolean(controller.busyAction)}
        onClose={() => setDialog(null)}
        onConfirmClone={(targetKeys, newChannels) =>
          selected
            ? controller.syncProfileToTargets(selected, targetKeys, newChannels)
            : Promise.resolve(false)
        }
        onConfirmDelete={(confirmation) =>
          selected ? controller.deleteProfile(selected, confirmation) : Promise.resolve(false)
        }
      />
    </div>
  );
}
