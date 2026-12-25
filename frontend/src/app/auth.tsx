import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { ApiError, api, SESSION_EXPIRED_EVENT } from "../api/client";
import type { RegisterInput, User } from "../api/types";

interface AuthValue {
  user: User | null;
  loading: boolean;
  /** The session could not be checked; the user may still be signed in. */
  sessionUnavailable: boolean;
  researchUi: boolean;
  capabilitiesLoading: boolean;
  login: (identifier: string, password: string) => Promise<User>;
  adminLogin: (identifier: string, password: string) => Promise<User>;
  register: (input: RegisterInput) => Promise<User>;
  logout: () => Promise<void>;
  reload: () => Promise<User | null>;
}

const AuthContext = createContext<AuthValue | null>(null);

/** Only a client error other than a rate limit means there is no session. */
function isSignedOut(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false;
  return error.status >= 400 && error.status < 500 && error.status !== 429;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [sessionUnavailable, setSessionUnavailable] = useState(false);
  const [researchUi, setResearchUi] = useState(false);
  const [capabilitiesUserId, setCapabilitiesUserId] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setSessionUnavailable(false);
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
        } catch (refreshError) {
          setSessionUnavailable(!isSignedOut(refreshError));
          setUser(null);
          return null;
        }
      }
      setSessionUnavailable(!isSignedOut(error));
      setUser(null);
      return null;
    }
  }, []);

  useEffect(() => {
    void reload().finally(() => setLoading(false));
  }, [reload]);

  useEffect(() => {
    const expire = () => setUser(null);
    window.addEventListener(SESSION_EXPIRED_EVENT, expire);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, expire);
  }, []);

  useEffect(() => {
    if (!user) {
      setResearchUi(false);
      setCapabilitiesUserId(null);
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
      })
      .finally(() => {
        if (!cancelled) setCapabilitiesUserId(user.id);
      });
    return () => {
      cancelled = true;
    };
  }, [user]);

  const login = useCallback(async (identifier: string, password: string) => {
    const loggedIn = await api.login(identifier, password);
    setUser(loggedIn);
    return loggedIn;
  }, []);

  const adminLogin = useCallback(async (identifier: string, password: string) => {
    const loggedIn = await api.adminLogin(identifier, password);
    setUser(loggedIn);
    return loggedIn;
  }, []);

  const register = useCallback(
    async (input: RegisterInput) => {
      await api.register(input);
      return login(input.username, input.password);
    },
    [login],
  );

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
    }
  }, []);

  const capabilitiesLoading = Boolean(user) && capabilitiesUserId !== user?.id;
  const value = useMemo(
    () => ({ user, loading, sessionUnavailable, researchUi, capabilitiesLoading, login, adminLogin, register, logout, reload }),
    [user, loading, sessionUnavailable, researchUi, capabilitiesLoading, login, adminLogin, register, logout, reload],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
