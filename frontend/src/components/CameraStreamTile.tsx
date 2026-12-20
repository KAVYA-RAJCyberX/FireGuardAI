import React, { useEffect, useState } from 'react';
import { apiFetch } from '../lib/api';
import { Camera } from '../lib/types';
import { StatusBadge } from './StatusBadge';
import { AlertTriangle, Play, Square } from 'lucide-react';

export function CameraStreamTile({
  camera,
  onToggleMonitoring,
}: {
  camera: Camera;
  onToggleMonitoring?: (cam: Camera) => void;
}) {
  const [streamUrl, setStreamUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const mint = async () => {
      try {
        const res = await apiFetch<{ stream_url: string }>(`/api/cameras/${camera.id}/stream-token`, {
          method: 'POST',
        });
        if (active) {
          // Connect directly to the backend during Vite dev so http-proxy never buffers MJPEG chunks;
          // production deployments use same-origin Nginx with proxy_buffering off.
          const devOrigin =
            import.meta.env.DEV && window.location.port === '5173'
              ? `${window.location.protocol}//${window.location.hostname}:8000`
              : '';
          setStreamUrl(`${devOrigin}${res.stream_url}`);
          setError(null);
        }
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'Unable to start stream');
      }
    };
    mint();
    // Refresh short-lived stream token every 90s (before 120s expiry)
    const timer = window.setInterval(mint, 90000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [camera.id]);

  const isConfirmed = camera.detection_state === 'confirmed';

  return (
    <div
      className={`card overflow-hidden flex flex-col ${
        isConfirmed ? 'ring-2 ring-red-600 alert-pulse' : ''
      }`}
    >
      <div className="relative bg-navy-950 aspect-video flex items-center justify-center overflow-hidden">
        {streamUrl ? (
          <img
            src={streamUrl}
            alt={camera.name}
            className="w-full h-full object-contain"
          />
        ) : (
          <div className="text-slate-400 text-xs">{error || 'Requesting secure stream token...'}</div>
        )}
        {isConfirmed && (
          <div className="absolute bottom-2 right-2 flex items-center gap-1 rounded-full bg-red-600 px-2.5 py-1 text-xs font-bold text-white shadow">
            <AlertTriangle className="h-3.5 w-3.5" /> FIRE CONFIRMED
          </div>
        )}
      </div>

      <div className="p-3.5 flex items-center justify-between gap-2 bg-white border-t border-slate-100">
        <div className="min-w-0">
          <div className="font-semibold text-sm text-slate-900 truncate">{camera.name}</div>
          <div className="text-xs text-slate-500 truncate">
            {camera.location} · {camera.camera_type.toUpperCase()}
          </div>
          <div className="flex flex-wrap items-center gap-1.5 mt-1.5">
            <StatusBadge status={camera.connection_status} />
            <StatusBadge
              status={camera.ai_active ? 'active' : 'disconnected'}
              label={camera.ai_active ? 'AI Active' : 'AI Stopped'}
            />
            {camera.latest_confidence !== null && camera.ai_active && (
              <span className="text-[11px] font-medium text-slate-600">
                {camera.latest_label?.toUpperCase()} {(camera.latest_confidence * 100).toFixed(1)}%
              </span>
            )}
          </div>
        </div>

        {onToggleMonitoring && (
          <button
            onClick={() => onToggleMonitoring(camera)}
            className={`shrink-0 rounded-lg px-2.5 py-1.5 text-xs font-semibold inline-flex items-center gap-1 ${
              camera.monitoring_desired
                ? 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                : 'bg-emerald-600 text-white hover:bg-emerald-700'
            }`}
          >
            {camera.monitoring_desired ? (
              <>
                <Square className="h-3 w-3" /> Stop
              </>
            ) : (
              <>
                <Play className="h-3 w-3" /> Start
              </>
            )}
          </button>
        )}
      </div>
    </div>
  );
}
