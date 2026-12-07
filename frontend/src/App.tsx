import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './hooks/useAuth';
import { AppLayout } from './layouts/AppLayout';
import { LoginPage } from './pages/LoginPage';
import { DashboardPage } from './pages/DashboardPage';
import { NewRequestPage } from './pages/NewRequestPage';
import { AgentMonitorPage } from './pages/AgentMonitorPage';
import { VendorComparisonPage } from './pages/VendorComparisonPage';
import { ApprovalCenterPage } from './pages/ApprovalCenterPage';
import { ReportsPage } from './pages/ReportsPage';
import { VendorsPage } from './pages/VendorsPage';
import { HistoryPage } from './pages/HistoryPage';
import { DocumentsPage } from './pages/DocumentsPage';
import { SettingsPage } from './pages/SettingsPage';

const AppRoutes: React.FC = () => {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
        Loading ProcureAI...
      </div>
    );
  }

  if (!user) {
    return <LoginPage />;
  }

  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/requests/new" element={<NewRequestPage />} />
        <Route path="/monitor" element={<AgentMonitorPage />} />
        <Route path="/comparison" element={<VendorComparisonPage />} />
        <Route path="/approvals" element={<ApprovalCenterPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/vendors" element={<VendorsPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/documents" element={<DocumentsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
};

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
};

export default App;
