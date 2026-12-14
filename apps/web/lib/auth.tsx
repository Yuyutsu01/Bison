'use client';

import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { apiClient, TOKEN_KEY } from './api';

export interface User {
  id: string;
  email: string;
  full_name?: string | null;
}

interface AuthState {
  token: string | null;
  user: User | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  const loadUser = useCallback(async () => {
    const t = localStorage.getItem(TOKEN_KEY);
    setToken(t);
    if (!t) {
      setUser(null);
      setReady(true);
      return;
    }
    try {
      const res = await apiClient.get<User>('/auth/me');
      setUser(res.data);
    } catch {
      // 401s are handled by the interceptor; keep the token for transient network errors.
      if (!localStorage.getItem(TOKEN_KEY)) {
        setToken(null);
        setUser(null);
      }
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    loadUser();
    const onChange = () => loadUser();
    window.addEventListener('bison:auth-changed', onChange);
    window.addEventListener('storage', onChange);
    return () => {
      window.removeEventListener('bison:auth-changed', onChange);
      window.removeEventListener('storage', onChange);
    };
  }, [loadUser]);

  const persist = async (accessToken: string) => {
    localStorage.setItem(TOKEN_KEY, accessToken);
    await loadUser();
  };

  const login = async (email: string, password: string) => {
    const res = await apiClient.post('/auth/login', { email, password });
    await persist(res.data.access_token);
  };

  const register = async (email: string, password: string, fullName: string) => {
    const res = await apiClient.post('/auth/register', { email, password, full_name: fullName });
    await persist(res.data.access_token);
  };

  const logout = () => {
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ token, user, ready, login, register, logout }}>{children}</AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}

/** Redirects to /login when there is no session. Renders nothing until auth state is known. */
export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { token, ready } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (ready && !token) {
      router.replace(`/login?next=${encodeURIComponent(pathname || '/')}`);
    }
  }, [ready, token, router, pathname]);

  if (!ready || !token) return null;
  return <>{children}</>;
}
