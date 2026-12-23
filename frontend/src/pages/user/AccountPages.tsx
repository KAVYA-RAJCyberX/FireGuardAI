import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check, CreditCard, KeyRound, MailCheck, ShieldCheck, Trash2 } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { useAuth } from '../../contexts/AuthContext';
import { apiFetch, clearTokens, formatDateTime } from '../../lib/api';

interface SessionRow {
  session_id: string;
  ip_address: string;
  user_agent: string;
  created_at: string;
  expires_at: string;
  is_current: boolean;
}

export function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState(user?.full_name || '');
  const [companyName, setCompanyName] = useState(user?.company_name || '');
  const [pwForm, setPwForm] = useState({ current_password: '', new_password: '' });
  const [deletePw, setDeletePw] = useState('');
  const [verifyToken, setVerifyToken] = useState('');
  const [devVerifyToken, setDevVerifyToken] = useState<string | null>(null);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadSessions = () => {
    apiFetch<SessionRow[]>('/api/auth/sessions').then(setSessions).catch(() => {});
  };

  useEffect(() => {
    loadSessions();
  }, []);

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch('/api/user/profile', {
        method: 'PUT',
        body: JSON.stringify({ full_name: fullName, company_name: companyName }),
      });
      await refreshUser();
      setMsg('Profile updated.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Update failed');
    }
  };

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch('/api/user/change-password', { method: 'POST', body: JSON.stringify(pwForm) });
      setPwForm({ current_password: '', new_password: '' });
      setMsg('Password changed successfully.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Password change failed');
    }
  };

  const revokeSession = async (sid: string) => {
    await apiFetch(`/api/auth/sessions/${sid}`, { method: 'DELETE' });
    loadSessions();
  };

  const sendVerification = async () => {
    setError(null);
    try {
      const res = await apiFetch<{ message: string; detail?: { verification_token?: string } }>(
        '/api/auth/send-verification',
        { method: 'POST' },
      );
      setMsg(res.message);
      if (res.detail?.verification_token) {
        setDevVerifyToken(res.detail.verification_token);
        setVerifyToken(res.detail.verification_token);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to send verification');
    }
  };

  const confirmVerification = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiFetch<{ message: string }>('/api/auth/verify-email', {
        method: 'POST',
        body: JSON.stringify({ token: verifyToken }),
      });
      setMsg(res.message);
      setDevVerifyToken(null);
      await refreshUser();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed');
    }
  };

  const deleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!confirm('Permanently delete your account, cameras, detection events, and snapshots? This cannot be undone.')) return;
    setError(null);
    try {
      await apiFetch('/api/user/account', {
        method: 'DELETE',
        body: JSON.stringify({ password: deletePw }),
      });
      clearTokens();
      navigate('/');
      window.location.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Account deletion failed');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Account Settings</h1>
        <p className="text-sm text-slate-500">Manage profile information, password, and active login sessions.</p>
      </div>
      {msg && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{msg}</div>}
      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700">{error}</div>}

      <div className="grid md:grid-cols-2 gap-6">
        <form onSubmit={saveProfile} className="card p-5 space-y-4">
          <h2 className="font-bold text-slate-900">Profile Details</h2>
          <div>
            <label className="label">Email</label>
            <input className="input bg-slate-50" disabled value={user?.email || ''} />
          </div>
          <div>
            <label className="label">Full Name</label>
            <input className="input" required value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </div>
          <div>
            <label className="label">Company / Site</label>
            <input className="input" value={companyName} onChange={(e) => setCompanyName(e.target.value)} />
          </div>
          <button className="btn-navy">Save Profile</button>
        </form>

        <form onSubmit={changePassword} className="card p-5 space-y-4">
          <div className="flex items-center gap-2"><KeyRound className="h-4 w-4 text-navy-900" /><h2 className="font-bold text-slate-900">Change Password</h2></div>
          <div>
            <label className="label">Current Password</label>
            <input className="input" type="password" required value={pwForm.current_password} onChange={(e) => setPwForm({ ...pwForm, current_password: e.target.value })} />
          </div>
          <div>
            <label className="label">New Password</label>
            <input className="input" type="password" required minLength={8} value={pwForm.new_password} onChange={(e) => setPwForm({ ...pwForm, new_password: e.target.value })} />
          </div>
          <button className="btn-primary">Update Password</button>
        </form>
      </div>

      <div className="card p-5">
        <h2 className="font-bold text-slate-900 mb-3">Active Sessions</h2>
          <div className="divide-y divide-slate-100 text-xs">
          {sessions.map((s) => (
            <div key={s.session_id} className="py-2.5 flex items-center justify-between gap-4">
              <div className="min-w-0">
                <div className="font-semibold text-slate-800">
                  {s.ip_address} {s.is_current && <span className="ml-1.5 rounded bg-emerald-100 text-emerald-700 px-1.5 py-0.5 text-[10px]">CURRENT</span>}
                </div>
                <div className="text-slate-400 truncate max-w-lg">{s.user_agent}</div>
                <div className="text-slate-400">Started: {formatDateTime(s.created_at)}</div>
              </div>
              {!s.is_current && (
                <button onClick={() => revokeSession(s.session_id)} className="text-red-600 font-semibold hover:underline shrink-0">Revoke</button>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Email Verification */}
      <div className="card p-5 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <MailCheck className="h-4 w-4 text-navy-900" />
            <h2 className="font-bold text-slate-900">Email Verification</h2>
          </div>
          <StatusBadge status={user?.email_verified ? 'active' : 'queued'} label={user?.email_verified ? 'Verified' : 'Unverified'} />
        </div>
        {!user?.email_verified && (
          <div className="space-y-3">
            <button type="button" onClick={sendVerification} className="btn-secondary text-xs">Send Verification Token</button>
            {devVerifyToken && (
              <div className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded p-2 font-mono break-all">
                Dev verification token (SMTP unconfigured): {devVerifyToken}
              </div>
            )}
            <form onSubmit={confirmVerification} className="flex gap-2">
              <input className="input font-mono text-xs" required placeholder="Paste verification token" value={verifyToken} onChange={(e) => setVerifyToken(e.target.value)} />
              <button className="btn-navy text-xs shrink-0">Verify</button>
            </form>
          </div>
        )}
      </div>

      {/* Delete Account & Data */}
      <form onSubmit={deleteAccount} className="card p-5 border-red-200 space-y-3">
        <div className="flex items-center gap-2 text-red-700">
          <Trash2 className="h-4 w-4" />
          <h2 className="font-bold">Danger Zone — Delete Account &amp; Data</h2>
        </div>
        <p className="text-xs text-slate-600">
          Permanently deletes your user account, cameras, encrypted credentials, detection events, notifications, and evidence snapshots.
        </p>
        <div className="flex flex-col sm:flex-row gap-2">
          <input className="input sm:max-w-xs" type="password" required placeholder="Confirm your password" value={deletePw} onChange={(e) => setDeletePw(e.target.value)} />
          <button type="submit" className="btn-primary text-xs">Permanently Delete My Account</button>
        </div>
      </form>
    </div>
  );
}

export function SubscriptionPage() {
  const { user } = useAuth();
  const sub = user?.subscription;
  const perms = user?.permissions;

  const permLabels: Array<[keyof NonNullable<typeof perms>, string]> = [
    ['fire_detection', 'YOLO26 Fire Detection'],
    ['camera_discovery', 'Automatic Camera Discovery'],
    ['live_monitoring', 'Live Video Monitoring'],
    ['push_notifications', 'Mobile Push Notifications (FCM)'],
    ['email_notifications', 'Email Notifications (SMTP)'],
    ['event_recording', 'Detection Event Recording'],
    ['evidence_snapshots', 'Evidence Snapshot Capture'],
  ];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Subscription & License Details</h1>
        <p className="text-sm text-slate-500">Camera quotas and module permissions are enforced server-side by your administrator.</p>
      </div>

      <div className="grid md:grid-cols-2 gap-6">
        <div className="card p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2"><CreditCard className="h-5 w-5 text-red-600" /><h2 className="font-bold text-slate-900">Plan Overview</h2></div>
            <StatusBadge status={sub?.status || 'active'} />
          </div>
          <div className="text-3xl font-extrabold uppercase text-navy-900">{sub?.plan_name || 'starter'}</div>
          <div className="text-sm text-slate-600 space-y-1">
            <div>Monthly rate: <strong>${sub?.monthly_price_usd?.toFixed(2) ?? '49.00'}</strong></div>
            <div>Camera allowance: <strong>{user?.camera_count ?? 0} / {user?.camera_limit?.max_cameras ?? 2}</strong></div>
            <div>Agent allowance: <strong>{user?.camera_limit?.max_agents ?? 2}</strong></div>
            <div>License key: <code className="font-mono bg-slate-100 px-2 py-0.5 rounded text-xs">{sub?.license_key || '—'}</code></div>
            <div>Expires: <strong>{formatDateTime(sub?.expires_at)}</strong></div>
          </div>
        </div>

        <div className="card p-6 space-y-4">
          <div className="flex items-center gap-2"><ShieldCheck className="h-5 w-5 text-emerald-600" /><h2 className="font-bold text-slate-900">Enabled Modules</h2></div>
          <ul className="space-y-2 text-sm">
            {perms && permLabels.map(([key, label]) => (
              <li key={key} className="flex items-center justify-between py-1 border-b border-slate-50">
                <span className="text-slate-700">{label}</span>
                {perms[key] ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700 text-xs font-semibold"><Check className="h-3.5 w-3.5" /> Enabled</span>
                ) : (
                  <span className="text-xs font-semibold text-red-600">Disabled</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
