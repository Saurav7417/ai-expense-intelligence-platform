import { createContext, useCallback, useContext, useEffect, useState, ReactNode } from "react";
import { api, Meta, tokenStore } from "./api";

type User = { id: number; email: string; is_demo: boolean };
type Ctx = {
  user: User | null; meta: Meta | null; ready: boolean;
  login: (token: string) => Promise<void>; logout: () => void;
  money: (n: number) => string; toast: (msg: string, kind?: "ok" | "error") => void;
};
const C = createContext<Ctx>(null as unknown as Ctx);
export const useApp = () => useContext(C);

export function AppProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [ready, setReady] = useState(false);
  const [toasts, setToasts] = useState<{ id: number; msg: string; kind: string }[]>([]);

  const load = useCallback(async () => {
    try {
      const [m, u] = await Promise.all([api<Meta>("/api/meta"), tokenStore.get() ? api<User>("/api/auth/me") : null]);
      setMeta(m); setUser(u);
    } catch { setUser(null); }
    setReady(true);
  }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const h = () => setUser(null);
    window.addEventListener("auth:expired", h);
    return () => window.removeEventListener("auth:expired", h);
  }, []);

  const login = async (token: string) => { tokenStore.set(token); await load(); };
  const logout = () => { tokenStore.clear(); setUser(null); };
  const money = (n: number) => new Intl.NumberFormat(undefined, {
    style: "currency", currency: meta?.currency ?? "INR", maximumFractionDigits: 2 }).format(n);
  const toast = (msg: string, kind: "ok" | "error" = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, msg, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500);
  };

  return (
    <C.Provider value={{ user, meta, ready, login, logout, money, toast }}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.msg}</div>)}
      </div>
    </C.Provider>
  );
}
