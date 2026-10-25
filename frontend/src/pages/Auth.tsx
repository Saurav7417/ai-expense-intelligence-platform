import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import { useApp } from "../ctx";

export default function Auth() {
  const { login } = useApp();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState(""); const [password, setPassword] = useState("");
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);

  async function go(path: string, body: object) {
    setBusy(true); setErr("");
    try { const t = await api<{ access_token: string }>(path, { method: "POST", body }); await login(t.access_token); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "Something went wrong"); }
    setBusy(false);
  }
  const submit = (e: FormEvent) => { e.preventDefault(); go(`/api/auth/${mode}`, { email, password }); };

  return (
    <div className="auth"><div className="auth-card">
      <h1>Ledgerlight</h1>
      <p className="muted">Track spending. Ask questions. Every number comes from your own transactions.</p>
      <form onSubmit={submit}>
        <div><label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div><label htmlFor="pw">Password {mode === "register" && <span className="muted">(8+ characters)</span>}</label>
          <input id="pw" type="password" required minLength={mode === "register" ? 8 : 1} maxLength={72}
            autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={(e) => setPassword(e.target.value)} /></div>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="primary" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button>
      </form>
      <p style={{ marginTop: 14 }}>
        <button className="link" onClick={() => { setMode(mode === "login" ? "register" : "login"); setErr(""); }}>
          {mode === "login" ? "Create an account" : "I already have an account"}</button>
        {" · "}
        <button className="link" onClick={() => go("/api/auth/login", { email: "demo@example.com", password: "demo-password-123" })}>Open the demo account</button>
      </p>
    </div></div>
  );
}
