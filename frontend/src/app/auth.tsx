import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api } from "../api/client";
import type { User } from "../api/types";

interface AuthValue {
  user: User | null;
  loading: boolean;
  researchUi: boolean;
  login: (username: string, password: string) => Promise<User>;
  register: (username: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
  reload: () => Promise<User | null>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [researchUi, setResearchUi] = useState(false);

  const reload = useCallback(async () => {
    try {
      const current = await api.me();
      setUser(current);
      return current;
    } catch (error) {
      if (error instanceof Error && "status" in error && error.status === 401) {
        try {
          await api.refresh();
          const current = await api.me();
          setUser(current);
          return current;
        } catch {
          setUser(null);
          return null;
        }
      }
      setUser(null);
      return null;
    }
  }, []);

  useEffect(() => {
    void reload().finally(() => setLoading(false));
  }, [reload]);

  useEffect(() => {
    if (!user) {
      setResearchUi(false);
      return;
    }
    let cancelled = false;
    api
      .capabilities()
      .then((capabilities) => {
        if (!cancelled) setResearchUi(Boolean(capabilities.research_ui));
      })
      .catch(() => {
        if (!cancelled) setResearchUi(false);
      });
    return () => {
      cancelled = true;
    };
  }, [user]);

  const login = useCallback(async (username: string, password: string) => {
    const loggedIn = await api.login(username, password);
    setUser(loggedIn);
    return loggedIn;
  }, []);

  const register = useCallback(async (username: string, password: string) => {
    await api.register(username, password);
    return login(username, password);
  }, [login]);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
    }
  }, []);

  const value = useMemo(
    () => ({ user, loading, researchUi, login, register, logout, reload }),
    [user, loading, researchUi, login, register, logout, reload],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
