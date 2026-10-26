import { ChangeEvent, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, ImportPreview, ImportRow } from "../api";
import { useApp } from "../ctx";

type Row = ImportRow & { category: string };
const STATUS: Record<string, string> = { ok: "Ready", invalid: "Invalid", duplicate_existing: "Already in your expenses", duplicate_in_file: "Repeated in this file" };

export default function ImportPage() {
  const { meta, money, toast } = useApp();
  const [file, setFile] = useState<File | null>(null);
  const [inputKey, setInputKey] = useState(0); // remounts the file input so its displayed filename matches state
  const [fmt, setFmt] = useState("iso");
  const [pv, setPv] = useState<ImportPreview | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const [done, setDone] = useState<{ imported: number; skipped_duplicates: number; skipped_not_selected: number } | null>(null);

  async function preview() {
    if (!file) return;
    setBusy(true); setErr(""); setDone(null);
    const form = new FormData(); form.append("file", file); form.append("date_format", fmt);
    try {
      const r = await api<ImportPreview>("/api/imports/preview", { method: "POST", form });
      setPv(r); setRows(r.rows.map((x) => ({ ...x, category: x.suggested_category ?? "other" })));
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Upload failed"); setPv(null); }
    setBusy(false);
  }
  async function commit() {
    setBusy(true); setErr("");
    const payload = rows.filter((r) => r.status !== "invalid").map((r) => ({
      date: r.date, amount: r.amount, merchant: r.merchant, description: r.description, payment_method: r.payment_method,
      category: r.category, suggested_category: r.suggested_category, suggested_source: r.suggested_source,
      suggested_confidence: r.suggested_confidence, needs_review: r.needs_review, include: r.include,
      import_anyway: r.include && r.status.startsWith("duplicate") }));
    try {
      const r = await api<typeof done>("/api/imports/commit", { method: "POST", body: { rows: payload } });
      setDone(r); setPv(null); setRows([]); setFile(null); setInputKey((k) => k + 1); toast(`${r!.imported} expenses imported`);
    } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  }
  const upd = (i: number, patch: Partial<Row>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const selected = rows.filter((r) => r.include).length;

  return (
    <>
      <div className="page-head"><div><h1>Import transactions</h1>
        <p className="muted">Upload a CSV with date, amount and merchant columns. You review everything before anything is saved.</p></div></div>

      {done && (
        <div className="calc-block" role="status" style={{ marginBottom: 20 }}>
          Imported <b>{done.imported}</b> expenses. Skipped {done.skipped_duplicates} duplicates and {done.skipped_not_selected} unselected rows.{" "}
          <Link to="/expenses?review=1">Review suggested categories</Link>
        </div>)}

      <div className="row">
        <div style={{ flex: "2 1 260px" }}><label htmlFor="f">CSV file (max 2 MB, 2000 rows)</label>
          <input key={inputKey} id="f" type="file" accept=".csv,text/csv" onChange={(e: ChangeEvent<HTMLInputElement>) => { setFile(e.target.files?.[0] ?? null); setPv(null); }} /></div>
        <div><label htmlFor="df">Date format</label><select id="df" value={fmt} onChange={(e) => setFmt(e.target.value)}>
          <option value="iso">2026-10-31</option><option value="dmy">31/10/2026</option><option value="mdy">10/31/2026</option></select></div>
        <div className="shrink"><button className="primary" disabled={!file || busy} onClick={preview}>{busy && !pv ? "Reading…" : "Preview import"}</button></div>
      </div>
      {err && <div className="error-box" role="alert">{err}</div>}

      {pv && (
        <section className="section">
          <header><h2>Preview</h2>
            <div className="chips">
              <span className="tag calc">{pv.counts.ok} ready</span>
              {pv.counts.duplicate_existing + pv.counts.duplicate_in_file > 0 && <span className="tag warn">{pv.counts.duplicate_existing + pv.counts.duplicate_in_file} possible {pv.counts.duplicate_existing + pv.counts.duplicate_in_file === 1 ? "duplicate" : "duplicates"}</span>}
              {pv.counts.invalid > 0 && <span className="tag warn">{pv.counts.invalid} invalid</span>}
            </div></header>
          {pv.llm_error && <div className="banner">The AI provider failed ({pv.llm_error}), so keyword matching was used instead. Check the categories below.</div>}
          <p className="muted" style={{ marginBottom: 10 }}>{pv.llm_used ? "Categories marked AI are model suggestions. " : "No AI provider is configured; categories come from keyword matching. "}Change any category before importing.</p>
          <div className="table-wrap"><table>
            <thead><tr><th>Use</th><th>Line</th><th>Date</th><th>Merchant</th><th className="r">Amount</th><th>Category</th><th>Status</th></tr></thead>
            <tbody>{rows.map((r, i) => (
              <tr key={r.line} className={r.status === "invalid" ? "dim" : ""}>
                <td><input type="checkbox" checked={r.include} disabled={r.status === "invalid"} onChange={(e) => upd(i, { include: e.target.checked })} aria-label={`Include line ${r.line}`} /></td>
                <td className="num">{r.line}</td><td className="num">{r.date ?? "—"}</td>
                <td>{r.merchant || "—"}{r.description && <><br /><span className="muted" style={{ fontSize: ".85rem" }}>{r.description}</span></>}</td>
                <td className="r num">{r.amount != null ? money(r.amount) : "—"}</td>
                <td>{r.status === "invalid" ? "—" : <>
                  <select aria-label={`Category for line ${r.line}`} value={r.category} onChange={(e) => upd(i, { category: e.target.value })} style={{ minWidth: 200 }}>
                    {meta?.categories.map((c) => <option key={c.id} value={c.slug}>{c.name}</option>)}</select>
                  <div style={{ marginTop: 4 }}>{r.category !== r.suggested_category ? <span className="tag calc">Set by you</span> :
                    r.needs_review ? <span className="tag warn">Check this</span> :
                    r.suggested_source === "llm" ? <span className="tag ai">AI{r.suggested_confidence != null ? ` · ${Math.round(r.suggested_confidence * 100)}%` : ""}</span> :
                    r.suggested_source === "user_rule" ? <span className="tag calc">Your rule</span> : <span className="tag plain">Keyword</span>}</div></>}</td>
                <td>{r.status === "ok" ? <span className="muted">Ready</span> : <span className={r.status === "invalid" ? "error" : ""}>{STATUS[r.status]}{r.errors.map((e) => <div key={e} className="error" style={{ fontSize: ".85rem" }}>{e}</div>)}</span>}</td>
              </tr>))}</tbody></table></div>
          <div className="dialog-actions"><span className="muted" style={{ alignSelf: "center" }}>{selected} of {rows.length} rows selected</span>
            <button className="primary" disabled={busy || selected === 0} onClick={commit}>{busy ? "Importing…" : `Import ${selected} expenses`}</button></div>
        </section>
      )}
    </>
  );
}
