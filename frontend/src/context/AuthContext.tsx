import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiFetch, setUnauthorizedHandler } from "../lib/api";
import type { DomainMetadata, TokenResponse, User } from "../types/api";

interface AuthContextValue {
  token: string | null;
  user: User | null;
  domains: DomainMetadata[];
  activeDomain: string;
  setActiveDomain: (domain: string) => void;
  initializing: boolean;
  sessionNotice: string | null;
  clearSessionNotice: () => void;
  login: (username: string, password: string) => Promise<void>;
  logout: (notice?: string) => void;
  refreshDomains: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const AUTH_STORAGE_KEY = "fraudshield_auth";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(() => {
    try {
      const raw = localStorage.getItem(AUTH_STORAGE_KEY);
      if (!raw) return null;
      return (JSON.parse(raw) as { token?: string }).token ?? null;
    } catch {
      return null;
    }
  });
  const [user, setUser] = useState<User | null>(() => {
    try {
      const raw = localStorage.getItem(AUTH_STORAGE_KEY);
      if (!raw) return null;
      return (JSON.parse(raw) as { user?: User }).user ?? null;
    } catch {
      return null;
    }
  });
  const [domains, setDomains] = useState<DomainMetadata[]>([]);
  const [activeDomain, setActiveDomain] = useState<string>("all");
  const [initializing, setInitializing] = useState<boolean>(true);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  const logout = useCallback((notice?: string) => {
    localStorage.removeItem(AUTH_STORAGE_KEY);
    setToken(null);
    setUser(null);
    if (notice) {
      setSessionNotice(notice);
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler((msg) => {
      logout(msg || "Session expired or invalid token. Please sign in again.");
    });
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  const refreshDomains = useCallback(async () => {
    try {
      const data = await apiFetch<{ domains: DomainMetadata[] }>("/api/v1/domains");
      setDomains(data.domains);
    } catch {
      // Domain metadata reload errors surface inside pages requesting them
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    async function bootstrap() {
      await refreshDomains();
      if (token) {
        try {
          const me = await apiFetch<User>("/api/v1/auth/me", { token });
          if (mounted) {
            setUser(me);
            localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify({ token, user: me }));
          }
        } catch {
          if (mounted) {
            localStorage.removeItem(AUTH_STORAGE_KEY);
            setToken(null);
            setUser(null);
          }
        }
      }
      if (mounted) setInitializing(false);
    }
    bootstrap();
    return () => {
      mounted = false;
    };
  }, [token, refreshDomains]);

  const login = async (username: string, password: string) => {
    const res = await apiFetch<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      skipAuthRedirect: true,
      body: JSON.stringify({ username, password }),
    });
    localStorage.setItem(
      AUTH_STORAGE_KEY,
      JSON.stringify({ token: res.access_token, user: res.user })
    );
    setSessionNotice(null);
    setToken(res.access_token);
    setUser(res.user);
    await refreshDomains();
  };

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        domains,
        activeDomain,
        setActiveDomain,
        initializing,
        sessionNotice,
        clearSessionNotice: () => setSessionNotice(null),
        login,
        logout,
        refreshDomains,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
