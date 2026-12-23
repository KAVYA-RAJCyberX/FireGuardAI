import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Flame, Shield } from 'lucide-react';
import { useAuth } from '../../contexts/AuthContext';
import { apiFetch } from '../../lib/api';

function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-navy-950 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-xl border border-slate-200 p-8">
        <Link to="/" className="flex items-center gap-2.5 mb-6 justify-center">
          <div className="h-9 w-9 rounded-lg bg-red-600 flex items-center justify-center">
            <Flame className="h-5 w-5 text-white" />
          </div>
          <span className="font-extrabold text-lg text-navy-900 tracking-tight">FireGuard AI</span>
        </Link>
        <h1 className="text-xl font-bold text-slate-900 text-center">{title}</h1>
        <p className="text-sm text-slate-500 text-center mt-1 mb-6">{subtitle}</p>
        {children}
      </div>
    </div>
  );
}

export function LoginPage() {
  const { login, needsAdminSetup } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await login(email, password);
      navigate(user.role === 'admin' ? '/admin' : '/app');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell title="Sign in to FireGuard AI" subtitle="Access your live cameras and fire alerts">
      {needsAdminSetup && (
        <div className="mb-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
          No administrator configured yet.{' '}
          <Link to="/setup-admin" className="font-bold underline">Run one-time setup</Link>
        </div>
      )}
      {error && <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label">Email Address</label>
          <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" />
        </div>
        <div>
          <label className="label">Password</label>
          <input className="input" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
        </div>
        <button className="btn-primary w-full py-2.5" disabled={submitting}>
          {submitting ? 'Signing in...' : 'Sign In'}
        </button>
      </form>
      <div className="mt-5 flex items-center justify-between text-xs text-slate-600">
        <Link to="/forgot-password" className="hover:underline">Forgot password?</Link>
        <Link to="/register" className="font-semibold text-navy-900 hover:underline">Create account</Link>
      </div>
    </AuthShell>
  );
}

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState('');
  const [companyName, setCompanyName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await register({ full_name: fullName, company_name: companyName, email, password });
      navigate('/app');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell title="Create Customer Account" subtitle="Isolated workspace with encrypted camera credentials">
      {error && <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label">Full Name</label>
          <input className="input" required value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Jane Smith" />
        </div>
        <div>
          <label className="label">Company / Site Name</label>
          <input className="input" value={companyName} onChange={(e) => setCompanyName(e.target.value)} placeholder="Acme Warehousing" />
        </div>
        <div>
          <label className="label">Email Address</label>
          <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="jane@acme.com" />
        </div>
        <div>
          <label className="label">Password (8+ chars, upper, lower, number)</label>
          <input className="input" type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <button className="btn-primary w-full py-2.5" disabled={submitting}>
          {submitting ? 'Creating account...' : 'Create Account'}
        </button>
      </form>
      <div className="mt-5 text-center text-xs text-slate-600">
        Already registered? <Link to="/login" className="font-semibold text-navy-900 hover:underline">Sign in</Link>
      </div>
    </AuthShell>
  );
}

export function SetupAdminPage() {
  const { setupAdmin, needsAdminSetup } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState('System Administrator');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await setupAdmin({ full_name: fullName, email, password });
      navigate('/admin');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Setup failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell title="One-Time Administrator Setup" subtitle="Creates the first platform admin account (disables automatically after use)">
      {!needsAdminSetup && (
        <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          An administrator already exists. Please <Link to="/login" className="underline font-semibold">sign in</Link>.
        </div>
      )}
      {error && <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      <form onSubmit={onSubmit} className="space-y-4">
        <div className="flex items-center gap-2 text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-lg p-3">
          <Shield className="h-4 w-4 text-navy-900 shrink-0" />
          No default admin password is ever hardcoded in FireGuard AI.
        </div>
        <div>
          <label className="label">Admin Name</label>
          <input className="input" required value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </div>
        <div>
          <label className="label">Admin Email</label>
          <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="admin@yourcompany.com" />
        </div>
        <div>
          <label className="label">Strong Password</label>
          <input className="input" type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <button className="btn-navy w-full py-2.5" disabled={submitting || !needsAdminSetup}>
          {submitting ? 'Creating Admin...' : 'Initialize Administrator'}
        </button>
      </form>
    </AuthShell>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [devToken, setDevToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setMsg(null);
    try {
      const res = await apiFetch<{ message: string; detail?: { reset_token?: string } }>(
        '/api/auth/forgot-password',
        { method: 'POST', body: JSON.stringify({ email }) },
        false,
      );
      setMsg(res.message);
      setDevToken(res.detail?.reset_token || null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed');
    }
  };

  return (
    <AuthShell title="Forgot Password" subtitle="Request a single-use password reset token">
      {error && <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      {msg && (
        <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          <div>{msg}</div>
          {devToken && (
            <div className="mt-2 text-xs">
              Dev token (SMTP unconfigured):{' '}
              <Link to={`/reset-password?token=${encodeURIComponent(devToken)}`} className="font-mono underline break-all">
                Reset Password Now
              </Link>
            </div>
          )}
        </div>
      )}
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label">Email Address</label>
          <input className="input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <button className="btn-navy w-full py-2.5">Send Reset Instructions</button>
      </form>
      <div className="mt-4 text-center text-xs"><Link to="/login" className="text-slate-600 hover:underline">Back to Login</Link></div>
    </AuthShell>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [token, setToken] = useState(params.get('token') || '');
  const [password, setPassword] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiFetch<{ message: string }>(
        '/api/auth/reset-password',
        { method: 'POST', body: JSON.stringify({ token, new_password: password }) },
        false,
      );
      setMsg(res.message);
      setTimeout(() => navigate('/login'), 1500);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Reset failed');
    }
  };

  return (
    <AuthShell title="Reset Password" subtitle="Enter your reset token and choose a new password">
      {error && <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      {msg && <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label">Reset Token</label>
          <input className="input font-mono text-xs" required value={token} onChange={(e) => setToken(e.target.value)} />
        </div>
        <div>
          <label className="label">New Password</label>
          <input className="input" type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <button className="btn-primary w-full py-2.5">Update Password</button>
      </form>
    </AuthShell>
  );
}

export function VerifyEmailPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [token, setToken] = useState(params.get('token') || '');
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await apiFetch<{ message: string }>(
        '/api/auth/verify-email',
        { method: 'POST', body: JSON.stringify({ token }) },
        false,
      );
      setMsg(res.message);
      setTimeout(() => navigate('/app/settings'), 1200);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed');
    }
  };

  return (
    <AuthShell title="Verify Your Email" subtitle="Confirm your email address using the verification token">
      {error && <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}
      {msg && <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">{msg}</div>}
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label">Verification Token</label>
          <input className="input font-mono text-xs" required value={token} onChange={(e) => setToken(e.target.value)} />
        </div>
        <button className="btn-navy w-full py-2.5">Verify Email</button>
      </form>
    </AuthShell>
  );
}
