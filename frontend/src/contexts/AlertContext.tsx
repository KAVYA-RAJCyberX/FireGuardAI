import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { audibleAlarm } from '../lib/alarm';
import { apiFetch, getAccessToken } from '../lib/api';
import { useAuth } from './AuthContext';

export interface ActiveFireAlert {
  id: number | null;
  camera_id: number;
  camera_name: string;
  camera_location: string;
  label: string;
  confidence: number;
  detected_at: string;
  muted: boolean;
}

interface AlertContextValue {
  activeAlerts: ActiveFireAlert[];
  wsConnected: boolean;
  alarmMuted: boolean;
  toggleMute: () => Promise<void>;
  acknowledgeAlert: (eventId: number | null, cameraId: number) => Promise<void>;
  dismissAllLocal: () => void;
  testSiren: () => void;
  lastCameraUpdate: number;
}

const AlertContext = createContext<AlertContextValue | null>(null);

export function AlertProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [activeAlerts, setActiveAlerts] = useState<ActiveFireAlert[]>([]);
  const [wsConnected, setWsConnected] = useState(false);
  const [alarmMuted, setAlarmMuted] = useState(false);
  const [lastCameraUpdate, setLastCameraUpdate] = useState(0);
  const wsRef = useRef<WebSocket | null>(null);

  // Sync mute state when user loads
  useEffect(() => {
    if (!user) {
      setActiveAlerts([]);
      audibleAlarm.stop();
      return;
    }
    apiFetch<{ alarm_muted: boolean }>('/api/notifications/preferences')
      .then((p) => setAlarmMuted(Boolean(p.alarm_muted)))
      .catch(() => {});
  }, [user]);

  useEffect(() => {
    if (activeAlerts.length > 0 && !alarmMuted) {
      audibleAlarm.start();
    } else {
      audibleAlarm.stop();
    }
  }, [activeAlerts, alarmMuted]);

  useEffect(() => {
    if (!user) {
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      setWsConnected(false);
      return;
    }

    let closed = false;
    let reconnectTimer: number | null = null;

    const connect = () => {
      const token = getAccessToken();
      if (!token || closed) return;
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const url = `${proto}//${window.location.host}/ws/alerts?token=${encodeURIComponent(token)}`;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => {
        setWsConnected(false);
        if (!closed) {
          reconnectTimer = window.setTimeout(connect, 4000);
        }
      };
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === 'fire_alert' && msg.event) {
            const ev = msg.event;
            const alert: ActiveFireAlert = {
              id: ev.id ?? null,
              camera_id: ev.camera_id,
              camera_name: ev.camera_name || 'Camera',
              camera_location: ev.camera_location || '',
              label: ev.label || 'fire',
              confidence: Number(ev.confidence || 0),
              detected_at: ev.detected_at || new Date().toISOString(),
              muted: Boolean(ev.muted),
            };
            setActiveAlerts((prev) => {
              const filtered = prev.filter((a) => a.camera_id !== alert.camera_id);
              return [alert, ...filtered];
            });
            setLastCameraUpdate(Date.now());
            if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
              new Notification(`FIRE ALERT — ${alert.camera_name}`, {
                body: `${alert.label.toUpperCase()} confirmed at ${alert.camera_location} (model confidence ${(alert.confidence * 100).toFixed(1)}%).`,
              });
            }
          } else if (msg.type === 'fire_cleared') {
            setActiveAlerts((prev) => prev.filter((a) => a.camera_id !== msg.camera_id));
            setLastCameraUpdate(Date.now());
          } else if (msg.type === 'camera_status' || msg.type === 'detection_state') {
            setLastCameraUpdate(Date.now());
          } else if (msg.type === 'notification_test') {
            if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
              new Notification(msg.title || 'FireGuard AI Test', { body: msg.body || '' });
            }
          }
        } catch {
          // ignore malformed frames
        }
      };
    };

    connect();
    return () => {
      closed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      audibleAlarm.stop();
    };
  }, [user]);

  const toggleMute = useCallback(async () => {
    const next = !alarmMuted;
    setAlarmMuted(next);
    try {
      await apiFetch(`/api/events/mute-alarm?muted=${next}`, { method: 'POST' });
    } catch {
      // keep local mute state responsive
    }
  }, [alarmMuted]);

  const acknowledgeAlert = useCallback(async (eventId: number | null, cameraId: number) => {
    if (eventId) {
      try {
        await apiFetch(`/api/events/${eventId}/acknowledge`, {
          method: 'POST',
          body: JSON.stringify({ notes: 'Acknowledged from live alert banner' }),
        });
      } catch {
        // ignore if already acknowledged
      }
    }
    setActiveAlerts((prev) => prev.filter((a) => a.camera_id !== cameraId));
  }, []);

  const dismissAllLocal = useCallback(() => {
    setActiveAlerts([]);
    audibleAlarm.stop();
  }, []);

  const testSiren = useCallback(() => {
    audibleAlarm.start();
    window.setTimeout(() => {
      if (activeAlerts.length === 0) audibleAlarm.stop();
    }, 1800);
  }, [activeAlerts.length]);

  return (
    <AlertContext.Provider
      value={{
        activeAlerts,
        wsConnected,
        alarmMuted,
        toggleMute,
        acknowledgeAlert,
        dismissAllLocal,
        testSiren,
        lastCameraUpdate,
      }}
    >
      {children}
    </AlertContext.Provider>
  );
}

export function useAlerts(): AlertContextValue {
  const ctx = useContext(AlertContext);
  if (!ctx) throw new Error('useAlerts must be used inside AlertProvider');
  return ctx;
}
