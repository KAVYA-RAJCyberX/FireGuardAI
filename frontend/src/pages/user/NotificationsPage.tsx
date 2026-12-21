import React, { useCallback, useEffect, useState } from 'react';
import { Bell, Check, Copy, RefreshCw, ShieldAlert, Smartphone, Sparkles, Trash2, Volume2 } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { useAlerts } from '../../contexts/AlertContext';
import { apiFetch, formatDateTime } from '../../lib/api';
import { NotificationItem } from '../../lib/types';

interface Prefs {
  browser_alerts: boolean;
  audible_alarm: boolean;
  push_enabled: boolean;
  ntfy_enabled: boolean;
  ntfy_server_url: string;
  ntfy_topic: string;
  email_enabled: boolean;
  email_address: string;
  alert_on_smoke: boolean;
  save_snapshots: boolean;
  alarm_muted: boolean;
}

interface DeviceRow {
  id: number;
  platform: string;
  device_name: string;
  token_preview: string;
  is_active: boolean;
  last_used_at: string | null;
}

export function NotificationsPage() {
  const { testSiren } = useAlerts();
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [devices, setDevices] = useState<DeviceRow[]>([]);
  const [svcStatus, setSvcStatus] = useState<Record<string, { status: string; note?: string }> | null>(null);
  const [deviceForm, setDeviceForm] = useState({ device_name: '', platform: 'android', token: '' });
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    const [n, p, d, s] = await Promise.all([
      apiFetch<NotificationItem[]>('/api/notifications'),
      apiFetch<Prefs>('/api/notifications/preferences'),
      apiFetch<DeviceRow[]>('/api/notifications/devices'),
      apiFetch<Record<string, { status: string; note?: string }>>('/api/notifications/service-status'),
    ]);
    setItems(n);
    setPrefs(p);
    setDevices(d);
    setSvcStatus(s);
  }, []);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const savePrefs = async (override?: Prefs) => {
    const body = override || prefs;
    if (!body) return;
    setError(null);
    try {
      const updated = await apiFetch<Prefs>('/api/notifications/preferences', { method: 'PUT', body: JSON.stringify(body) });
      setPrefs(updated);
      setMsg('Notification preferences saved.');
      const s = await apiFetch<Record<string, { status: string; note?: string }>>('/api/notifications/service-status');
      setSvcStatus(s);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save preferences');
    }
  };

  const generateNtfyTopic = async () => {
    if (!prefs) return;
    setError(null);
    try {
      const res = await apiFetch<{ topic: string }>('/api/notifications/ntfy/generate-topic', { method: 'POST' });
      const next = { ...prefs, ntfy_topic: res.topic, ntfy_enabled: true };
      setPrefs(next);
      setMsg('Generated a secret topic. Subscribe to it in the ntfy phone app, then click Save ntfy Settings.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate topic');
    }
  };

  const copyTopic = async () => {
    if (!prefs?.ntfy_topic) return;
    try {
      await navigator.clipboard.writeText(prefs.ntfy_topic);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setMsg('Copy manually from the topic input box.');
    }
  };

  const requestBrowserPermission = async () => {
    if (typeof Notification !== 'undefined') {
      const p = await Notification.requestPermission();
      setMsg(`Browser notification permission: ${p}`);
    }
  };

  const sendTest = async (channel: 'browser' | 'ntfy' | 'push_fcm' | 'email') => {
    setError(null);
    const res = await apiFetch<NotificationItem>(`/api/notifications/test?channel=${channel}`, { method: 'POST' });
    setMsg(`Test (${channel}) status: ${res.status}${res.last_error ? ` — ${res.last_error}` : ''}`);
    load();
  };

  const addDevice = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch('/api/notifications/devices', { method: 'POST', body: JSON.stringify(deviceForm) });
      setDeviceForm({ device_name: '', platform: 'android', token: '' });
      setMsg('Mobile device token registered.');
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to register device');
    }
  };

  const removeDevice = async (id: number) => {
    await apiFetch(`/api/notifications/devices/${id}`, { method: 'DELETE' });
    load();
  };

  const retryNote = async (id: number) => {
    await apiFetch(`/api/notifications/${id}/retry`, { method: 'POST' });
    load();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Notifications & Mobile Devices</h1>
          <p className="text-sm text-slate-500">Delivered notifications do not prove a human operator has responded. Muting audio never disables detection.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={requestBrowserPermission} className="btn-secondary text-xs"><Bell className="h-3.5 w-3.5" /> Enable Browser Popups</button>
          <button onClick={testSiren} className="btn-secondary text-xs"><Volume2 className="h-3.5 w-3.5" /> Test Siren</button>
        </div>
      </div>

      {msg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{msg}</div>}
      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">{error}</div>}

      {/* Channel status cards */}
      {svcStatus && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {([
            ['browser_ws', 'Browser / WebSocket', 'browser'],
            ['ntfy_push', 'ntfy Mobile Push', 'ntfy'],
            ['fcm_push', 'Firebase Push (FCM)', 'push_fcm'],
            ['smtp_email', 'Email (SMTP)', 'email'],
          ] as const).map(([key, title, ch]) => (
            <div key={key} className="card p-4 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-sm text-slate-900">{title}</span>
                  <StatusBadge status={svcStatus[key]?.status || 'unconfigured'} />
                </div>
                {svcStatus[key]?.note && <p className="mt-2 text-xs text-slate-500">{svcStatus[key].note}</p>}
              </div>
              <button
                onClick={() => sendTest(ch)}
                className="btn-secondary text-xs px-3 py-1 mt-3 w-fit"
              >
                Send Test
              </button>
            </div>
          ))}
        </div>
      )}

      {/* Instant ntfy Mobile Push Setup */}
      {prefs && (
        <div className="card p-5 space-y-4 border-l-4 border-l-red-600">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Smartphone className="h-5 w-5 text-red-600" />
              <div>
                <h2 className="font-bold text-slate-900">Instant Phone Alerts via ntfy (Android &amp; iOS — Free, No Firebase)</h2>
                <p className="text-xs text-slate-500">Sends high-priority (urgent) lock-screen push notifications straight to the ntfy app on your phone.</p>
              </div>
            </div>
            <label className="inline-flex items-center gap-2 text-sm font-semibold text-slate-800 cursor-pointer shrink-0">
              <input
                type="checkbox"
                checked={Boolean(prefs.ntfy_enabled)}
                onChange={(e) => setPrefs({ ...prefs, ntfy_enabled: e.target.checked })}
                className="rounded border-slate-300 text-red-600 focus:ring-red-500"
              />
              Enable ntfy
            </label>
          </div>

          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <label className="label">Private Topic Name</label>
              <div className="flex gap-2">
                <input
                  className="input font-mono text-xs"
                  placeholder="e.g. fireguard-a1b2c3d4e5f6..."
                  value={prefs.ntfy_topic}
                  onChange={(e) => setPrefs({ ...prefs, ntfy_topic: e.target.value })}
                />
                <button type="button" onClick={generateNtfyTopic} className="btn-secondary text-xs px-3 shrink-0" title="Generate random secret topic">
                  <Sparkles className="h-3.5 w-3.5" /> Generate
                </button>
                <button type="button" onClick={copyTopic} disabled={!prefs.ntfy_topic} className="btn-secondary text-xs px-3 shrink-0" title="Copy topic">
                  {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                </button>
              </div>
            </div>
            <div>
              <label className="label">ntfy Server URL</label>
              <input
                className="input font-mono text-xs"
                placeholder="https://ntfy.sh"
                value={prefs.ntfy_server_url}
                onChange={(e) => setPrefs({ ...prefs, ntfy_server_url: e.target.value })}
              />
            </div>
          </div>

          <div className="bg-slate-50 border border-slate-200 rounded-lg p-3 text-xs text-slate-600 space-y-1">
            <div className="font-semibold text-slate-800">3-step phone setup:</div>
            <ol className="list-decimal list-inside space-y-0.5">
              <li>Install <strong>ntfy</strong> from Google Play or the Apple App Store.</li>
              <li>Tap <strong>+</strong> (Subscribe to topic) and paste your secret topic above.</li>
              <li>Click <strong>Save ntfy Settings</strong>, then click <strong>Send Test (ntfy)</strong> to hear your phone buzz.</li>
            </ol>
            <div className="flex items-start gap-1.5 text-amber-800 pt-1">
              <ShieldAlert className="h-3.5 w-3.5 shrink-0 mt-0.5" />
              <span>On public <code>ntfy.sh</code>, anyone who knows the topic name can subscribe—always use a long random topic generated above (or your own self-hosted ntfy server with <code>NTFY_ACCESS_TOKEN</code>).</span>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button onClick={() => savePrefs()} className="btn-navy text-xs">Save ntfy Settings</button>
            <button onClick={() => sendTest('ntfy')} className="btn-primary text-xs">Send Test (ntfy)</button>
          </div>
        </div>
      )}

      <div className="grid lg:grid-cols-2 gap-6">
        {/* Preferences */}
        {prefs && (
          <div className="card p-5 space-y-4">
            <h2 className="font-bold text-slate-900">Alert Preferences</h2>
            <div className="space-y-2.5 text-sm">
              {([
                ['browser_alerts', 'Browser popup alerts'],
                ['audible_alarm', 'Audible dashboard siren on confirmed fire'],
                ['push_enabled', 'Mobile push notifications (FCM)'],
                ['email_enabled', 'Email notifications (SMTP)'],
                ['alert_on_smoke', 'Trigger confirmed alerts on smoke class as well as fire'],
                ['save_snapshots', 'Save evidence snapshot JPEGs on confirmed events'],
              ] as const).map(([k, label]) => (
                <label key={k} className="flex items-center gap-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(prefs[k])}
                    onChange={(e) => setPrefs({ ...prefs, [k]: e.target.checked })}
                    className="rounded border-slate-300 text-red-600 focus:ring-red-500"
                  />
                  <span className="text-slate-700">{label}</span>
                </label>
              ))}
            </div>
            <div>
              <label className="label">Alert Email Address</label>
              <input className="input" value={prefs.email_address} onChange={(e) => setPrefs({ ...prefs, email_address: e.target.value })} />
            </div>
            <button onClick={() => savePrefs()} className="btn-navy">Save Preferences</button>
          </div>
        )}

        {/* Mobile Device Registration */}
        <div className="card p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Smartphone className="h-5 w-5 text-navy-900" />
            <h2 className="font-bold text-slate-900">Registered Mobile Devices (FCM)</h2>
          </div>
          <form onSubmit={addDevice} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <input className="input" required placeholder="Device name (e.g. Ops Phone)" value={deviceForm.device_name} onChange={(e) => setDeviceForm({ ...deviceForm, device_name: e.target.value })} />
              <select className="input" value={deviceForm.platform} onChange={(e) => setDeviceForm({ ...deviceForm, platform: e.target.value })}>
                <option value="android">Android</option>
                <option value="ios">iOS</option>
                <option value="web">Web Push</option>
              </select>
            </div>
            <input className="input font-mono text-xs" required minLength={10} placeholder="FCM Registration Token" value={deviceForm.token} onChange={(e) => setDeviceForm({ ...deviceForm, token: e.target.value })} />
            <button className="btn-primary text-xs">Register Device</button>
          </form>
          <div className="divide-y divide-slate-100 text-xs">
            {devices.map((d) => (
              <div key={d.id} className="py-2 flex items-center justify-between">
                <div>
                  <span className="font-semibold text-slate-800">{d.device_name}</span> ({d.platform})
                  <div className="font-mono text-slate-400">{d.token_preview}</div>
                </div>
                <button onClick={() => removeDevice(d.id)} className="text-red-600 p-1 hover:bg-red-50 rounded"><Trash2 className="h-3.5 w-3.5" /></button>
              </div>
            ))}
            {devices.length === 0 && <div className="text-slate-400 py-2">No mobile devices registered yet.</div>}
          </div>
        </div>
      </div>

      {/* Delivery Log */}
      <div className="card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 font-bold text-slate-900">Alert Delivery History</div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-2.5 text-left">Channel</th>
                <th className="px-4 py-2.5 text-left">Title / Recipient</th>
                <th className="px-4 py-2.5 text-left">Status</th>
                <th className="px-4 py-2.5 text-left">Attempts / Error</th>
                <th className="px-4 py-2.5 text-left">Time</th>
                <th className="px-4 py-2.5 text-right">Retry</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((n) => (
                <tr key={n.id}>
                  <td className="px-4 py-2.5 font-semibold uppercase">{n.channel}</td>
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-slate-900">{n.title}</div>
                    <div className="text-slate-400">{n.recipient}</div>
                  </td>
                  <td className="px-4 py-2.5"><StatusBadge status={n.status} /></td>
                  <td className="px-4 py-2.5 text-slate-500 max-w-xs truncate">
                    #{n.attempts} {n.last_error ? `· ${n.last_error}` : ''}
                  </td>
                  <td className="px-4 py-2.5 text-slate-500">{formatDateTime(n.created_at)}</td>
                  <td className="px-4 py-2.5 text-right">
                    {(n.status === 'failed' || n.status === 'queued') && (
                      <button onClick={() => retryNote(n.id)} className="inline-flex items-center gap-1 text-navy-900 font-semibold hover:underline">
                        <RefreshCw className="h-3 w-3" /> Retry
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {items.length === 0 && (
                <tr><td colSpan={6} className="px-4 py-6 text-center text-slate-400">No notifications recorded yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
