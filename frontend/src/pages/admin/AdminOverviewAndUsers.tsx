import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Camera, Cpu, Flame, Search, Shield, Users } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { apiFetch, formatDateTime } from '../../lib/api';
import { PermissionSet, User } from '../../lib/types';

export function AdminOverviewPage() {
  const [data, setData] = useState<Record<string, string | number> | null>(null);
  useEffect(() => {
    apiFetch<Record<string, string | number>>('/api/admin/overview').then(setData).catch(() => {});
  }, []);

  const items = [
    { label: 'Total Users', val: data?.total_users ?? '—', icon: Users },
    { label: 'Active Users', val: data?.active_users ?? '—', icon: Shield },
    { label: 'Total Cameras', val: data?.total_cameras ?? '—', icon: Camera },
    { label: 'AI Active Streams', val: data?.ai_active_cameras ?? '—', icon: Cpu },
    { label: 'Active Fire Alerts', val: data?.active_alerts ?? '—', icon: Flame },
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Administrator Overview</h1>
        <p className="text-sm text-slate-500">Global tenant governance, YOLO26 model status, and camera platform health.</p>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        {items.map((it) => (
          <div key={it.label} className="card p-4">
            <div className="flex items-center justify-between text-slate-500">
              <span className="text-xs font-semibold uppercase">{it.label}</span>
              <it.icon className="h-4 w-4" />
            </div>
            <div className="mt-2 text-3xl font-extrabold text-slate-900">{it.val}</div>
          </div>
        ))}
      </div>
      <div className="card p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase text-slate-500">YOLO26 Engine Status</div>
          <div className="mt-1 flex items-center gap-2">
            <StatusBadge status={String(data?.model_status || 'unloaded')} />
            <span className="text-sm text-slate-700 font-mono">Device: {String(data?.model_device || '—')}</span>
          </div>
        </div>
        <div className="flex gap-2">
          <Link to="/admin/users" className="btn-navy text-xs">Manage Users</Link>
          <Link to="/admin/model" className="btn-secondary text-xs">Model Settings</Link>
          <Link to="/admin/health" className="btn-secondary text-xs">System Health</Link>
        </div>
      </div>
    </div>
  );
}

export function AdminUsersPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');

  const load = useCallback(async () => {
    const params = new URLSearchParams();
    if (search.trim()) params.set('search', search.trim());
    if (statusFilter) params.set('status', statusFilter);
    const list = await apiFetch<User[]>(`/api/admin/users?${params.toString()}`);
    setUsers(list);
  }, [search, statusFilter]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">User Management</h1>
        <p className="text-sm text-slate-500">Inspect registered customer accounts, camera allocations, license status, and last login.</p>
      </div>
      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
          <input className="input pl-9" placeholder="Search by name, email, or company..." value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <select className="input sm:w-44" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All Statuses</option>
          <option value="active">Active</option>
          <option value="suspended">Suspended</option>
          <option value="disabled">Disabled</option>
          <option value="locked">Locked</option>
        </select>
      </div>
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3 text-left">ID / User</th>
                <th className="px-4 py-3 text-left">Role</th>
                <th className="px-4 py-3 text-left">Status</th>
                <th className="px-4 py-3 text-left">Cameras</th>
                <th className="px-4 py-3 text-left">Plan / License</th>
                <th className="px-4 py-3 text-left">Last Login</th>
                <th className="px-4 py-3 text-right">Manage</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <div className="font-semibold text-slate-900">#{u.id} · {u.full_name}</div>
                    <div className="text-xs text-slate-500">{u.email} {u.company_name ? `· ${u.company_name}` : ''}</div>
                  </td>
                  <td className="px-4 py-3 uppercase text-xs font-bold text-navy-900">{u.role}</td>
                  <td className="px-4 py-3"><StatusBadge status={u.status} /></td>
                  <td className="px-4 py-3 font-mono text-xs">{u.camera_count} / {u.camera_limit?.max_cameras ?? 2}</td>
                  <td className="px-4 py-3 text-xs">
                    <div className="uppercase font-semibold">{u.subscription?.plan_name || 'starter'}</div>
                    <div className="text-slate-400">{u.subscription?.status}</div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500">{formatDateTime(u.last_login_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <Link to={`/admin/users/${u.id}`} className="btn-secondary text-xs px-3 py-1.5">Configure</Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export function AdminUserDetailPage() {
  const { userId } = useParams();
  const [detail, setDetail] = useState<{
    user: User;
    cameras: Array<{ id: number; name: string; location: string; camera_type: string; connection_status: string; ai_active: boolean }>;
    events_count: number;
    active_sessions: number;
  } | null>(null);
  const [maxCameras, setMaxCameras] = useState(2);
  const [maxAgents, setMaxAgents] = useState(2);
  const [perms, setPerms] = useState<PermissionSet | null>(null);
  const [newPassword, setNewPassword] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const res = await apiFetch<NonNullable<typeof detail>>(`/api/admin/users/${userId}`);
    setDetail(res);
    setMaxCameras(res.user.camera_limit?.max_cameras ?? 2);
    setMaxAgents(res.user.camera_limit?.max_agents ?? 2);
    setPerms(res.user.permissions);
  }, [userId]);

  useEffect(() => {
    load().catch((e) => setError(e instanceof Error ? e.message : 'Failed to load user'));
  }, [load]);

  const runAction = async (fn: () => Promise<unknown>, successMsg: string) => {
    setError(null);
    setMsg(null);
    try {
      await fn();
      setMsg(successMsg);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Action failed');
    }
  };

  if (!detail) {
    return <div className="text-sm text-slate-500">{error || 'Loading user details...'}</div>;
  }

  const u = detail.user;
  const permKeys: Array<[keyof PermissionSet, string]> = [
    ['fire_detection', 'Fire Detection'],
    ['camera_discovery', 'Camera Discovery'],
    ['live_monitoring', 'Live Monitoring'],
    ['push_notifications', 'Push Notifications'],
    ['email_notifications', 'Email Notifications'],
    ['event_recording', 'Event Recording'],
    ['evidence_snapshots', 'Evidence Snapshots'],
  ];

  return (
    <div className="space-y-6">
      <Link to="/admin/users" className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-navy-900">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Users
      </Link>

      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">{u.full_name} <span className="text-base font-normal text-slate-500">(#{u.id})</span></h1>
          <p className="text-sm text-slate-500">{u.email} · {u.company_name || 'No company'} · Events: {detail.events_count} · Active sessions: {detail.active_sessions}</p>
        </div>
        <StatusBadge status={u.status} />
      </div>

      {msg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{msg}</div>}
      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">{error}</div>}

      <div className="grid lg:grid-cols-2 gap-6">
        {/* Camera & Agent Limits */}
        <div className="card p-5 space-y-4">
          <h2 className="font-bold text-slate-900">Camera & Agent Limits</h2>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">Max Cameras (current: {u.camera_count})</label>
              <input className="input" type="number" min={0} max={500} value={maxCameras} onChange={(e) => setMaxCameras(Number(e.target.value))} />
            </div>
            <div>
              <label className="label">Max Agents</label>
              <input className="input" type="number" min={0} max={100} value={maxAgents} onChange={(e) => setMaxAgents(Number(e.target.value))} />
            </div>
          </div>
          <button
            className="btn-navy"
            onClick={() =>
              runAction(
                () => apiFetch(`/api/admin/users/${u.id}/limits`, { method: 'PUT', body: JSON.stringify({ max_cameras: maxCameras, max_agents: maxAgents }) }),
                'Camera and agent limits updated (logged in audit trail).',
              )
            }
          >
            Save Limits
          </button>
        </div>

        {/* Account Control */}
        <div className="card p-5 space-y-4">
          <h2 className="font-bold text-slate-900">Account Access Control</h2>
          <p className="text-xs text-slate-500">Suspending or disabling stops active monitoring and revokes sessions. Customer data is never deleted.</p>
          <div className="flex flex-wrap gap-2">
            {(['active', 'suspended', 'disabled', 'locked'] as const).map((st) => (
              <button
                key={st}
                onClick={() =>
                  runAction(
                    () => apiFetch(`/api/admin/users/${u.id}/status`, { method: 'PUT', body: JSON.stringify({ status: st, reason: `Admin set ${st}` }) }),
                    `Account status updated to '${st}'.`,
                  )
                }
                className={st === 'active' ? 'btn-navy text-xs px-3 py-1.5' : 'btn-secondary text-xs px-3 py-1.5'}
              >
                Set {st}
              </button>
            ))}
            <button
              onClick={() =>
                runAction(
                  () => apiFetch(`/api/admin/users/${u.id}/revoke-sessions`, { method: 'POST' }),
                  'All active sessions revoked.',
                )
              }
              className="btn-secondary text-xs px-3 py-1.5 text-red-700"
            >
              Revoke Sessions
            </button>
          </div>
          <div className="pt-3 border-t border-slate-100 flex gap-2">
            <input className="input text-xs" type="password" placeholder="New password to force-reset" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
            <button
              className="btn-primary text-xs shrink-0"
              onClick={() =>
                runAction(
                  async () => {
                    await apiFetch(`/api/admin/users/${u.id}/reset-password`, { method: 'POST', body: JSON.stringify({ new_password: newPassword }) });
                    setNewPassword('');
                  },
                  'Password reset and sessions revoked.',
                )
              }
            >
              Reset PW
            </button>
          </div>
        </div>

        {/* Module Permissions */}
        {perms && (
          <div className="card p-5 space-y-4">
            <h2 className="font-bold text-slate-900">Module Permissions</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-sm">
              {permKeys.map(([k, label]) => (
                <label key={k} className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={perms[k]}
                    onChange={(e) => setPerms({ ...perms, [k]: e.target.checked })}
                    className="rounded border-slate-300 text-red-600"
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
            <button
              className="btn-navy"
              onClick={() =>
                runAction(
                  () => apiFetch(`/api/admin/users/${u.id}/permissions`, { method: 'PUT', body: JSON.stringify(perms) }),
                  'Module permissions updated.',
                )
              }
            >
              Save Module Permissions
            </button>
          </div>
        )}

        {/* User Cameras */}
        <div className="card p-5">
          <h2 className="font-bold text-slate-900 mb-3">Registered Cameras ({detail.cameras.length})</h2>
          <div className="divide-y divide-slate-100 text-xs">
            {detail.cameras.length === 0 ? (
              <div className="text-slate-400">No cameras registered.</div>
            ) : (
              detail.cameras.map((c) => (
                <div key={c.id} className="py-2 flex items-center justify-between">
                  <div>
                    <div className="font-semibold text-slate-800">{c.name}</div>
                    <div className="text-slate-400">{c.location} · {c.camera_type.toUpperCase()}</div>
                  </div>
                  <div className="flex gap-1.5">
                    <StatusBadge status={c.connection_status} />
                    <StatusBadge status={c.ai_active ? 'active' : 'disconnected'} label={c.ai_active ? 'AI On' : 'AI Off'} />
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
