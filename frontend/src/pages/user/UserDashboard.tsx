import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { BarChart3, Camera, Cpu, Flame, MonitorPlay, Wifi, WifiOff } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { useAlerts } from '../../contexts/AlertContext';
import { apiFetch, formatDateTime } from '../../lib/api';

interface AnalyticsSummary {
  window_days: number;
  total_events: number;
  acknowledged_events: number;
  avg_confidence: number;
  daily_events: Array<{ date: string; count: number }>;
  by_camera: Array<{ camera: string; count: number }>;
}

interface DashboardData {
  stats: {
    allocated_cameras: number;
    total_cameras: number;
    connected_cameras: number;
    active_monitoring: number;
    disconnected_cameras: number;
    active_fire_alerts: number;
  };
  recent_events: Array<{
    id: number;
    camera_id: number;
    camera_name: string;
    camera_location: string;
    status: string;
    label: string;
    confidence: number;
    peak_confidence: number;
    acknowledged: boolean;
    detected_at: string;
  }>;
}

export function UserDashboard() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);
  const { lastCameraUpdate } = useAlerts();

  useEffect(() => {
    apiFetch<DashboardData>('/api/user/dashboard').then(setData).catch(() => {});
    apiFetch<AnalyticsSummary>('/api/analytics/summary?days=7').then(setAnalytics).catch(() => {});
  }, [lastCameraUpdate]);

  const stats = data?.stats;
  const cards = [
    { label: 'Allocated Cameras', value: stats?.allocated_cameras ?? '—', icon: Camera, tone: 'text-navy-900 bg-slate-100' },
    { label: 'Connected', value: stats?.connected_cameras ?? '—', icon: Wifi, tone: 'text-emerald-700 bg-emerald-50' },
    { label: 'AI Monitoring Active', value: stats?.active_monitoring ?? '—', icon: Cpu, tone: 'text-emerald-700 bg-emerald-50' },
    { label: 'Disconnected', value: stats?.disconnected_cameras ?? '—', icon: WifiOff, tone: 'text-slate-600 bg-slate-100' },
    { label: 'Active Fire Alerts', value: stats?.active_fire_alerts ?? '—', icon: Flame, tone: (stats?.active_fire_alerts ?? 0) > 0 ? 'text-white bg-red-600' : 'text-red-600 bg-red-50' },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Monitoring Dashboard</h1>
          <p className="text-sm text-slate-500">Live overview of your cameras, AI detection status, and recent incidents.</p>
        </div>
        <div className="flex gap-2">
          <Link to="/app/cameras" className="btn-secondary">Manage Cameras</Link>
          <Link to="/app/live" className="btn-navy"><MonitorPlay className="h-4 w-4" /> Live Wall</Link>
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        {cards.map((c) => (
          <div key={c.label} className="card p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">{c.label}</span>
              <div className={`h-8 w-8 rounded-lg flex items-center justify-center ${c.tone}`}>
                <c.icon className="h-4 w-4" />
              </div>
            </div>
            <div className="mt-3 text-3xl font-extrabold text-slate-900">{c.value}</div>
          </div>
        ))}
      </div>

      {/* 7-Day Detection Analytics */}
      {analytics && (
        <div className="card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <BarChart3 className="h-5 w-5 text-navy-900" />
              <h2 className="font-bold text-slate-900">7-Day Detection Analytics</h2>
            </div>
            <div className="text-xs text-slate-500">
              Total: <strong>{analytics.total_events}</strong> · Acknowledged: <strong>{analytics.acknowledged_events}</strong> · Avg confidence: <strong>{(analytics.avg_confidence * 100).toFixed(1)}%</strong>
            </div>
          </div>
          <div className="grid grid-cols-7 gap-2 items-end h-24 pt-2">
            {analytics.daily_events.map((d) => {
              const maxVal = Math.max(1, ...analytics.daily_events.map((x) => x.count));
              const pct = Math.round((d.count / maxVal) * 100);
              return (
                <div key={d.date} className="flex flex-col items-center gap-1 h-full justify-end">
                  <div className="text-[10px] font-semibold text-slate-600">{d.count}</div>
                  <div className="w-full max-w-[36px] bg-slate-100 rounded-t h-14 flex items-end overflow-hidden">
                    <div
                      className="w-full bg-red-600 rounded-t transition-all"
                      style={{ height: `${d.count > 0 ? Math.max(12, pct) : 0}%` }}
                    />
                  </div>
                  <div className="text-[10px] text-slate-400">{d.date.slice(5)}</div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      <div className="card overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
          <div>
            <h2 className="font-bold text-slate-900">Recent Detection Events</h2>
            <p className="text-xs text-slate-500">Model confidence is shown separately from confirmation status.</p>
          </div>
          <Link to="/app/events" className="text-xs font-semibold text-red-600 hover:underline">View All →</Link>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-5 py-3 text-left">Camera</th>
                <th className="px-5 py-3 text-left">Label</th>
                <th className="px-5 py-3 text-left">Model Confidence</th>
                <th className="px-5 py-3 text-left">Event Status</th>
                <th className="px-5 py-3 text-left">Time</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(!data || data.recent_events.length === 0) ? (
                <tr>
                  <td colSpan={5} className="px-5 py-8 text-center text-slate-400">
                    No fire detection events recorded yet. Connect and start monitoring a camera to begin.
                  </td>
                </tr>
              ) : (
                data.recent_events.map((ev) => (
                  <tr key={ev.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3 font-medium text-slate-900">
                      {ev.camera_name}
                      <div className="text-xs text-slate-500">{ev.camera_location}</div>
                    </td>
                    <td className="px-5 py-3 uppercase text-xs font-semibold">{ev.label}</td>
                    <td className="px-5 py-3 font-mono text-xs">{(ev.confidence * 100).toFixed(1)}% (peak {(ev.peak_confidence * 100).toFixed(1)}%)</td>
                    <td className="px-5 py-3"><StatusBadge status={ev.status} /></td>
                    <td className="px-5 py-3 text-xs text-slate-500">{formatDateTime(ev.detected_at)}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
