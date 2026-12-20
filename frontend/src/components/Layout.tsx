import React, { useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import {
  Activity,
  Bell,
  Camera,
  CheckCircle2,
  Cpu,
  CreditCard,
  Flame,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  MonitorPlay,
  ScrollText,
  Settings,
  Shield,
  SlidersHorizontal,
  Users,
  Volume2,
  VolumeX,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react';
import { useAlerts } from '../contexts/AlertContext';
import { useAuth } from '../contexts/AuthContext';
import { formatDateTime } from '../lib/api';

const USER_NAV = [
  { to: '/app', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/app/cameras', label: 'Cameras & Agents', icon: Camera },
  { to: '/app/live', label: 'Live Monitoring', icon: MonitorPlay },
  { to: '/app/events', label: 'Detection Events', icon: History },
  { to: '/app/notifications', label: 'Notifications', icon: Bell },
  { to: '/app/subscription', label: 'Subscription', icon: CreditCard },
  { to: '/app/settings', label: 'Account Settings', icon: Settings },
];

const ADMIN_NAV = [
  { to: '/admin', label: 'Admin Overview', icon: Shield, end: true },
  { to: '/admin/users', label: 'All Users', icon: Users },
  { to: '/admin/allocations', label: 'Allocations & Licenses', icon: SlidersHorizontal },
  { to: '/admin/model', label: 'YOLO26 Model Settings', icon: Cpu },
  { to: '/admin/health', label: 'System Health', icon: Activity },
  { to: '/admin/audit', label: 'Audit Logs', icon: ScrollText },
];

export function AppLayout({ children, isAdminArea = false }: { children: React.ReactNode; isAdminArea?: boolean }) {
  const { user, logout } = useAuth();
  const { activeAlerts, wsConnected, alarmMuted, toggleMute, acknowledgeAlert } = useAlerts();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const navigate = useNavigate();

  const navItems = isAdminArea ? ADMIN_NAV : USER_NAV;

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen flex bg-slate-50">
      {/* Mobile backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/50 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Dark Navy Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-navy-900 text-slate-200 flex flex-col transition-transform lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex items-center justify-between px-5 h-16 border-b border-navy-700">
          <Link to={isAdminArea ? '/admin' : '/app'} className="flex items-center gap-2.5">
            <div className="h-8 w-8 rounded-lg bg-red-600 flex items-center justify-center">
              <Flame className="h-5 w-5 text-white" />
            </div>
            <div>
              <div className="font-bold text-sm tracking-tight text-white leading-none">FireGuard AI</div>
              <div className="text-[10px] uppercase tracking-wider text-slate-400 mt-0.5">
                {isAdminArea ? 'Admin Console' : 'CCTV Detection'}
              </div>
            </div>
          </Link>
          <button className="lg:hidden text-slate-400 hover:text-white" onClick={() => setSidebarOpen(false)}>
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-red-600 text-white'
                    : 'text-slate-300 hover:bg-navy-800 hover:text-white'
                }`
              }
            >
              <item.icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </NavLink>
          ))}

          {user?.role === 'admin' && (
            <div className="pt-4 mt-4 border-t border-navy-700">
              <Link
                to={isAdminArea ? '/app' : '/admin'}
                onClick={() => setSidebarOpen(false)}
                className="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium text-amber-300 hover:bg-navy-800 transition-colors"
              >
                {isAdminArea ? <LayoutDashboard className="h-4 w-4" /> : <Shield className="h-4 w-4" />}
                <span>{isAdminArea ? 'Switch to User View' : 'Switch to Admin Panel'}</span>
              </Link>
            </div>
          )}
        </nav>

        <div className="p-4 border-t border-navy-700 space-y-3">
          <div className="text-xs text-slate-400 truncate">
            <div className="font-semibold text-white truncate">{user?.full_name}</div>
            <div className="truncate">{user?.email}</div>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-2 rounded-lg bg-navy-800 hover:bg-navy-700 px-3 py-2 text-xs font-medium text-slate-200 transition-colors"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top bar */}
        <header className="h-16 bg-white border-b border-slate-200 px-4 sm:px-6 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <button
              className="lg:hidden p-2 rounded-lg text-slate-600 hover:bg-slate-100"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="hidden sm:flex items-center gap-2 text-xs font-medium text-slate-500">
              {wsConnected ? (
                <span className="inline-flex items-center gap-1.5 text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-full px-2.5 py-1">
                  <Wifi className="h-3.5 w-3.5" /> Live Alerts Connected
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-amber-700 bg-amber-50 border border-amber-200 rounded-full px-2.5 py-1">
                  <WifiOff className="h-3.5 w-3.5" /> Alerts Reconnecting
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
            <button
              onClick={toggleMute}
              title={alarmMuted ? 'Unmute alarm audio (detection stays active)' : 'Mute alarm audio (detection stays active)'}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition-colors ${
                alarmMuted
                  ? 'border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              {alarmMuted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
              <span className="hidden sm:inline">{alarmMuted ? 'Alarm Muted (AI Active)' : 'Alarm Audio On'}</span>
            </button>
            {user && (
              <span className="inline-flex items-center rounded-full bg-navy-900 px-2.5 py-1 text-xs font-semibold uppercase text-white">
                {user.role}
              </span>
            )}
          </div>
        </header>

        {/* Active Fire Alert Banner */}
        {activeAlerts.length > 0 && (
          <div className="bg-red-600 text-white px-4 sm:px-6 py-3 shadow-md alert-pulse">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
              <div className="flex items-start gap-3">
                <Flame className="h-6 w-6 shrink-0 mt-0.5 animate-bounce" />
                <div>
                  <div className="font-bold text-sm sm:text-base">
                    FIRE ALERT! — {activeAlerts[0].camera_name} ({activeAlerts[0].camera_location || 'Unknown location'})
                  </div>
                  <div className="text-xs text-red-100 mt-0.5">
                    Status: Confirmed · Label: {activeAlerts[0].label.toUpperCase()} · Model confidence: {(activeAlerts[0].confidence * 100).toFixed(1)}% (not guaranteed accuracy) · Time: {formatDateTime(activeAlerts[0].detected_at)}
                    {activeAlerts.length > 1 && ` · +${activeAlerts.length - 1} more active alert(s)`}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  onClick={toggleMute}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-red-800 hover:bg-red-900 px-3 py-1.5 text-xs font-semibold"
                >
                  {alarmMuted ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
                  {alarmMuted ? 'Unmute' : 'Mute Alarm'}
                </button>
                <button
                  onClick={() => acknowledgeAlert(activeAlerts[0].id, activeAlerts[0].camera_id)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-white text-red-700 hover:bg-red-50 px-3 py-1.5 text-xs font-bold"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Acknowledge
                </button>
                <Link
                  to="/app/live"
                  className="inline-flex items-center rounded-lg border border-white/50 hover:bg-red-700 px-3 py-1.5 text-xs font-semibold"
                >
                  Inspect Feed
                </Link>
              </div>
            </div>
          </div>
        )}

        <main className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
