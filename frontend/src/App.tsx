import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AppLayout } from './components/Layout';
import { ProtectedRoute } from './components/ProtectedRoute';
import { AlertProvider } from './contexts/AlertContext';
import { AuthProvider } from './contexts/AuthContext';
import { AdminAllocationsPage, AdminAuditLogsPage, AdminModelSettingsPage, AdminSystemHealthPage } from './pages/admin/AdminOpsPages';
import { AdminOverviewPage, AdminUserDetailPage, AdminUsersPage } from './pages/admin/AdminOverviewAndUsers';
import { ForgotPasswordPage, LoginPage, RegisterPage, ResetPasswordPage, SetupAdminPage } from './pages/public/AuthPages';
import { FeaturesPage, LandingPage, PricingPage } from './pages/public/PublicPages';
import { SettingsPage, SubscriptionPage } from './pages/user/AccountPages';
import { CamerasPage } from './pages/user/CamerasPage';
import { EventsPage } from './pages/user/EventsPage';
import { LiveMonitorPage } from './pages/user/LiveMonitorPage';
import { NotificationsPage } from './pages/user/NotificationsPage';
import { UserDashboard } from './pages/user/UserDashboard';

export default function App() {
  return (
    <AuthProvider>
      <AlertProvider>
        <BrowserRouter>
          <Routes>
            {/* Public routes */}
            <Route path="/" element={<LandingPage />} />
            <Route path="/features" element={<FeaturesPage />} />
            <Route path="/pricing" element={<PricingPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/setup-admin" element={<SetupAdminPage />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />
            <Route path="/reset-password" element={<ResetPasswordPage />} />

            {/* User routes */}
            <Route path="/app" element={<ProtectedRoute><AppLayout><UserDashboard /></AppLayout></ProtectedRoute>} />
            <Route path="/app/cameras" element={<ProtectedRoute><AppLayout><CamerasPage /></AppLayout></ProtectedRoute>} />
            <Route path="/app/live" element={<ProtectedRoute><AppLayout><LiveMonitorPage /></AppLayout></ProtectedRoute>} />
            <Route path="/app/events" element={<ProtectedRoute><AppLayout><EventsPage /></AppLayout></ProtectedRoute>} />
            <Route path="/app/notifications" element={<ProtectedRoute><AppLayout><NotificationsPage /></AppLayout></ProtectedRoute>} />
            <Route path="/app/subscription" element={<ProtectedRoute><AppLayout><SubscriptionPage /></AppLayout></ProtectedRoute>} />
            <Route path="/app/settings" element={<ProtectedRoute><AppLayout><SettingsPage /></AppLayout></ProtectedRoute>} />

            {/* Admin routes */}
            <Route path="/admin" element={<ProtectedRoute adminOnly><AppLayout isAdminArea><AdminOverviewPage /></AppLayout></ProtectedRoute>} />
            <Route path="/admin/users" element={<ProtectedRoute adminOnly><AppLayout isAdminArea><AdminUsersPage /></AppLayout></ProtectedRoute>} />
            <Route path="/admin/users/:userId" element={<ProtectedRoute adminOnly><AppLayout isAdminArea><AdminUserDetailPage /></AppLayout></ProtectedRoute>} />
            <Route path="/admin/allocations" element={<ProtectedRoute adminOnly><AppLayout isAdminArea><AdminAllocationsPage /></AppLayout></ProtectedRoute>} />
            <Route path="/admin/model" element={<ProtectedRoute adminOnly><AppLayout isAdminArea><AdminModelSettingsPage /></AppLayout></ProtectedRoute>} />
            <Route path="/admin/health" element={<ProtectedRoute adminOnly><AppLayout isAdminArea><AdminSystemHealthPage /></AppLayout></ProtectedRoute>} />
            <Route path="/admin/audit" element={<ProtectedRoute adminOnly><AppLayout isAdminArea><AdminAuditLogsPage /></AppLayout></ProtectedRoute>} />

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AlertProvider>
    </AuthProvider>
  );
}
