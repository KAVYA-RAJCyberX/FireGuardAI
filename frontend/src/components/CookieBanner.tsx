import React, { useState } from 'react';
import { Link } from 'react-router-dom';

const CONSENT_KEY = 'fg_cookie_consent';

export function CookieBanner() {
  const [accepted, setAccepted] = useState<boolean>(() => {
    try {
      return localStorage.getItem(CONSENT_KEY) === 'accepted';
    } catch {
      return true;
    }
  });

  if (accepted) return null;

  const accept = () => {
    try {
      localStorage.setItem(CONSENT_KEY, 'accepted');
    } catch {
      // ignore storage errors
    }
    setAccepted(true);
  };

  return (
    <aside
      aria-label="Cookie and local storage notice"
      className="fixed bottom-4 right-4 z-50 max-w-sm bg-navy-900 text-slate-100 border border-navy-700 rounded-xl shadow-2xl p-4 text-xs space-y-3"
    >
      <p className="leading-relaxed">
        FireGuard AI uses essential browser storage strictly for authentication tokens and alarm preferences—no third-party advertising trackers. Read our{' '}
        <Link to="/privacy" className="underline text-white font-semibold">Privacy Policy</Link> and{' '}
        <Link to="/terms" className="underline text-white font-semibold">Terms</Link>.
      </p>
      <div className="flex justify-end gap-2">
        <button onClick={accept} className="btn-primary text-xs px-3 py-1.5">
          Accept Essential Storage
        </button>
      </div>
    </aside>
  );
}
