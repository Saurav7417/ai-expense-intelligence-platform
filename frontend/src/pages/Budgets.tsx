import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, Budget } from "../api";
import { useApp } from "../ctx";
import { ConfirmDialog, ErrorBox, Loading } from "../ui";

export default function Budgets() {
  const { meta, money, toast } = useApp();
  const [rows, setRows] = useState<Budget[] | null>(null); const [err, setErr] = useState("");
  const [cat, setCat] = useState(""); const [limit, setLimit] = useState(""); const [formErr, setFormErr] = useState("");
  const [del, setDel] = useState<Budget | null>(null);
  const load = useCallback(() => { api<Budget[]>("/api/budgets").then(setRows).catch((e) => setErr(e.message)); }, []);
  useEffect(load, [load]);

  async function save(e: FormEvent) {
    e.preventDefault(); setFormErr("");
    try { setRows(await api<Budget[]>(`/api/budgets/${cat}`, { method: "PUT", body: { monthly_limit: limit } })); setLimit(""); setCat(""); toast("Budget saved"); }
    catch (x) { setFormErr((x as Error).message); }
  }
  async function remove() {
    if (!del) return;
    try { await api(`/api/budgets/${del.category.id}`, { method: "DELETE" }); toast("Budget removed"); setDel(null); load(); }
    catch (x) { toast((x as Error).message, "error"); setDel(null); }
  }
  return (
    <>
      <div className="page-head"><div><h1>Budgets</h1><p className="muted">Monthly limits per category, measured against this calendar month.</p></div></div>
      <form onSubmit={save} className="row" aria-label="Set a budget">
        <div><label htmlFor="bc">Category</label><select id="bc" required value={cat} onChange={(e) => setCat(e.target.value)}>
          <option value="">Choose…</option>{meta?.categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
        <div><label htmlFor="bl">Monthly limit</label><input id="bl" required inputMode="decimal" pattern="\d+(\.\d{1,2})?" value={limit} onChange={(e) => setLimit(e.target.value)} /></div>
        <div className="shrink"><button className="primary">Save budget</button></div>
      </form>
      {formErr && <p className="error" role="alert" style={{ marginTop: 8 }}>{formErr}</p>}
      {err && <ErrorBox msg={err} retry={load} />}
      {!rows && !err && <Loading what="Loading budgets" />}
      {rows && rows.length === 0 && <div className="empty" style={{ marginTop: 24 }}><h3>No budgets yet</h3><p>Pick a category and a monthly limit above.</p></div>}
      {rows && rows.length > 0 && (
        <section className="section"><div className="table-wrap"><table>
          <thead><tr><th>Category</th><th className="r">Spent</th><th className="r">Limit</th><th className="r">Left</th><th style={{ width: "28%" }}>Used</th><th /></tr></thead>
          <tbody>{rows.map((b) => { const over = b.remaining < 0; return (
            <tr key={b.category.id}><td>{b.category.name}</td><td className="r num">{money(b.spent)}</td><td className="r num">{money(b.monthly_limit)}</td>
              <td className="r num" style={{ color: over ? "var(--warn)" : undefined }}>{money(b.remaining)}</td>
              <td><div className="bar-track" role="img" aria-label={`${b.used_pct}% used`}><div className={`bar-fill ${over ? "over" : ""}`} style={{ width: `${Math.min(100, b.used_pct ?? 0)}%` }} /></div>
                <span className="muted" style={{ fontSize: ".82rem" }}>{b.used_pct}%{over && " · over budget"}</span></td>
              <td><button className="link" style={{ color: "var(--bad)" }} onClick={() => setDel(b)} aria-label={`Remove ${b.category.name} budget`}>Remove</button></td></tr>); })}</tbody></table></div></section>
      )}
      <ConfirmDialog open={!!del} title="Remove this budget?" confirmLabel="Remove budget" onCancel={() => setDel(null)} onConfirm={remove}
        body={del && <p>The {del.category.name} limit of {money(del.monthly_limit)} will be deleted. Your expenses are not affected.</p>} />
    </>
  );
}
