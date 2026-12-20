import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { DatabaseBackup, RefreshCw } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { apiFetch, formatDateTime } from '../../lib/api';
import { AuditLog, User } from '../../lib/types';

export function AdminAllocationsPage() {
  const [users, setUsers] = useState<User[]>([]);
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => {
    apiFetch<User[]>('/api/admin/users').then(setUsers).catch(() => {});
  };
  useEffect(load, []);

  const quickLimit = async (u: User, maxCameras: number) => {
    await apiFetch(`/api/admin/users/${u.id}/limits`, {
      method: 'PUT',
      body: JSON.stringify({ max_cameras: maxCameras }),
    });
    setMsg(`Updated ${u.email} camera allowance to ${maxCameras}.`);
    load();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Camera Allocations & Licenses</h1>
        <p className="text-sm text-slate-500">Quickly adjust per-customer camera quotas and inspect license keys.</p>
      </div>
      {msg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{msg}</div>}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3 text-left">Customer</th>
                <th className="px-4 py-3 text-left">Usage</th>
                <th className="px-4 py-3 text-left">License Key</th>
                <th className="px-4 py-3 text-left">Plan</th>
                <th className="px-4 py-3 text-right">Quick Allowance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="px-4 py-3">
                    <Link to={`/admin/users/${u.id}`} className="font-semibold text-navy-900 hover:underline">{u.full_name}</Link>
                    <div className="text-xs text-slate-500">{u.email}</div>
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{u.camera_count} / {u.camera_limit?.max_cameras ?? 2}</td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-600">{u.subscription?.license_key || '—'}</td>
                  <td className="px-4 py-3 uppercase text-xs font-semibold">{u.subscription?.plan_name}</td>
                  <td className="px-4 py-3 text-right whitespace-nowrap space-x-1">
                    {[2, 5, 10, 25].map((n) => (
                      <button key={n} onClick={() => quickLimit(u, n)} className="btn-secondary text-xs px-2.5 py-1">
                        {n}
                      </button>
                    ))}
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

export function AdminModelSettingsPage() {
  const [form, setForm] = useState({
    model_path: 'models/fire/best.pt',
    device: 'auto',
    confidence_threshold: 0.45,
    iou_threshold: 0.45,
    imgsz: 640,
    target_classes: 'fire,smoke',
    alert_classes: 'fire',
    inference_fps: 5,
    confirm_consecutive_frames: 3,
    confirm_window_seconds: 4,
    clear_consecutive_seconds: 8,
  });
  const [runtime, setRuntime] = useState<Record<string, unknown> | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    const res = await apiFetch<{ db_config: typeof form | null; runtime: Record<string, unknown> }>('/api/admin/model-config');
    if (res.db_config) setForm(res.db_config);
    setRuntime(res.runtime);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setMsg(null);
    try {
      const res = await apiFetch<{ message: string; runtime: Record<string, unknown> }>('/api/admin/model-config', {
        method: 'PUT',
        body: JSON.stringify(form),
      });
      setRuntime(res.runtime);
      setMsg(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const reloadModel = async () => {
    setMsg(null);
    const res = await apiFetch<{ loaded: boolean; runtime: Record<string, unknown> }>('/api/admin/model-config/reload', {
      method: 'POST',
    });
    setRuntime(res.runtime);
    setMsg(res.loaded ? 'YOLO26 model reloaded successfully.' : `Model reload failed: ${String(res.runtime.error || '')}`);
  };

  const gpu = runtime?.gpu as Record<string, unknown> | undefined;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">YOLO26 Model Configuration</h1>
          <p className="text-sm text-slate-500">Uses your trained checkpoint (`models/fire/best.pt`). Never falls back silently to an unrelated pretrained model.</p>
        </div>
        <button onClick={reloadModel} className="btn-secondary"><RefreshCw className="h-4 w-4" /> Reload Model</button>
      </div>

      {msg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{msg}</div>}
      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">{error}</div>}

      {runtime && (
        <div className="card p-5 grid sm:grid-cols-2 lg:grid-cols-4 gap-4 text-xs">
          <div>
            <div className="text-slate-500 uppercase font-semibold">Status</div>
            <div className="mt-1"><StatusBadge status={String(runtime.status)} /></div>
          </div>
          <div>
            <div className="text-slate-500 uppercase font-semibold">Device Used</div>
            <div className="mt-1 font-mono text-sm text-slate-900">{String(runtime.device_used)}</div>
            {gpu?.device_name ? <div className="text-slate-400">{String(gpu.device_name)}</div> : null}
          </div>
          <div>
            <div className="text-slate-500 uppercase font-semibold">VRAM Usage</div>
            <div className="mt-1 font-mono text-sm text-slate-900">
              {gpu?.cuda_available ? `${String(gpu.memory_used_mb)} / ${String(gpu.memory_total_mb)} MB` : 'CPU Mode'}
            </div>
          </div>
          <div>
            <div className="text-slate-500 uppercase font-semibold">Classes / Latency</div>
            <div className="mt-1 font-mono text-slate-900">{JSON.stringify(runtime.classes)}</div>
            <div className="text-slate-400">Last: {runtime.last_inference_ms ? `${runtime.last_inference_ms} ms` : '—'}</div>
          </div>
          {runtime.error ? <div className="sm:col-span-4 text-red-600 font-medium">{String(runtime.error)}</div> : null}
        </div>
      )}

      <form onSubmit={save} className="card p-6 space-y-4">
        <div className="grid md:grid-cols-2 gap-4">
          <div>
            <label className="label">Model Weights Path</label>
            <input className="input font-mono text-xs" value={form.model_path} onChange={(e) => setForm({ ...form, model_path: e.target.value })} />
          </div>
          <div>
            <label className="label">Compute Device</label>
            <select className="input" value={form.device} onChange={(e) => setForm({ ...form, device: e.target.value })}>
              <option value="auto">Auto (CUDA if available, CPU fallback)</option>
              <option value="cuda">CUDA GPU</option>
              <option value="cpu">CPU Only</option>
            </select>
          </div>
          <div>
            <label className="label">Confidence Threshold</label>
            <input className="input" type="number" step="0.05" min="0.05" max="0.99" value={form.confidence_threshold} onChange={(e) => setForm({ ...form, confidence_threshold: Number(e.target.value) })} />
          </div>
          <div>
            <label className="label">IoU Threshold</label>
            <input className="input" type="number" step="0.05" min="0.05" max="0.99" value={form.iou_threshold} onChange={(e) => setForm({ ...form, iou_threshold: Number(e.target.value) })} />
          </div>
          <div>
            <label className="label">Target Classes (displayed)</label>
            <input className="input" value={form.target_classes} onChange={(e) => setForm({ ...form, target_classes: e.target.value })} />
          </div>
          <div>
            <label className="label">Alert Classes (trigger alarm)</label>
            <input className="input" value={form.alert_classes} onChange={(e) => setForm({ ...form, alert_classes: e.target.value })} />
          </div>
          <div>
            <label className="label">Inference FPS</label>
            <input className="input" type="number" step="0.5" min="0.5" max="30" value={form.inference_fps} onChange={(e) => setForm({ ...form, inference_fps: Number(e.target.value) })} />
          </div>
          <div>
            <label className="label">Image Size (imgsz)</label>
            <input className="input" type="number" step="32" min="160" max="1280" value={form.imgsz} onChange={(e) => setForm({ ...form, imgsz: Number(e.target.value) })} />
          </div>
          <div>
            <label className="label">Confirm Consecutive Frames</label>
            <input className="input" type="number" min="1" max="30" value={form.confirm_consecutive_frames} onChange={(e) => setForm({ ...form, confirm_consecutive_frames: Number(e.target.value) })} />
          </div>
          <div>
            <label className="label">Confirm Window (seconds)</label>
            <input className="input" type="number" step="0.5" min="0.5" max="60" value={form.confirm_window_seconds} onChange={(e) => setForm({ ...form, confirm_window_seconds: Number(e.target.value) })} />
          </div>
          <div>
            <label className="label">Auto-Clear Quiet Time (seconds)</label>
            <input className="input" type="number" step="1" min="1" max="120" value={form.clear_consecutive_seconds} onChange={(e) => setForm({ ...form, clear_consecutive_seconds: Number(e.target.value) })} />
          </div>
        </div>
        <button className="btn-primary">Save & Apply Configuration</button>
      </form>
    </div>
  );
}

export function AdminSystemHealthPage() {
  const [health, setHealth] = useState<Record<string, unknown> | null>(null);
  const [backupMsg, setBackupMsg] = useState<string | null>(null);

  const load = () => {
    apiFetch<Record<string, unknown>>('/api/admin/system-health').then(setHealth).catch(() => {});
  };
  useEffect(() => {
    load();
    const t = window.setInterval(load, 8000);
    return () => window.clearInterval(t);
  }, []);

  const triggerBackup = async () => {
    const res = await apiFetch<{ status: string; filename?: string; message?: string }>('/api/admin/backup', { method: 'POST' });
    setBackupMsg(res.filename ? `Backup created: ${res.filename}` : (res.message || res.status));
  };

  const r = health?.resources as Record<string, number> | undefined;
  const db = health?.database as Record<string, string> | undefined;
  const yolo = health?.yolo_model as Record<string, unknown> | undefined;
  const cams = health?.cameras as Record<string, number> | undefined;
  const agents = health?.camera_agents as Record<string, unknown> | undefined;
  const notif = health?.notifications as Record<string, { status: string }> | undefined;
  const logs = (health?.recent_logs as Array<{ timestamp: string; level: string; logger: string; message: string }>) || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">System Health & Diagnostics</h1>
          <p className="text-sm text-slate-500">Live hardware, database, YOLO26 model, camera agents, and redacted diagnostic logs.</p>
        </div>
        <div className="flex gap-2">
          <button onClick={load} className="btn-secondary text-xs"><RefreshCw className="h-3.5 w-3.5" /> Refresh</button>
          <button onClick={triggerBackup} className="btn-navy text-xs"><DatabaseBackup className="h-3.5 w-3.5" /> Backup Database</button>
        </div>
      </div>
      {backupMsg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{backupMsg}</div>}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="card p-4">
          <div className="text-xs font-semibold uppercase text-slate-500">Backend & Database</div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <StatusBadge status="healthy" label="API Healthy" />
            <StatusBadge status={db?.status === 'connected' ? 'connected' : 'error'} label={`DB: ${db?.engine || '—'}`} />
          </div>
        </div>
        <div className="card p-4">
          <div className="text-xs font-semibold uppercase text-slate-500">YOLO26 Model</div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <StatusBadge status={String(yolo?.status || 'unloaded')} />
            <span className="text-xs font-mono text-slate-600">{String(yolo?.device_used || '')}</span>
          </div>
        </div>
        <div className="card p-4">
          <div className="text-xs font-semibold uppercase text-slate-500">CPU / RAM Usage</div>
          <div className="mt-2 text-lg font-bold text-slate-900">
            {r ? `${r.cpu_percent}% · ${r.ram_percent}%` : '—'}
          </div>
          {r && <div className="text-xs text-slate-400">{r.ram_used_gb} / {r.ram_total_gb} GB RAM · {r.disk_free_gb} GB free</div>}
        </div>
        <div className="card p-4">
          <div className="text-xs font-semibold uppercase text-slate-500">Cameras & Agents</div>
          <div className="mt-2 text-sm text-slate-800">
            <strong>{cams?.connected ?? 0}/{cams?.total ?? 0}</strong> connected · <strong>{String(agents?.online ?? 0)}</strong> agents online
          </div>
          <div className="text-xs text-slate-400">AI workers: {cams?.active_workers ?? 0}/{cams?.max_concurrent ?? 0}</div>
        </div>
      </div>

      {notif && (
        <div className="card p-5">
          <div className="text-xs font-semibold uppercase text-slate-500 mb-2">Notification Services</div>
          <div className="flex flex-wrap gap-3 text-xs">
            <div className="flex items-center gap-1.5">Browser WS: <StatusBadge status={notif.browser_ws?.status || 'unconfigured'} /></div>
            <div className="flex items-center gap-1.5">FCM Push: <StatusBadge status={notif.fcm_push?.status || 'unconfigured'} /></div>
            <div className="flex items-center gap-1.5">SMTP Email: <StatusBadge status={notif.smtp_email?.status || 'unconfigured'} /></div>
          </div>
        </div>
      )}

      <div className="card p-5">
        <div className="font-bold text-slate-900 mb-3">Recent Diagnostic Logs (Secrets Redacted)</div>
        <div className="bg-navy-950 text-slate-200 rounded-lg p-3 font-mono text-[11px] max-h-72 overflow-y-auto space-y-1">
          {logs.length === 0 ? (
            <div className="text-slate-500">No log entries captured yet.</div>
          ) : (
            logs.map((l, i) => (
              <div key={i} className="leading-relaxed">
                <span className="text-slate-500">{l.timestamp.slice(11, 19)}</span>{' '}
                <span className={l.level === 'ERROR' ? 'text-red-400' : l.level === 'WARNING' ? 'text-amber-400' : 'text-emerald-400'}>
                  {l.level}
                </span>{' '}
                <span className="text-sky-300">[{l.logger}]</span> {l.message}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}

export function AdminAuditLogsPage() {
  const [logs, setLogs] = useState<AuditLog[]>([]);
  useEffect(() => {
    apiFetch<AuditLog[]>('/api/admin/audit-logs').then(setLogs).catch(() => {});
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Administrator Audit Logs</h1>
        <p className="text-sm text-slate-500">Immutable history of admin changes across users, camera quotas, permissions, and model configuration.</p>
      </div>
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3 text-left">Time</th>
                <th className="px-4 py-3 text-left">Admin</th>
                <th className="px-4 py-3 text-left">Action</th>
                <th className="px-4 py-3 text-left">Target User</th>
                <th className="px-4 py-3 text-left">Previous → New</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {logs.map((l) => (
                <tr key={l.id}>
                  <td className="px-4 py-2.5 text-slate-500 whitespace-nowrap">{formatDateTime(l.created_at)}</td>
                  <td className="px-4 py-2.5 font-medium text-slate-800">{l.admin_email || `#${l.admin_id}`}</td>
                  <td className="px-4 py-2.5 font-mono text-navy-900">{l.action}</td>
                  <td className="px-4 py-2.5 text-slate-600">{l.target_user_email || '—'}</td>
                  <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500 max-w-md break-all">
                    {l.previous_value ? JSON.stringify(l.previous_value) : '—'} → {l.new_value ? JSON.stringify(l.new_value) : '—'}
                  </td>
                </tr>
              ))}
              {logs.length === 0 && (
                <tr><td colSpan={5} className="px-4 py-8 text-center text-slate-400">No audit entries recorded yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
