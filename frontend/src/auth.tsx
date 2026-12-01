import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, refreshSession, tokenStore, type User } from "./api";

type Status = "checking" | "offline" | "ready";
interface AuthCtx {
  user: User | null;
  loading: boolean;
  /** the server couldn't be reached at start; the person is probably still signed in */
  offline: boolean;
  retry: () => void;
  login: (phone: string, password: string) => Promise<User>;
  /** after a password change or recovery: carry on with this token */
  signedIn: (token: string, user?: User) => void;
  logout: () => Promise<void>;
  /** the person pressed Log out (not a lapsed sign-in), so the sign-in page starts fresh */
  loggedOut: boolean;
}

const Ctx = createContext<AuthCtx>(null!);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<Status>("checking");
  const [tries, setTries] = useState(0);
  const [loggedOut, setLoggedOut] = useState(false);

  useEffect(() => {
    let live = true;
    refreshSession()
      .then((s) => { if (live) { setUser(s?.user ?? null); setStatus("ready"); } })
      .catch(() => live && setStatus("offline")); // no internet: don't sign anyone out
    return () => { live = false; };
  }, [tries]);

  const retry = useCallback(() => setTries((n) => n + 1), []);
  useEffect(() => {
    if (status !== "offline") return;
    const t = window.setInterval(retry, 10000);
    window.addEventListener("online", retry);
    return () => { window.clearInterval(t); window.removeEventListener("online", retry); };
  }, [status, retry]);

  const login = useCallback(async (phone: string, password: string) => {
    const r = await api<{ token: string; user: User }>("/api/auth/login", { body: { phone, password } });
    tokenStore.set(r.token);
    setUser(r.user);
    setLoggedOut(false);
    return r.user;
  }, []);

  const signedIn = useCallback((token: string, u?: User) => {
    tokenStore.set(token);
    if (u) { setUser(u); setLoggedOut(false); }
  }, []);

  const logout = useCallback(async () => {
    await api("/api/auth/logout", { body: {} }).catch(() => {});
    tokenStore.set(null);
    setLoggedOut(true);
    setUser(null);
  }, []);

  return (
    <Ctx.Provider value={{ user, loading: status === "checking", offline: status === "offline", retry, login, signedIn, logout, loggedOut }}>
      {children}
    </Ctx.Provider>
  );
}

export const useAuth = () => useContext(Ctx);
