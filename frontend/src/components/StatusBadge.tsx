import React from 'react';

const STATUS_MAP: Record<string, { label: string; cls: string }> = {
  connected: { label: 'Connected', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  online: { label: 'Online', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  active: { label: 'Active', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  ready: { label: 'Ready', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  healthy: { label: 'Healthy', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  delivered: { label: 'Delivered', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  sent: { label: 'Sent', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  cleared: { label: 'Cleared', cls: 'bg-slate-100 text-slate-700 border-slate-200' },
  clear: { label: 'Clear', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  connecting: { label: 'Connecting', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  reconnecting: { label: 'Reconnecting', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  detected: { label: 'Verifying', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  queued: { label: 'Queued', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  suspended: { label: 'Suspended', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  locked: { label: 'Locked', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  muted: { label: 'Muted', cls: 'bg-amber-50 text-amber-700 border-amber-200' },
  skipped_unconfigured: { label: 'Unconfigured', cls: 'bg-slate-100 text-slate-600 border-slate-200' },
  unconfigured: { label: 'Unconfigured', cls: 'bg-slate-100 text-slate-600 border-slate-200' },
  disconnected: { label: 'Disconnected', cls: 'bg-slate-100 text-slate-600 border-slate-200' },
  offline: { label: 'Offline', cls: 'bg-slate-100 text-slate-600 border-slate-200' },
  confirmed: { label: 'FIRE CONFIRMED', cls: 'bg-red-600 text-white border-red-700 font-semibold' },
  auth_failed: { label: 'Auth Failed', cls: 'bg-red-50 text-red-700 border-red-200' },
  stream_unavailable: { label: 'Unavailable', cls: 'bg-red-50 text-red-700 border-red-200' },
  disabled: { label: 'Disabled', cls: 'bg-red-50 text-red-700 border-red-200' },
  revoked: { label: 'Revoked', cls: 'bg-red-50 text-red-700 border-red-200' },
  failed: { label: 'Failed', cls: 'bg-red-50 text-red-700 border-red-200' },
  missing: { label: 'Model Missing', cls: 'bg-red-50 text-red-700 border-red-200' },
  error: { label: 'Error', cls: 'bg-red-50 text-red-700 border-red-200' },
};

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const key = (status || '').toLowerCase();
  const cfg = STATUS_MAP[key] || {
    label: status || 'Unknown',
    cls: 'bg-slate-100 text-slate-700 border-slate-200',
  };
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${cfg.cls}`}>
      {label || cfg.label}
    </span>
  );
}
