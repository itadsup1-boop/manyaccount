import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import Header from './components/layout/Header';
import Sidebar from './components/layout/Sidebar';
import ToolArticle from './pages/ToolArticle';
import ToolAffiliate from './pages/ToolAffiliate';
import ToolFacebook from './pages/ToolFacebook';
import ToolVneGo from './pages/ToolVneGo';
import ToolTikTok from './pages/ToolTikTok';
import ToolYouTube from './pages/ToolYouTube';
import ToolAILearning from './pages/ToolAILearning';
import ToolWorkflowMap from './pages/ToolWorkflowMap';
import ToolStats from './pages/ToolStats';
import ToolChannelRegister from './pages/ToolChannelRegister';
import LoginPage from './pages/LoginPage';
import UserRolesPage from './pages/UserRolesPage';
import AccountSettingsPage from './pages/AccountSettingsPage';
import ToolEditStudio from './pages/ToolEditStudio';
import ChromeProfilesPage from './pages/ChromeProfilesPage';

function AdminOnlyRoute({ children }: { children: React.ReactElement }) {
  const { isAdmin } = useAuth();
  if (!isAdmin) {
    return <Navigate to="/article" replace />;
  }
  return children;
}

function AppContent() {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div
        style={{
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: '#f8fafc',
          color: '#475569',
          fontFamily: 'Inter, system-ui, sans-serif',
          fontSize: '0.95rem',
          fontWeight: 600,
        }}
      >
        Đang kiểm tra phiên đăng nhập...
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage initialMode="login" />} />
        <Route path="/register" element={<LoginPage initialMode="register" />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Bỏ qua điều hướng</a>

      {/* News Portal Header */}
      <Header />

      <div className="app-container">
        {/* Editorial Dropdown Sidebar */}
        <Sidebar />

        {/* Main Content Area */}
        <main className="main-content" id="main-content" tabIndex={-1}>
          <Routes>
            <Route path="/" element={<Navigate to="/article" replace />} />
            <Route path="/channels" element={<ToolChannelRegister />} />
            <Route path="/edit-studio" element={<ToolEditStudio />} />
            <Route path="/article" element={<ToolArticle />} />
            <Route path="/facebook" element={<ToolFacebook />} />
            <Route path="/tiktok" element={<ToolTikTok />} />
            <Route path="/youtube" element={<ToolYouTube />} />
            <Route path="/learning" element={<ToolAILearning />} />
            <Route path="/stats" element={<ToolStats />} />
            <Route path="/account" element={<AccountSettingsPage />} />

            {/* Admin-only global tools & user management */}
            <Route
              path="/affiliate"
              element={
                <AdminOnlyRoute>
                  <ToolAffiliate />
                </AdminOnlyRoute>
              }
            />
            <Route
              path="/news-videos"
              element={
                <AdminOnlyRoute>
                  <ToolVneGo />
                </AdminOnlyRoute>
              }
            />
            <Route path="/vnego" element={<Navigate to="/news-videos" replace />} />
            <Route
              path="/flow"
              element={
                <AdminOnlyRoute>
                  <ToolWorkflowMap />
                </AdminOnlyRoute>
              }
            />
            <Route
              path="/admin/users"
              element={
                <AdminOnlyRoute>
                  <UserRolesPage />
                </AdminOnlyRoute>
              }
            />
            <Route
              path="/admin/chrome-profiles"
              element={
                <AdminOnlyRoute>
                  <ChromeProfilesPage />
                </AdminOnlyRoute>
              }
            />

            <Route path="/login" element={<Navigate to="/article" replace />} />
            <Route path="/register" element={<Navigate to="/article" replace />} />
            <Route path="*" element={<Navigate to="/article" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Router>
        <AppContent />
      </Router>
    </AuthProvider>
  );
}
