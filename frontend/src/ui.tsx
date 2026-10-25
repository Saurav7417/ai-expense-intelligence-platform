import { ReactNode, useEffect, useRef } from "react";
import { Expense } from "./api";

export function SourceTag({ e }: { e: Pick<Expense, "category_source" | "category_confidence" | "needs_review"> }) {
  const { category_source: s, category_confidence: c, needs_review } = e;
  if (needs_review) return <span className="tag warn" title="Please check this category">Review{c != null ? ` · model said ${Math.round(c * 100)}%` : ""}</span>;
  if (s === "llm") return <span className="tag ai" title="Model-reported confidence is not calibrated">AI suggested{c != null ? ` · ${Math.round(c * 100)}%` : ""}</span>;
  if (s === "rules") return <span className="tag plain">Keyword match</span>;
  if (s === "user_rule") return <span className="tag calc">Your saved rule</span>;
  if (s === "demo_seed") return <span className="tag plain">Demo data</span>;
  if (s === "fallback") return <span className="tag warn">Unmatched</span>;
  return <span className="tag calc">Set by you</span>;
}

export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current; if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="dlg-title">
      <h2 id="dlg-title" style={{ marginBottom: 16 }}>{title}</h2>
      {open && children}
    </dialog>
  );
}

export function ConfirmDialog({ open, title, body, confirmLabel, onConfirm, onCancel }:
  { open: boolean; title: string; body: ReactNode; confirmLabel: string; onConfirm: () => void; onCancel: () => void }) {
  return (
    <Modal open={open} onClose={onCancel} title={title}>
      <div>{body}</div>
      <div className="dialog-actions">
        <button onClick={onCancel} autoFocus>Cancel</button>
        <button className="danger solid" onClick={onConfirm}>{confirmLabel}</button>
      </div>
    </Modal>
  );
}

export function Loading({ what = "Loading" }: { what?: string }) { return <p className="loading" role="status">{what}…</p>; }
export function ErrorBox({ msg, retry }: { msg: string; retry?: () => void }) {
  return <div className="error-box" role="alert">{msg} {retry && <button className="link" onClick={retry}>Try again</button>}</div>;
}

/** Cumulative spend for this month vs the same days last month. */
export function PaceChart({ current, previous, days, todayDay, money, prevLabel }:
  { current: number[]; previous: number[]; days: number; todayDay: number | null; money: (n: number) => string; prevLabel: string }) {
  const W = 640, H = 220, P = { l: 8, r: 8, t: 20, b: 26 };
  const max = Math.max(1, ...current, ...previous);
  const x = (d: number) => P.l + ((d - 1) / Math.max(1, days - 1)) * (W - P.l - P.r);
  const y = (v: number) => H - P.b - (v / max) * (H - P.t - P.b);
  const path = (a: number[]) => a.map((v, i) => `${i ? "L" : "M"}${x(i + 1).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const last = current.length;
  const desc = `Cumulative spending. This month: ${money(current[last - 1] ?? 0)} by day ${last}. ${prevLabel}: ${money(previous[Math.min(last, previous.length) - 1] ?? 0)} by the same day.`;
  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={desc}>
        {[0, 0.5, 1].map((f) => <line key={f} x1={P.l} x2={W - P.r} y1={y(max * f)} y2={y(max * f)} stroke="var(--line)" />)}
        {previous.length > 0 && <path d={path(previous)} fill="none" stroke="var(--muted)" strokeWidth="2" strokeDasharray="5 4" />}
        {current.length > 0 && <path d={path(current)} fill="none" stroke="var(--moss)" strokeWidth="3.5" strokeLinejoin="round" />}
        {last > 0 && todayDay && <circle cx={x(last)} cy={y(current[last - 1])} r="5" fill="var(--moss)" />}
        {[1, Math.ceil(days / 2), days].map((d) => <text key={d} x={x(d)} y={H - 6} fontSize="12" fill="var(--muted)" textAnchor={d === 1 ? "start" : d === days ? "end" : "middle"}>day {d}</text>)}
        <text x={P.l} y={P.t - 2} fontSize="12" fill="var(--muted)" textAnchor="start">{money(max)}</text>
      </svg>
      <figcaption className="muted" style={{ fontSize: ".88rem", display: "flex", gap: 18, flexWrap: "wrap" }}>
        <span><b style={{ color: "var(--moss)" }}>━</b> This month</span>
        <span><b>╌╌</b> {prevLabel}</span>
      </figcaption>
    </figure>
  );
}
