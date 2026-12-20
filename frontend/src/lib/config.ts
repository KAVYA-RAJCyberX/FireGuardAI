// Configurable backend origin for split cloud deployments (e.g., Vercel frontend + HF Spaces backend).
// Leave VITE_API_ORIGIN empty for same-origin Docker/Nginx or Vite dev proxy.

const RAW_ORIGIN = (import.meta.env.VITE_API_ORIGIN || '').trim();
export const API_ORIGIN = RAW_ORIGIN.replace(/\/+$/, '');

export function apiUrl(path: string): string {
  if (!path) return API_ORIGIN;
  if (/^https?:\/\//i.test(path)) return path;
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${API_ORIGIN}${normalized}`;
}

export function wsUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`;
  if (API_ORIGIN) {
    const wsOrigin = API_ORIGIN.replace(/^http/i, (m: string) => (m.toLowerCase() === 'https' ? 'wss' : 'ws'));
    return `${wsOrigin}${normalized}`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${normalized}`;
}

export function streamOrigin(): string {
  if (API_ORIGIN) return API_ORIGIN;
  if (import.meta.env.DEV && window.location.port === '5173') {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  return '';
}
