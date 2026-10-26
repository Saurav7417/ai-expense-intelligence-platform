import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError, Expense, ExpensePage } from "../api";
import { useApp } from "../ctx";
import { ConfirmDialog, ErrorBox, Loading, Modal, SourceTag } from "../ui";

type Form = { date: string; amount: string; merchant: string; description: string; payment_method: string; category: string };
const today = () => new Date().toISOString().slice(0, 10);
const blank = (): Form => ({ date: today(), amount: "", merchant: "", description: "", payment_method: "card", category: "" });

export default function Expenses() {
  const { meta, money, toast } = useApp();
  const [sp, setSp] = useSearchParams();
  const [page, setPage] = useState(1);
  const [f, setF] = useState({ q: "", category: "", payment_method: "", date_from: "", date_to: "", sort: "date_desc" });
  const review = sp.get("review") === "1";
  const [data, setData] = useState<ExpensePage | null>(null); const [err, setErr] = useState("");
  const seq = useRef(0);
  const [editing, setEditing] = useState<Expense | "new" | null>(null);
  const [deleting, setDeleting] = useState<Expense | null>(null);

  const load = useCallback(() => {
    const p = new URLSearchParams({ page: String(page), page_size: "15", sort: f.sort });
    (["q", "category", "payment_method", "date_from", "date_to"] as const).forEach((k) => f[k] && p.set(k, f[k]));
    if (review) p.set("needs_review", "true");
    setErr("");
    const id = ++seq.current;  // only the newest request may update the screen (responses can arrive out of order)
    api<ExpensePage>(`/api/expenses?${p}`)
      .then((r) => { if (id === seq.current) setData(r); })
      .catch((e) => { if (id === seq.current) setErr(e.message); });
  }, [page, f, review]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);
  const set = (k: string, v: string) => { setF({ ...f, [k]: v }); setPage(1); };

  async function remove() {
    if (!deleting) return;
    try { await api(`/api/expenses/${deleting.id}`, { method: "DELETE" }); toast("Expense deleted"); setDeleting(null); load(); }
    catch (e) { toast((e as Error).message, "error"); setDeleting(null); }
  }
  async function confirm(e: Expense) {
    try { await api(`/api/expenses/${e.id}/confirm-category`, { method: "POST" }); toast("Category confirmed"); load(); }
    catch (x) { toast((x as Error).message, "error"); }
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return (
    <>
      <div className="page-head"><h1>Expenses</h1><button className="primary" onClick={() => setEditing("new")}>Add expense</button></div>

      <div className="chips" style={{ marginBottom: 14 }}>
        <button aria-pressed={!review} onClick={() => { setSp({}); setPage(1); }} className={!review ? "primary" : ""}>All</button>
        <button aria-pressed={review} onClick={() => { setSp({ review: "1" }); setPage(1); }} className={review ? "primary" : ""}>Needs review</button>
      </div>
      <div className="row" role="search">
        <div style={{ flex: "2 1 220px" }}><label htmlFor="q">Search</label><input id="q" placeholder="Merchant or note" value={f.q} onChange={(e) => set("q", e.target.value)} maxLength={100} /></div>
        <div><label htmlFor="fc">Category</label><select id="fc" value={f.category} onChange={(e) => set("category", e.target.value)}>
          <option value="">All</option>{meta?.categories.map((c) => <option key={c.id} value={c.slug}>{c.name}</option>)}</select></div>
        <div><label htmlFor="fp">Payment</label><select id="fp" value={f.payment_method} onChange={(e) => set("payment_method", e.target.value)}>
          <option value="">All</option>{meta?.payment_methods.map((p) => <option key={p} value={p}>{p.replace("_", " ")}</option>)}</select></div>
        <div><label htmlFor="df">From</label><input id="df" type="date" value={f.date_from} onChange={(e) => set("date_from", e.target.value)} /></div>
        <div><label htmlFor="dt">To</label><input id="dt" type="date" value={f.date_to} onChange={(e) => set("date_to", e.target.value)} /></div>
        <div><label htmlFor="so">Sort</label><select id="so" value={f.sort} onChange={(e) => set("sort", e.target.value)}>
          <option value="date_desc">Newest</option><option value="date_asc">Oldest</option><option value="amount_desc">Largest</option><option value="amount_asc">Smallest</option></select></div>
      </div>

      {err && <ErrorBox msg={err} retry={load} />}
      {!data && !err && <Loading what="Loading expenses" />}
      {data && data.items.length === 0 && (
        <div className="empty" style={{ marginTop: 20 }}><h3>{review ? "Nothing to review" : "No expenses match"}</h3>
          <p>{review ? "Every suggested category has been checked." : "Change the filters, or add your first expense."}</p></div>
      )}
      {data && data.items.length > 0 && (
        <div className="table-wrap" style={{ marginTop: 16 }}>
          <table><caption className="muted" style={{ textAlign: "left", paddingBottom: 6 }}>{data.total} expenses</caption>
            <thead><tr><th>Date</th><th>Merchant</th><th>Category</th><th className="r">Amount</th><th><span className="sr" style={{ position: "absolute", left: -9999 }}>Actions</span></th></tr></thead>
            <tbody>{data.items.map((e) => (
              <tr key={e.id}>
                <td className="num" style={{ whiteSpace: "nowrap" }}>{e.date}</td>
                <td>{e.merchant}{e.description && <><br /><span className="muted" style={{ fontSize: ".85rem" }}>{e.description}</span></>}</td>
                <td>{e.category.name}<br /><SourceTag e={e} /></td>
                <td className="r num">{money(e.amount)}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  {e.needs_review && <button className="link" onClick={() => confirm(e)} aria-label={`Confirm category for ${e.merchant}`}>Confirm</button>}
                  <button className="link" onClick={() => setEditing(e)} aria-label={`Edit ${e.merchant}`}>Edit</button>
                  <button className="link" style={{ color: "var(--bad)" }} onClick={() => setDeleting(e)} aria-label={`Delete ${e.merchant}`}>Delete</button></td>
              </tr>))}</tbody></table>
          <div className="pager"><button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
            <span>Page {page} of {pages}</span><button disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button></div>
        </div>
      )}

      <ExpenseForm editing={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />
      <ConfirmDialog open={!!deleting} title="Delete this expense?" confirmLabel="Delete expense" onCancel={() => setDeleting(null)} onConfirm={remove}
        body={deleting && <p>{deleting.merchant}, {money(deleting.amount)} on {deleting.date}. This can’t be undone.</p>} />
    </>
  );
}

function ExpenseForm({ editing, onClose, onSaved }: { editing: Expense | "new" | null; onClose: () => void; onSaved: () => void }) {
  const isNew = editing === "new";
  return (
    <Modal open={!!editing} onClose={onClose} title={isNew ? "Add expense" : "Edit expense"}>
      {/* Modal mounts its children only while open, so FormBody's initial state is computed synchronously
          on every open: there is no window in which typed input can be overwritten by a late reset. */}
      {editing && <FormBody editing={editing} onClose={onClose} onSaved={onSaved} />}
    </Modal>
  );
}

function initialForm(editing: Expense | "new"): Form {
  if (editing === "new") return blank();
  return { date: editing.date, amount: String(editing.amount), merchant: editing.merchant,
    description: editing.description, payment_method: editing.payment_method, category: editing.category.slug };
}

function FormBody({ editing, onClose, onSaved }: { editing: Expense | "new"; onClose: () => void; onSaved: () => void }) {
  const { meta, toast } = useApp();
  const isNew = editing === "new";
  const [form, setForm] = useState<Form>(() => initialForm(editing));
  const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState<{ category: string; source: string; confidence: number | null } | null>(null);
  const up = (k: keyof Form, v: string) => setForm((f) => ({ ...f, [k]: v }));

  async function suggest() {
    if (!form.merchant.trim()) { setErr("Enter a merchant first."); return; }
    setErr("");
    try {
      const r = await api<{ category: string; source: string; confidence: number | null }>("/api/expenses/suggest-category",
        { method: "POST", body: { merchant: form.merchant, description: form.description } });
      setHint(r); up("category", r.category);
    } catch (e) { setErr((e as Error).message); }
  }
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr("");
    const body: Record<string, unknown> = { date: form.date, amount: form.amount, merchant: form.merchant,
      description: form.description, payment_method: form.payment_method };
    // Only send a category when the user actually chose one. Re-sending an unchanged category on an edit
    // would turn an AI suggestion into "set by you" just because the amount was fixed.
    const categoryChanged = isNew ? !!form.category : form.category !== (editing as Expense).category.slug;
    if (categoryChanged) body.category = form.category;
    try {
      if (isNew) await api("/api/expenses", { method: "POST", body });
      else await api(`/api/expenses/${(editing as Expense).id}`, { method: "PATCH", body });
      toast(isNew ? "Expense added" : "Expense saved"); onSaved();
    } catch (x) { setErr(x instanceof ApiError ? x.message : "Could not save"); }
    setBusy(false);
  }
  const srcLabel = hint && (hint.source === "llm" ? `AI suggested${hint.confidence != null ? ` (${Math.round(hint.confidence * 100)}%, not calibrated)` : ""}` :
    hint.source === "user_rule" ? "From your earlier correction" : hint.source === "rules" ? "Keyword match" : "No match; please choose");

  return (
    <form onSubmit={submit} className="form-grid">
      <div><label htmlFor="d">Date</label><input id="d" type="date" required value={form.date} onChange={(e) => up("date", e.target.value)} /></div>
      <div><label htmlFor="a">Amount</label><input id="a" inputMode="decimal" required pattern="\d+(\.\d{1,2})?" title="Positive number, up to 2 decimals" value={form.amount} onChange={(e) => up("amount", e.target.value)} /></div>
      <div className="full"><label htmlFor="m">Merchant</label><input id="m" required maxLength={120} value={form.merchant} onChange={(e) => up("merchant", e.target.value)} /></div>
      <div className="full"><label htmlFor="n">Note (optional)</label><input id="n" maxLength={300} value={form.description} onChange={(e) => up("description", e.target.value)} /></div>
      <div><label htmlFor="p">Payment method</label><select id="p" value={form.payment_method} onChange={(e) => up("payment_method", e.target.value)}>
        {meta?.payment_methods.map((p) => <option key={p} value={p}>{p.replace("_", " ")}</option>)}</select></div>
      <div><label htmlFor="c">Category</label><select id="c" value={form.category} onChange={(e) => { up("category", e.target.value); setHint(null); }}>
        <option value="">{isNew ? "Choose automatically" : "Keep current"}</option>{meta?.categories.map((c) => <option key={c.id} value={c.slug}>{c.name}</option>)}</select></div>
      <div className="full" style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <button type="button" onClick={suggest}>Suggest category</button>
        {hint && <span className={`tag ${hint.source === "llm" ? "ai" : hint.source === "fallback" ? "warn" : "plain"}`}>{srcLabel}</span>}
      </div>
      {err && <p className="error full" role="alert">{err}</p>}
      <div className="dialog-actions full"><button type="button" onClick={onClose}>Cancel</button><button className="primary" disabled={busy}>{busy ? "Saving…" : "Save expense"}</button></div>
    </form>
  );
}
