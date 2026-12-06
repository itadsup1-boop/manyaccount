import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import Header from './components/layout/Header';
import Sidebar from './components/layout/Sidebar';
import ToolArticle from './pages/ToolArticle';
import ToolAffiliate from './pages/ToolAffiliate';
import ToolFacebook from './pages/ToolFacebook';
import ToolVneGo from './pages/ToolVneGo';
import ToolTikTok from './pages/ToolTikTok';
import ToolAILearning from './pages/ToolAILearning';
import ToolWorkflowMap from './pages/ToolWorkflowMap';
import ToolStats from './pages/ToolStats';
import ToolChannelRegister from './pages/ToolChannelRegister';
import LoginPage from './pages/LoginPage';
import UserRolesPage from './pages/UserRolesPage';

function AppContent() {
  const { isAuthenticated } = useAuth();

  if (!isAuthenticated) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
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
            <Route path="/article" element={<ToolArticle />} />
            <Route path="/affiliate" element={<ToolAffiliate />} />
            <Route path="/facebook" element={<ToolFacebook />} />
            <Route path="/news-videos" element={<ToolVneGo />} />
            <Route path="/vnego" element={<Navigate to="/news-videos" replace />} />
            <Route path="/tiktok" element={<ToolTikTok />} />
            <Route path="/learning" element={<ToolAILearning />} />
            <Route path="/flow" element={<ToolWorkflowMap />} />
            <Route path="/stats" element={<ToolStats />} />
            <Route path="/admin/users" element={<UserRolesPage />} />
            <Route path="/login" element={<Navigate to="/article" replace />} />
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
