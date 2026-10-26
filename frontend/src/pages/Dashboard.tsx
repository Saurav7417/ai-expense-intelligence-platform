import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, Dashboard as D } from "../api";
import { useApp } from "../ctx";
import { ErrorBox, Loading, PaceChart } from "../ui";

export default function Dashboard() {
  const { money } = useApp();
  const [d, setD] = useState<D | null>(null); const [err, setErr] = useState("");
  const [month, setMonth] = useState("");
  const seq = useRef(0);
  const load = useCallback(() => {
    setErr("");
    const id = ++seq.current;  // ignore stale responses when the month is changed quickly
    api<D>(`/api/dashboard${month ? `?month=${month}` : ""}`)
      .then((r) => { if (id === seq.current) setD(r); })
      .catch((e) => { if (id === seq.current) setErr(e.message); });
  }, [month]);
  useEffect(load, [load]);

  if (err) return <ErrorBox msg={err} retry={load} />;
  if (!d) return <Loading what="Loading dashboard" />;
  const c = d.compare;
  const up = c.change > 0;
  const maxCat = Math.max(1, ...d.categories.map((x) => x.total));
  const maxTrend = Math.max(1, ...d.trend.map((x) => x.total));

  return (
    <>
      <div className="page-head">
        <div><h1>{d.label}</h1><p className="muted">{d.transaction_count} {d.transaction_count === 1 ? "transaction" : "transactions"}</p></div>
        <div style={{ width: 170 }}><label htmlFor="m">Month</label>
          <input id="m" type="month" value={month || d.month} onChange={(e) => setMonth(e.target.value)} /></div>
      </div>

      {d.transaction_count === 0 && d.previous_total === 0 ? (
        <div className="empty"><h3>No spending recorded for {d.label}</h3>
          <p>Add an expense or <Link to="/import">import a CSV</Link> to see your dashboard.</p></div>
      ) : (
        <div className="hero">
          <div>
            <div className="big num">{money(d.total)}</div>
            <p style={{ marginTop: 10 }}>
              {c.previous === 0 && c.current === 0 ? <span className="muted">No earlier spending to compare with.</span> : (
                <><span className={up ? "delta-up" : "delta-down"}>{up ? "▲" : c.change < 0 ? "▼" : ""} {money(Math.abs(c.change))}
                  {c.change_pct != null && ` (${Math.abs(c.change_pct)}%)`}</span>{" "}
                  {up ? "more" : "less"} than {c.partial ? `the same ${c.days} days of ${d.previous_label}` : d.previous_label}.</>
              )}
            </p>
            <p className="muted" style={{ fontSize: ".88rem", marginTop: 4 }}>
              {d.previous_label} in full: {money(d.previous_total)}. <Link to="/insights">Ask why →</Link>
            </p>
            {d.needs_review_count > 0 && <p style={{ marginTop: 12 }}><Link to="/expenses?review=1" className="tag warn" style={{ textDecoration: "none" }}>{d.needs_review_count} categories need review</Link></p>}
          </div>
          <PaceChart current={d.pace.current} previous={d.pace.previous} days={d.pace.days_in_month}
            todayDay={d.pace.today_day} money={money} prevLabel={d.previous_label} />
        </div>
      )}

      <div className="two">
        <section className="section"><header><h2>By category</h2></header>
          {d.categories.length === 0 ? <p className="muted">Nothing to show yet.</p> : d.categories.map((x) => (
            <div className="bar-row" key={x.category}><span>{x.name}</span>
              <div className="bar-track" aria-hidden><div className="bar-fill" style={{ width: `${(x.total / maxCat) * 100}%` }} /></div>
              <span className="num" style={{ textAlign: "right" }}>{money(x.total)}</span></div>))}
        </section>
        <section className="section"><header><h2>Top merchants</h2></header>
          {d.top_merchants.length === 0 ? <p className="muted">Nothing to show yet.</p> : (
            <table><tbody>{d.top_merchants.map((m) => (
              <tr key={m.merchant}><td>{m.merchant}<br /><span className="muted" style={{ fontSize: ".85rem" }}>{m.count} {m.count === 1 ? "transaction" : "transactions"}</span></td>
                <td className="r num">{money(m.total)}</td></tr>))}</tbody></table>)}
        </section>
      </div>

      <div className="two">
        <section className="section"><header><h2>Six-month trend</h2></header>
          <div style={{ display: "flex", gap: 10, alignItems: "end", height: 150 }} role="img"
            aria-label={`Monthly totals: ${d.trend.map((t) => `${t.month} ${money(t.total)}`).join(", ")}`}>
            {d.trend.map((t) => (
              <div key={t.month} style={{ flex: 1, textAlign: "center", fontSize: ".78rem" }}>
                <div style={{ height: Math.max(2, (t.total / maxTrend) * 110), background: t.month === d.month ? "var(--moss)" : "#9db8ac", borderRadius: "3px 3px 0 0" }} />
                <div className="muted" style={{ marginTop: 4 }}>{t.month.slice(5)}</div></div>))}
          </div>
        </section>
        <section className="section"><header><h2>Budgets</h2><Link to="/budgets">Manage</Link></header>
          {d.budgets.length === 0 ? <p className="muted">No budgets set. <Link to="/budgets">Set one</Link>.</p> : d.budgets.map((b) => (
            <div className="bar-row" key={b.category}><span>{b.name}</span>
              <div className="bar-track" aria-hidden><div className={`bar-fill ${b.over_budget ? "over" : ""}`} style={{ width: `${Math.min(100, b.used_pct ?? 0)}%` }} /></div>
              <span className="num" style={{ textAlign: "right", color: b.over_budget ? "var(--warn)" : undefined }}>{b.used_pct}%</span></div>))}
        </section>
      </div>
    </>
  );
}
