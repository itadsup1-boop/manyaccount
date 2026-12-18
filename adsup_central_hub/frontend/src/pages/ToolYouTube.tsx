import { Link } from 'react-router-dom';
import {
  AlertCircle,
  CheckCircle2,
  History,
  KeyRound,
  PlaySquare,
  Sliders,
  Terminal,
} from 'lucide-react';
import ToolPageHeader from '../components/ui/ToolPageHeader';
import YouTubeCookiesPanel from '../features/youtube/components/YouTubeCookiesPanel';
import YouTubeHistoryTab from '../features/youtube/components/YouTubeHistoryTab';
import YouTubePipelineTab from '../features/youtube/components/YouTubePipelineTab';
import YouTubeSourcesTab from '../features/youtube/components/YouTubeSourcesTab';
import { useYouTubeController } from '../features/youtube/useYouTubeController';
import './ToolYouTube.css';

export default function ToolYouTube() {
  const ctrl = useYouTubeController();

  return (
    <div className="yt-page">
      <ToolPageHeader
        title="Tool YouTube Shorts (Đa Luồng Riêng Biệt)"
        description="Mỗi kênh YouTube bạn chọn sẽ chạy bằng 1 luồng xử lý riêng biệt song song, tự điều phối sang các kênh TikTok rảnh khác nhau (không đụng profile Chrome, không trùng bài cũ)"
        status={
          <span className={`status-pill ${ctrl.isRunning ? 'status-pill--success' : 'status-pill--info'}`}>
            <PlaySquare size={13} />{' '}
            {ctrl.runningCount > 1
              ? `Đang chạy ${ctrl.runningCount} luồng song song`
              : ctrl.isRunning
                ? 'Đang chạy 1 luồng...'
                : `${ctrl.sources.length} nguồn YouTube`}
          </span>
        }
      />

      {/* TOP TABS */}
      <div className="yt-tabs-bar" role="tablist" aria-label="Các mục Tool YouTube Shorts">
        <button
          type="button"
          role="tab"
          aria-selected={ctrl.activeTab === 'sources'}
          className={`yt-tab-btn ${ctrl.activeTab === 'sources' ? 'active' : ''}`}
          onClick={() => ctrl.switchTab('sources')}
        >
          <PlaySquare size={15} /> Nguồn Kênh &amp; Phân Kênh ({ctrl.sources.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={ctrl.activeTab === 'pipeline'}
          className={`yt-tab-btn ${ctrl.activeTab === 'pipeline' ? 'active' : ''}`}
          onClick={() => ctrl.switchTab('pipeline')}
        >
          <Terminal size={15} /> Chạy Pipeline &amp; Log{' '}
          {ctrl.runningCount > 0 ? `(${ctrl.runningCount} luồng ●)` : ctrl.isRunning ? '●' : ''}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={ctrl.activeTab === 'history'}
          className={`yt-tab-btn ${ctrl.activeTab === 'history' ? 'active' : ''}`}
          onClick={() => ctrl.switchTab('history')}
        >
          <History size={15} /> Lịch Sử Đã Dựng
        </button>

        <button
          type="button"
          className={`yt-tab-btn ${ctrl.showCookiePanel ? 'active' : ''}`}
          style={{
            marginLeft: 'auto',
            color: ctrl.cookieStatus?.has_cookies ? '#047857' : '#b45309',
            borderColor: ctrl.cookieStatus?.has_cookies ? '#a7f3d0' : '#fde68a',
            background: ctrl.cookieStatus?.has_cookies ? '#ecfdf5' : '#fffbeb',
          }}
          aria-expanded={ctrl.showCookiePanel}
          onClick={() => ctrl.setShowCookiePanel((prev) => !prev)}
          title="Dán Cookie YouTube (dự phòng cho video giới hạn đăng nhập/độ tuổi)"
        >
          <KeyRound size={14} />{' '}
          {ctrl.cookieStatus?.has_cookies
            ? `Cookie YT (${ctrl.cookieStatus.cookie_count})`
            : 'Chưa có Cookie YT'}
        </button>

        <Link
          to="/edit-studio"
          className="yt-tab-btn"
          style={{ textDecoration: 'none', color: '#4f46e5' }}
        >
          <Sliders size={14} /> Mở Studio Dạng Edit
        </Link>
      </div>

      {ctrl.showCookiePanel && (
        <YouTubeCookiesPanel
          cookieStatus={ctrl.cookieStatus}
          rawCookieText={ctrl.rawCookieText}
          savingCookies={ctrl.savingCookies}
          onChangeText={ctrl.setRawCookieText}
          onSave={() => void ctrl.handleSaveCookies()}
          onDelete={() => void ctrl.handleDeleteCookies()}
          onClose={() => ctrl.setShowCookiePanel(false)}
        />
      )}

      {ctrl.notice && (
        <div
          role={ctrl.notice.type === 'err' ? 'alert' : 'status'}
          className={`yt-notice ${ctrl.notice.type === 'ok' ? 'yt-notice--ok' : 'yt-notice--err'}`}
        >
          {ctrl.notice.type === 'ok' ? <CheckCircle2 size={16} /> : <AlertCircle size={16} />}
          <span>{ctrl.notice.text}</span>
        </div>
      )}

      {ctrl.activeTab === 'sources' && <YouTubeSourcesTab ctrl={ctrl} />}
      {ctrl.activeTab === 'pipeline' && <YouTubePipelineTab ctrl={ctrl} />}
      {ctrl.activeTab === 'history' && (
        <YouTubeHistoryTab
          history={ctrl.history}
          loadingHistory={ctrl.loadingHistory}
          onRefresh={() => void ctrl.fetchHistory()}
        />
      )}
    </div>
  );
}
