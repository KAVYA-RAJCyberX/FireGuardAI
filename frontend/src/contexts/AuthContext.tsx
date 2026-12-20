import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiFetch, clearTokens, getAccessToken, saveTokens } from '../lib/api';
import { User } from '../lib/types';

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  needsAdminSetup: boolean;
  allowSelfRegistration: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (payload: { email: string; full_name: string; company_name: string; password: string }) => Promise<User>;
  setupAdmin: (payload: { email: string; full_name: string; password: string }) => Promise<User>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  refreshSetupStatus: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [needsAdminSetup, setNeedsAdminSetup] = useState(false);
  const [allowSelfRegistration, setAllowSelfRegistration] = useState(true);

  const refreshSetupStatus = useCallback(async () => {
    try {
      const s = await apiFetch<{ needs_admin_setup: boolean; allow_self_registration: boolean }>(
        '/api/auth/setup-status',
        {},
        false,
      );
      setNeedsAdminSetup(s.needs_admin_setup);
      setAllowSelfRegistration(s.allow_self_registration);
    } catch {
      // ignore if backend not reachable momentarily
    }
  }, []);

  const refreshUser = useCallback(async () => {
    if (!getAccessToken()) {
      setUser(null);
      return;
    }
    try {
      const me = await apiFetch<User>('/api/auth/me');
      setUser(me);
    } catch {
      clearTokens();
      setUser(null);
    }
  }, []);

  useEffect(() => {
    (async () => {
      await refreshSetupStatus();
      await refreshUser();
      setLoading(false);
    })();
  }, [refreshSetupStatus, refreshUser]);

  const login = async (email: string, password: string): Promise<User> => {
    const res = await apiFetch<{ access_token: string; refresh_token: string; user: User }>(
      '/api/auth/login',
      { method: 'POST', body: JSON.stringify({ email, password }) },
      false,
    );
    saveTokens(res.access_token, res.refresh_token);
    setUser(res.user);
    return res.user;
  };

  const register = async (payload: {
    email: string;
    full_name: string;
    company_name: string;
    password: string;
  }): Promise<User> => {
    const res = await apiFetch<{ access_token: string; refresh_token: string; user: User }>(
      '/api/auth/register',
      { method: 'POST', body: JSON.stringify(payload) },
      false,
    );
    saveTokens(res.access_token, res.refresh_token);
    setUser(res.user);
    return res.user;
  };

  const setupAdmin = async (payload: { email: string; full_name: string; password: string }): Promise<User> => {
    const res = await apiFetch<{ access_token: string; refresh_token: string; user: User }>(
      '/api/auth/setup-admin',
      { method: 'POST', body: JSON.stringify(payload) },
      false,
    );
    saveTokens(res.access_token, res.refresh_token);
    setUser(res.user);
    setNeedsAdminSetup(false);
    return res.user;
  };

  const logout = async () => {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' }, false);
    } catch {
      // still clear local session
    }
    clearTokens();
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        needsAdminSetup,
        allowSelfRegistration,
        login,
        register,
        setupAdmin,
        logout,
        refreshUser,
        refreshSetupStatus,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
