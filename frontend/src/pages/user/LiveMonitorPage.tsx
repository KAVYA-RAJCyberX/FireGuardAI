import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Camera as CameraIcon } from 'lucide-react';
import { CameraStreamTile } from '../../components/CameraStreamTile';
import { useAlerts } from '../../contexts/AlertContext';
import { apiFetch } from '../../lib/api';
import { Camera } from '../../lib/types';

export function LiveMonitorPage() {
  const [cameras, setCameras] = useState<Camera[]>([]);
  const [error, setError] = useState<string | null>(null);
  const { lastCameraUpdate } = useAlerts();

  const load = useCallback(async () => {
    try {
      const list = await apiFetch<Camera[]>('/api/cameras');
      setCameras(list);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load cameras');
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, lastCameraUpdate]);

  const handleToggle = async (cam: Camera) => {
    setError(null);
    try {
      await apiFetch(`/api/cameras/${cam.id}/${cam.monitoring_desired ? 'stop' : 'start'}`, { method: 'POST' });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Action failed');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Live Monitoring Wall</h1>
          <p className="text-sm text-slate-500">Real-time MJPEG feeds authenticated via short-lived stream tokens with YOLO26 bounding-box overlays.</p>
        </div>
        <Link to="/app/cameras" className="btn-secondary">Manage Cameras</Link>
      </div>

      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}

      {cameras.length === 0 ? (
        <div className="card p-12 text-center text-slate-500">
          <CameraIcon className="h-10 w-10 mx-auto mb-3 opacity-40" />
          <div className="font-semibold text-slate-700">No cameras added yet</div>
          <p className="text-sm mt-1">Add a USB webcam, RTSP camera, or ONVIF camera to start live monitoring.</p>
          <Link to="/app/cameras" className="btn-primary mt-4">Add Camera</Link>
        </div>
      ) : (
        <div className={`grid gap-5 ${cameras.length === 1 ? 'grid-cols-1 max-w-4xl' : 'grid-cols-1 lg:grid-cols-2'}`}>
          {cameras.map((cam) => (
            <CameraStreamTile key={cam.id} camera={cam} onToggleMonitoring={handleToggle} />
          ))}
        </div>
      )}
    </div>
  );
}
