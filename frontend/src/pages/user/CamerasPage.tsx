import React, { useCallback, useEffect, useState } from 'react';
import {
  Camera as CameraIcon,
  Edit2,
  Key,
  Play,
  Plus,
  Radar,
  Server,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { useAlerts } from '../../contexts/AlertContext';
import { useAuth } from '../../contexts/AuthContext';
import { apiFetch, formatDateTime } from '../../lib/api';
import { Camera, CameraAgent, DiscoveredCamera } from '../../lib/types';

export function CamerasPage() {
  const { user, refreshUser } = useAuth();
  const { lastCameraUpdate } = useAlerts();
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [agents, setAgents] = useState<CameraAgent[]>([]);
  const [discovered, setDiscovered] = useState<DiscoveredCamera[] | null>(null);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Add/Edit modal state
  const [showModal, setShowModal] = useState(false);
  const [editing, setEditing] = useState<Camera | null>(null);
  const [form, setForm] = useState({
    name: '',
    location: '',
    camera_type: 'rtsp',
    connection_url: '',
    ip_address: '',
    port: '',
    device_index: '0',
    username: '',
    password: '',
    agent_id: '',
    confidence_threshold: '',
    target_fps: '',
  });

  // Agent registration
  const [agentName, setAgentName] = useState('');
  const [newAgentKey, setNewAgentKey] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [c, a] = await Promise.all([
        apiFetch<Camera[]>('/api/cameras'),
        apiFetch<CameraAgent[]>('/api/agents'),
      ]);
      setCameras(c);
      setAgents(a);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load cameras');
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll, lastCameraUpdate]);

  const openAddModal = (prefill?: Partial<typeof form>) => {
    setEditing(null);
    setForm({
      name: '',
      location: 'Main Floor',
      camera_type: 'rtsp',
      connection_url: '',
      ip_address: '',
      port: '',
      device_index: '0',
      username: '',
      password: '',
      agent_id: '',
      confidence_threshold: '',
      target_fps: '',
      ...prefill,
    });
    setShowModal(true);
  };

  const openEditModal = (cam: Camera) => {
    setEditing(cam);
    setForm({
      name: cam.name,
      location: cam.location,
      camera_type: cam.camera_type,
      connection_url: '', // never pre-populate secret URLs
      ip_address: cam.ip_address || '',
      port: cam.port ? String(cam.port) : '',
      device_index: cam.device_index !== null ? String(cam.device_index) : '0',
      username: '',
      password: '',
      agent_id: cam.agent_id ? String(cam.agent_id) : '',
      confidence_threshold: cam.confidence_threshold ? String(cam.confidence_threshold) : '',
      target_fps: cam.target_fps ? String(cam.target_fps) : '',
    });
    setShowModal(true);
  };

  const handleScan = async () => {
    setScanning(true);
    setError(null);
    try {
      const list = await apiFetch<DiscoveredCamera[]>('/api/cameras/discover', { method: 'POST' });
      setDiscovered(list);
      setNotice(`Discovery finished: ${list.length} compatible device(s) found.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Discovery failed');
    } finally {
      setScanning(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const body: Record<string, unknown> = {
      name: form.name,
      location: form.location,
      camera_type: form.camera_type,
      ip_address: form.ip_address || null,
      port: form.port ? Number(form.port) : null,
      confidence_threshold: form.confidence_threshold ? Number(form.confidence_threshold) : null,
      target_fps: form.target_fps ? Number(form.target_fps) : null,
    };
    if (form.camera_type === 'usb' || form.camera_type === 'webcam') {
      body.device_index = Number(form.device_index || 0);
    } else if (form.connection_url.trim()) {
      body.connection_url = form.connection_url.trim();
    }
    if (form.username) body.username = form.username;
    if (form.password) body.password = form.password;
    if (!editing && form.agent_id) body.agent_id = Number(form.agent_id);

    try {
      if (editing) {
        await apiFetch(`/api/cameras/${editing.id}`, { method: 'PUT', body: JSON.stringify(body) });
        setNotice('Camera updated.');
      } else {
        await apiFetch('/api/cameras', { method: 'POST', body: JSON.stringify(body) });
        setNotice('Camera added with encrypted credentials.');
      }
      setShowModal(false);
      await loadAll();
      await refreshUser();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Save failed');
    }
  };

  const handleDelete = async (cam: Camera) => {
    if (!confirm(`Remove camera "${cam.name}"?`)) return;
    try {
      await apiFetch(`/api/cameras/${cam.id}`, { method: 'DELETE' });
      await loadAll();
      await refreshUser();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed');
    }
  };

  const handleToggle = async (cam: Camera) => {
    setError(null);
    try {
      const action = cam.monitoring_desired ? 'stop' : 'start';
      await apiFetch(`/api/cameras/${cam.id}/${action}`, { method: 'POST' });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Action failed');
    }
  };

  const handleRegisterAgent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!agentName.trim()) return;
    setError(null);
    try {
      const res = await apiFetch<{ agent: CameraAgent; api_key: string }>('/api/agents/register', {
        method: 'POST',
        body: JSON.stringify({ name: agentName.trim() }),
      });
      setNewAgentKey(res.api_key);
      setAgentName('');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Agent registration failed');
    }
  };

  const handleRevokeAgent = async (id: number) => {
    if (!confirm('Revoke this local camera agent API key?')) return;
    await apiFetch(`/api/agents/${id}/revoke`, { method: 'DELETE' });
    await loadAll();
  };

  const limit = user?.camera_limit?.max_cameras ?? 2;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Camera Management & Discovery</h1>
          <p className="text-sm text-slate-500">
            Quota usage: <span className="font-semibold text-navy-900">{cameras.length} / {limit} cameras</span> · Credentials are Fernet-encrypted and never returned to the browser.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button onClick={handleScan} disabled={scanning} className="btn-secondary">
            <Radar className={`h-4 w-4 ${scanning ? 'animate-spin' : ''}`} />
            {scanning ? 'Scanning...' : 'Scan Cameras'}
          </button>
          <button onClick={() => openAddModal()} className="btn-primary">
            <Plus className="h-4 w-4" /> Add Camera
          </button>
        </div>
      </div>

      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
      {notice && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</div>}

      {/* Discovered Devices */}
      {discovered !== null && (
        <div className="card p-5">
          <div className="flex items-center justify-between mb-3">
            <h2 className="font-bold text-slate-900">Discovered Cameras ({discovered.length})</h2>
            <button onClick={() => setDiscovered(null)} className="text-xs text-slate-500 hover:text-slate-800">Dismiss</button>
          </div>
          {discovered.length === 0 ? (
            <p className="text-sm text-slate-500">
              No local USB webcams or ONVIF IP cameras responded. Ensure OS camera permissions are granted, or use <strong>Add Camera</strong> to enter an RTSP URL manually.
            </p>
          ) : (
            <div className="grid md:grid-cols-2 gap-3">
              {discovered.map((d, i) => (
                <div key={i} className="border border-slate-200 rounded-lg p-3 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="font-semibold text-sm text-slate-900 truncate">{d.name}</div>
                    <div className="text-xs text-slate-500">
                      {d.connection_type.toUpperCase()} {d.ip_address ? `· ${d.ip_address}:${d.port}` : ''} · {d.source}
                    </div>
                    <div className="text-[11px] text-slate-400 mt-0.5 truncate">{d.notes}</div>
                  </div>
                  <button
                    onClick={() =>
                      openAddModal({
                        name: d.name,
                        camera_type: d.connection_type === 'onvif' ? 'onvif' : d.connection_type === 'usb' ? 'usb' : 'webcam',
                        ip_address: d.ip_address || '',
                        port: d.port ? String(d.port) : '',
                        device_index: d.device_index !== null ? String(d.device_index) : '0',
                        connection_url: d.suggested_url || '',
                      })
                    }
                    className="btn-navy text-xs px-3 py-1.5 shrink-0"
                  >
                    Connect
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Cameras Table */}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-5 py-3 text-left">Camera</th>
                <th className="px-5 py-3 text-left">Type / Source</th>
                <th className="px-5 py-3 text-left">Connection</th>
                <th className="px-5 py-3 text-left">AI Status</th>
                <th className="px-5 py-3 text-left">Last Error</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {cameras.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-5 py-10 text-center text-slate-400">
                    <CameraIcon className="h-8 w-8 mx-auto mb-2 opacity-40" />
                    No cameras configured yet. Click <strong>Scan Cameras</strong> or <strong>Add Camera</strong>.
                  </td>
                </tr>
              ) : (
                cameras.map((cam) => (
                  <tr key={cam.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3">
                      <div className="font-semibold text-slate-900">{cam.name}</div>
                      <div className="text-xs text-slate-500">{cam.location}</div>
                    </td>
                    <td className="px-5 py-3">
                      <div className="text-xs font-semibold uppercase text-navy-900">{cam.camera_type}</div>
                      <div className="text-xs text-slate-500 font-mono truncate max-w-[220px]">{cam.display_source}</div>
                      {cam.has_credentials && (
                        <span className="inline-flex items-center gap-1 text-[11px] text-emerald-700 mt-0.5">
                          <Key className="h-3 w-3" /> Encrypted creds stored
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3"><StatusBadge status={cam.connection_status} /></td>
                    <td className="px-5 py-3">
                      <StatusBadge
                        status={cam.ai_active ? 'active' : 'disconnected'}
                        label={cam.ai_active ? 'AI Active' : 'AI Stopped'}
                      />
                    </td>
                    <td className="px-5 py-3 text-xs text-red-600 max-w-[180px] truncate">{cam.last_error || '—'}</td>
                    <td className="px-5 py-3 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          onClick={() => handleToggle(cam)}
                          className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold inline-flex items-center gap-1 ${
                            cam.monitoring_desired ? 'bg-slate-100 text-slate-700 hover:bg-slate-200' : 'bg-emerald-600 text-white hover:bg-emerald-700'
                          }`}
                        >
                          {cam.monitoring_desired ? <><Square className="h-3 w-3" /> Stop</> : <><Play className="h-3 w-3" /> Start</>}
                        </button>
                        <button onClick={() => openEditModal(cam)} className="p-1.5 rounded-lg text-slate-600 hover:bg-slate-100" title="Edit">
                          <Edit2 className="h-4 w-4" />
                        </button>
                        <button onClick={() => handleDelete(cam)} className="p-1.5 rounded-lg text-red-600 hover:bg-red-50" title="Delete">
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Local Camera Agent Registration */}
      <div className="card p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Server className="h-5 w-5 text-navy-900" />
          <div>
            <h2 className="font-bold text-slate-900">Local Camera Agents (Remote Sites)</h2>
            <p className="text-xs text-slate-500">Register a lightweight Python camera agent (`agent/agent.py`) for outbound-authenticated LAN discovery & capture.</p>
          </div>
        </div>
        <form onSubmit={handleRegisterAgent} className="flex flex-col sm:flex-row gap-2">
          <input className="input sm:max-w-xs" placeholder="Agent name (e.g. Warehouse-PC)" value={agentName} onChange={(e) => setAgentName(e.target.value)} />
          <button className="btn-navy"><Plus className="h-4 w-4" /> Register Agent</button>
        </form>
        {newAgentKey && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
            <div className="font-bold mb-1">Save this Agent API Key now (shown only once):</div>
            <code className="block bg-white border border-amber-200 rounded px-2 py-1.5 font-mono break-all select-all">{newAgentKey}</code>
          </div>
        )}
        {agents.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-slate-500 uppercase border-b border-slate-200">
                <tr>
                  <th className="py-2 text-left">Name</th>
                  <th className="py-2 text-left">Key Prefix</th>
                  <th className="py-2 text-left">Status</th>
                  <th className="py-2 text-left">Last Heartbeat</th>
                  <th className="py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {agents.map((ag) => (
                  <tr key={ag.id}>
                    <td className="py-2 font-semibold text-slate-800">{ag.name} ({ag.hostname || 'pending'})</td>
                    <td className="py-2 font-mono text-slate-500">{ag.api_key_prefix}...</td>
                    <td className="py-2"><StatusBadge status={ag.status} /></td>
                    <td className="py-2 text-slate-500">{formatDateTime(ag.last_heartbeat_at)}</td>
                    <td className="py-2 text-right">
                      {!ag.is_revoked && (
                        <button onClick={() => handleRevokeAgent(ag.id)} className="text-red-600 hover:underline font-semibold">Revoke</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Add / Edit Camera Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl shadow-xl w-full max-w-lg max-h-[90vh] overflow-y-auto p-6">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-bold text-slate-900">{editing ? 'Edit Camera' : 'Add Camera'}</h2>
              <button onClick={() => setShowModal(false)} className="text-slate-400 hover:text-slate-700"><X className="h-5 w-5" /></button>
            </div>
            <form onSubmit={handleSave} className="space-y-3.5">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="label">Camera Name</label>
                  <input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Main Entrance Cam 01" />
                </div>
                <div>
                  <label className="label">Location</label>
                  <input className="input" value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} placeholder="Ground Floor" />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="label">Camera Type</label>
                  <select className="input" value={form.camera_type} onChange={(e) => setForm({ ...form, camera_type: e.target.value })}>
                    <option value="rtsp">RTSP IP Camera / CCTV</option>
                    <option value="onvif">ONVIF Camera</option>
                    <option value="wifi_rtsp">Wi-Fi Camera (RTSP)</option>
                    <option value="usb">USB Webcam</option>
                    <option value="webcam">Laptop Webcam</option>
                    <option value="http_mjpeg">HTTP MJPEG Stream</option>
                    <option value="video_file">Controlled Test Video File</option>
                  </select>
                </div>
                {(form.camera_type === 'usb' || form.camera_type === 'webcam') ? (
                  <div>
                    <label className="label">Device Index</label>
                    <input className="input" type="number" min={0} max={32} value={form.device_index} onChange={(e) => setForm({ ...form, device_index: e.target.value })} />
                  </div>
                ) : (
                  <div>
                    <label className="label">IP Address (optional)</label>
                    <input className="input" value={form.ip_address} onChange={(e) => setForm({ ...form, ip_address: e.target.value })} placeholder="192.168.1.50" />
                  </div>
                )}
              </div>

              {form.camera_type !== 'usb' && form.camera_type !== 'webcam' && (
                <>
                  <div>
                    <label className="label">Connection URL {editing && '(leave blank to keep existing)'}</label>
                    <input
                      className="input font-mono text-xs"
                      value={form.connection_url}
                      onChange={(e) => setForm({ ...form, connection_url: e.target.value })}
                      placeholder={form.camera_type === 'video_file' ? 'C:\\path\\to\\fire_test.mp4' : 'rtsp://192.168.1.50:554/stream1'}
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="label">Username (encrypted)</label>
                      <input className="input" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} placeholder="admin" />
                    </div>
                    <div>
                      <label className="label">Password (encrypted)</label>
                      <input className="input" type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} placeholder={editing ? 'Leave blank to keep' : '••••••'} />
                    </div>
                  </div>
                </>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="label">Confidence Override</label>
                  <input className="input" type="number" step="0.05" min="0.05" max="0.99" placeholder="Global default" value={form.confidence_threshold} onChange={(e) => setForm({ ...form, confidence_threshold: e.target.value })} />
                </div>
                <div>
                  <label className="label">Inference FPS Override</label>
                  <input className="input" type="number" step="0.5" min="0.5" max="30" placeholder="Global default" value={form.target_fps} onChange={(e) => setForm({ ...form, target_fps: e.target.value })} />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
                <button type="button" onClick={() => setShowModal(false)} className="btn-secondary">Cancel</button>
                <button type="submit" className="btn-primary">{editing ? 'Save Changes' : 'Add Camera'}</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
