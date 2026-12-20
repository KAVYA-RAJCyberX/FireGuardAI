import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, Eye, X } from 'lucide-react';
import { StatusBadge } from '../../components/StatusBadge';
import { useAlerts } from '../../contexts/AlertContext';
import { apiFetch, formatDateTime, getAccessToken } from '../../lib/api';
import { apiUrl } from '../../lib/config';
import { DetectionEvent } from '../../lib/types';

export function EventsPage() {
  const [events, setEvents] = useState<DetectionEvent[]>([]);
  const [filter, setFilter] = useState('');
  const [snapshotEv, setSnapshotEv] = useState<DetectionEvent | null>(null);
  const { lastCameraUpdate } = useAlerts();

  const load = useCallback(async () => {
    const q = filter ? `?status=${encodeURIComponent(filter)}` : '';
    const list = await apiFetch<DetectionEvent[]>(`/api/events${q}`);
    setEvents(list);
  }, [filter]);

  useEffect(() => {
    load().catch(() => {});
  }, [load, lastCameraUpdate]);

  const acknowledge = async (id: number) => {
    await apiFetch(`/api/events/${id}/acknowledge`, {
      method: 'POST',
      body: JSON.stringify({ notes: 'Acknowledged in event history' }),
    });
    load();
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Detection Event History</h1>
          <p className="text-sm text-slate-500">
            Model confidence reflects prediction score, not guaranteed accuracy. Confirmation status tracks multi-frame verification.
          </p>
        </div>
        <select className="input sm:w-44" value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">All Statuses</option>
          <option value="confirmed">Confirmed</option>
          <option value="cleared">Cleared</option>
          <option value="detected">Detected</option>
        </select>
      </div>

      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-5 py-3 text-left">Camera</th>
                <th className="px-5 py-3 text-left">Class</th>
                <th className="px-5 py-3 text-left">Model Confidence</th>
                <th className="px-5 py-3 text-left">Confirmation</th>
                <th className="px-5 py-3 text-left">Detected / Cleared</th>
                <th className="px-5 py-3 text-left">Evidence</th>
                <th className="px-5 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {events.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-5 py-10 text-center text-slate-400">No events match your filter.</td>
                </tr>
              ) : (
                events.map((ev) => (
                  <tr key={ev.id} className="hover:bg-slate-50">
                    <td className="px-5 py-3">
                      <div className="font-semibold text-slate-900">{ev.camera_name}</div>
                      <div className="text-xs text-slate-500">{ev.camera_location}</div>
                    </td>
                    <td className="px-5 py-3 text-xs font-bold uppercase text-red-700">{ev.label}</td>
                    <td className="px-5 py-3 font-mono text-xs">
                      {(ev.confidence * 100).toFixed(1)}%
                      <div className="text-slate-400">peak {(ev.peak_confidence * 100).toFixed(1)}% · {ev.consecutive_hits} hits</div>
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge status={ev.status} />
                      {ev.acknowledged && <div className="text-[11px] text-emerald-700 mt-1">Acknowledged</div>}
                    </td>
                    <td className="px-5 py-3 text-xs text-slate-600">
                      <div>{formatDateTime(ev.detected_at)}</div>
                      {ev.cleared_at && <div className="text-slate-400">Cleared: {formatDateTime(ev.cleared_at)}</div>}
                    </td>
                    <td className="px-5 py-3">
                      {ev.snapshot_filename ? (
                        <button onClick={() => setSnapshotEv(ev)} className="inline-flex items-center gap-1 text-xs font-semibold text-navy-900 hover:underline">
                          <Eye className="h-3.5 w-3.5" /> View Snapshot
                        </button>
                      ) : (
                        <span className="text-xs text-slate-400">None</span>
                      )}
                    </td>
                    <td className="px-5 py-3 text-right">
                      {!ev.acknowledged && (
                        <button onClick={() => acknowledge(ev.id)} className="btn-secondary text-xs px-2.5 py-1.5">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Ack
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {snapshotEv && snapshotEv.snapshot_filename && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl overflow-hidden max-w-3xl w-full shadow-2xl">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <div>
                <div className="font-bold text-slate-900">Evidence Snapshot — {snapshotEv.camera_name}</div>
                <div className="text-xs text-slate-500">
                  {snapshotEv.label.toUpperCase()} · Model confidence {(snapshotEv.confidence * 100).toFixed(1)}% · {formatDateTime(snapshotEv.detected_at)}
                </div>
              </div>
              <button onClick={() => setSnapshotEv(null)} className="text-slate-400 hover:text-slate-800"><X className="h-5 w-5" /></button>
            </div>
            <img
              src={apiUrl(`/api/events/snapshots/${encodeURIComponent(snapshotEv.snapshot_filename)}?token=${encodeURIComponent(getAccessToken() || '')}`)}
              alt="Fire detection evidence"
              className="w-full max-h-[75vh] object-contain bg-black"
            />
          </div>
        </div>
      )}
    </div>
  );
}
